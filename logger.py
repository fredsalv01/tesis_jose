# SDR/MPX logger: capture now, read later.
#   python logger.py                      capture every second until Ctrl+C, then build the CSV
#   python logger.py "D:\snr\folder"      same, if SNR Logger does not write next to SDRSharp.exe
#   python logger.py --process output\run_20261219_155655   rebuild a run's CSV from its saved images
# Capture keeps, each second, the latest SDR# SNR Logger row and the raw MPXTool table image
# (output/run_*/capture.csv + mpx/*.png). Processing reads each table image with exact templates of
# MPXTool's pixel font and writes output/run_*/readings.csv. A cell holding any glyph that is not a known
# template stays blank: values are never guessed.
import csv
import ctypes
import re
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    import mss
    from PIL import Image
    import pygetwindow as gw
except ImportError as e:
    raise SystemExit(f"Missing dependency: {e}. Install with: pip install -r requirements.txt")

OUT = Path(__file__).resolve().parent / "output"

# --- SDR# via SNR Logger ---------------------------------------------------------------------------
SDR_WORDS = ["airspy", "sdrsharp", "sdr#"]
SNR_GLOB = "SDRSharp_*_SNR.csv"  # e.g. SDRSharp_20261219_142621Z_SNR.csv
SDR_COLS = ["SDR# Timestamp", "SDR# Frequency", "SDR# SNR", "SDR# Peak", "SDR# Floor"]
STALE_S = 5  # ponytail: newest file untouched this long = SNR Logger stopped; keep its interval below this

def process_folder(hwnd):
    """Folder of the executable that owns a window (SNR Logger writes next to SDRSharp.exe)."""
    pid = ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    buf, n = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
    ok = h and ctypes.windll.kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
    if h: ctypes.windll.kernel32.CloseHandle(h)
    return Path(buf.value).parent if ok else None

def parse_snr(header, line):
    """One SNR Logger row as {"SDR# <its column name>": value}, names taken from its own header.
    Real format (SDR# 1.0.0.1921): Timestamp,Frequency,SNR,Peak,Floor / 2026-12-19 14:27:00.783,107700000,35.96,-38.59,-74.55"""
    names, vals = header.split(","), line.split(",")
    if len(names) != len(vals) or not re.search(r"\d", line): return {}  # header or garbled row: blank
    return {f"SDR# {n.strip()}": v.strip() for n, v in zip(names, vals)}

def read_snr_logger(folder):
    """Latest complete row of the newest SNR Logger file, or {} if there is none or it stopped writing."""
    files = sorted(folder.rglob(SNR_GLOB), key=lambda p: p.stat().st_mtime)
    if not files or time.time() - files[-1].stat().st_mtime > STALE_S: return {}
    with files[-1].open("rb") as f:
        header = f.readline().decode("utf-8-sig", "replace").strip()
        f.seek(0, 2); f.seek(max(0, f.tell() - 4096))
        lines = f.read().decode("utf-8", "replace").split("\n")
    # lines[-1] is "" after a finished row, or a row SDR# is still writing: take the one before it
    return parse_snr(header, lines[-2].strip()) if len(lines) >= 2 else {}

# --- MPXTool table by glyph templates ------------------------------------------------------------------
# Columns are named exactly like MPXTool's labels. Audio Level keeps both bars as "L, R".
MPX_FIELDS = ["SRC Input Rate", "SRC Output Rate", "SRC Ratio", "MPX", "Maximum Hold",
              "Audio Level", "Pilot Level", "Pilot Modulation", "RDS Injection"]
# Table rows top to bottom as (left column, right column); None = not logged (Version, Underruns, Overruns).
MPX_ROWS = [(None, "MPX"), ("SRC Input Rate", "Maximum Hold"), ("SRC Output Rate", "Audio Level"),
            ("SRC Ratio", "Pilot Level"), (None, "Pilot Modulation"), (None, "RDS Injection")]
# Format MPXTool 2.10.03 always uses; a read that does not fit it is left blank.
FORMAT = {"SRC Input Rate": r"\d{5}\.\d{2}", "SRC Output Rate": r"\d{5}\.\d{2}", "SRC Ratio": r"\d\.\d{4}",
          "MPX": r"\d+\.\d", "Maximum Hold": r"\d+\.\d", "Audio Level": r"\d+\.\d", "Pilot Level": r"\d+\.\d{2}",
          "Pilot Modulation": r"\d+\.\d", "RDS Injection": r"\d+\.\d"}  # ponytail: rates assume 48 kHz class
# ponytail: table crop as fractions of the MPXTool window, measured on the 2026-12-19 recording
MPX_CROP = (0.13, 0.78, 0.70, 1.0)
INK = 200  # table text is drawn at ~250 on a ~100-170 background; cell dividers stay below this
# MPXTool's pixel font ("#" = text pixel, rows joined by "|"), from a VM capture (readings_20261219_155756.png).
# No "6" yet: a value containing one stays blank until its template is added; rerun --process then.
GLYPHS = {
    ".##.|#..#|#..#|#..#|#..#|#..#|.##.": "0",
    ".#.|##.|.#.|.#.|.#.|.#.|###": "1",
    "###.|...#|...#|..#.|.#..|#...|####": "2",
    "###.|...#|...#|.##.|...#|...#|###.": "3",
    "...#.|..##.|.#.#.|#..#.|#####|...#.|...#.": "4",
    "####|#...|#...|###.|...#|...#|###.": "5",
    "####|...#|..#.|..#.|.#..|.#..|#...": "7",
    ".##.|#..#|#..#|.##.|#..#|#..#|.##.": "8",
    ".##.|#..#|#..#|.###|...#|...#|.##.": "9",
    ".##...#..|#..#.#...|#..#.#...|.##.#.##.|...#.#..#|...#.#..#|..#...##.": "%",
    ".#|.#|#.": ",",
    "#|#": ".",
}

def find_window(words):
    for w in gw.getAllWindows():
        title = (w.title or "").lower()
        if any(word in title for word in words) and w.width > 0 and w.height > 0:
            return w
    return None

def crop_table(img):
    l, t, r, b = MPX_CROP
    w, h = img.size
    return img.crop((int(l * w), int(t * h), int(r * w), int(b * h)))

def runs(flags):
    """[(first, last)] index ranges of consecutive True values."""
    out, start = [], None
    for i, f in enumerate([*flags, False]):
        if f and start is None: start = i
        if not f and start is not None: out.append((start, i - 1)); start = None
    return out

def read_table(img):
    """MPXTool table image -> {field: value}. Rows and columns are found from the pixels; each value is the
    ink right of the widest gap in its cell, matched glyph by glyph against GLYPHS."""
    g = img.convert("L")
    w, h = g.size
    px = g.load()
    ink = lambda x, y: px[x, y] > INK
    out = dict.fromkeys(MPX_FIELDS, "")
    rows = [r for r in runs([any(ink(x, y) for x in range(w)) for y in range(h)]) if r[1] - r[0] >= 5]
    if len(rows) != len(MPX_ROWS): return out  # table hidden or cut: never map values to the wrong rows
    div = max(range(w // 3, 2 * w // 3), key=lambda x: sum(160 < px[x, y] <= INK for y in range(h)))

    def bmp(y0, y1, a, b):
        ys = [y for y in range(y0, y1 + 1) if any(ink(x, y) for x in range(a, b + 1))]
        return "|".join("".join("#" if ink(x, y) else "." for x in range(a, b + 1)) for y in ys) if ys else ""

    def decode(y0, y1, a, b):  # one ink run; touching glyphs ("47", "48") are split where a template fits
        if c := GLYPHS.get(bmp(y0, y1, a, b)): return c
        for m in range(a, b):
            if (c := GLYPHS.get(bmp(y0, y1, a, m))) and (rest := decode(y0, y1, m + 1, b)): return c + rest
        return None

    for (y0, y1), fields in zip(rows, MPX_ROWS):
        for (x0, x1), field in zip(((0, div - 1), (div + 1, w - 1)), fields):
            cell = [(x0 + a, x0 + b) for a, b in runs([any(ink(x, y) for y in range(y0, y1 + 1)) for x in range(x0, x1 + 1)])]
            if not field or not cell: continue
            gaps = [cell[i + 1][0] - cell[i][1] for i in range(len(cell) - 1)]
            value = cell[max(range(len(gaps)), key=gaps.__getitem__) + 1:] if gaps else cell
            text = [decode(y0, y1, a, b) for a, b in value]
            if None in text: continue  # unknown glyph ("6", "---"): blank, not a guess
            nums = re.findall(r"\d+\.\d+|\d+", "".join(text))
            if len(nums) == (2 if field == "Audio Level" else 1) and all(re.fullmatch(FORMAT[field], n) for n in nums):
                out[field] = ", ".join(nums)
    return out

# --- capture and processing ----------------------------------------------------------------------------
def capture(snr_dir):
    run = OUT / f"run_{datetime.now():%Y%m%d_%H%M%S}"
    (run / "mpx").mkdir(parents=True)
    print(f"Capturing to {run}. Keep SDR# (SNR Logger started) and MPXTool open; Ctrl+C stops.")
    with (run / "capture.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["timestamp", *SDR_COLS, "mpx_image"], extrasaction="ignore")
        writer.writeheader()
        try:
            while True:
                t0 = time.monotonic()
                now = datetime.now().astimezone()
                if snr_dir is None and (w := find_window(SDR_WORDS)) and (snr_dir := process_folder(w._hWnd)):
                    print(f"Reading SNR Logger files ({SNR_GLOB}) from {snr_dir}")
                row = {"timestamp": now.isoformat(timespec="seconds"), **(read_snr_logger(snr_dir) if snr_dir else {})}
                if w := find_window(["mpxtool"]):
                    with getattr(mss, "MSS", mss.mss)() as sct:  # mss 10 renamed mss.mss -> mss.MSS
                        shot = sct.grab({"left": w.left, "top": w.top, "width": w.width, "height": w.height})
                    name = f"{now:%Y%m%d_%H%M%S}.png"
                    # gray is all read_table uses, and half the disk of RGB (~26 KB, ~90 MB per hour)
                    crop_table(Image.frombytes("RGB", shot.size, shot.rgb)).convert("L").save(run / "mpx" / name)
                    row["mpx_image"] = name
                writer.writerow(row); f.flush()  # every second on disk: Ctrl+C or a crash loses nothing
                print(now.strftime("%H:%M:%S"), "SDR#:", "ok" if "SDR# SNR" in row else "no SNR Logger data",
                      "| MPXTool:", "ok" if "mpx_image" in row else "window not found")
                time.sleep(max(0, 1 - (time.monotonic() - t0)))
        except KeyboardInterrupt:
            print("Capture stopped.")
    process(run)

def process(run):
    rows = list(csv.DictReader((run / "capture.csv").open(encoding="utf-8-sig")))
    blank = dict.fromkeys(MPX_FIELDS, 0)
    path = run / "readings.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["timestamp", *SDR_COLS, *MPX_FIELDS])
        writer.writeheader()
        for r in rows:
            vals = read_table(Image.open(run / "mpx" / r["mpx_image"])) if r.get("mpx_image") else {}
            for k in MPX_FIELDS: blank[k] += not vals.get(k)
            writer.writerow({**{k: r.get(k, "") for k in ["timestamp", *SDR_COLS]}, **{k: vals.get(k, "") for k in MPX_FIELDS}})
    print(f"Saved {path} ({len(rows)} rows). Blank MPXTool cells:", ", ".join(f"{k} {n}" for k, n in blank.items() if n) or "none")

if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--process": process(Path(sys.argv[2]))
    else: capture(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
