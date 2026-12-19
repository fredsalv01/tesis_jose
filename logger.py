# SDR/MPX one-minute screen logger
# Prototype scaffold: on the target VM, install Python 3.11+ and Tesseract OCR, then run:
#   python logger.py
# The logger captures visible SDR# and MPXTool windows, OCRs selected rows once per second,
# and writes a timestamped CSV every 60 seconds under ./output.
# OCR is not a calibrated measurement; verify readings against the applications before research use.
import csv
import ctypes
import re
import time
from datetime import datetime
from pathlib import Path

try:
    import mss
    import pytesseract
    from PIL import Image
    import pygetwindow as gw
except ImportError as e:
    raise SystemExit(f"Missing dependency: {e}. Install with: pip install -r requirements.txt")

import os, shutil
# pytesseract only wraps tesseract.exe; the installer does not add it to PATH, so check the default folders.
if not shutil.which("tesseract"):
    for exe in (Path(os.environ.get("ProgramFiles", r"C:\Program Files"), "Tesseract-OCR", "tesseract.exe"),
                Path(os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe")):
        if exe.exists():
            pytesseract.pytesseract.tesseract_cmd = str(exe); break
    else:
        raise SystemExit("Tesseract OCR not found. Install it with: winget install UB-Mannheim.TesseractOCR "
                         "(or https://github.com/UB-Mannheim/tesseract/wiki), then reopen the terminal.")

# MPXTool columns are named exactly like its on-screen labels. Audio Level keeps both bars as "L, R".
MPX_FIELDS = ["SRC Input Rate", "SRC Output Rate", "SRC Ratio", "MPX", "Maximum Hold",
              "Audio Level", "Pilot Level", "Pilot Modulation", "RDS Injection"]
FIELDS = ["sdr_peak_dbfs", "sdr_floor_dbfs", "sdr_snr_db", *MPX_FIELDS]
# Case-sensitive label patterns, loose on OCR slips seen in tests (SRC->SRE/SRG, MPX->MP?, Pilot->Bilot).
# Case matters: "MP" must not hit "MpxTool Version 2.10.03", which OCR puts on the same line as MPX.
LABELS = {"SRC Input Rate": r"Input Rate", "SRC Output Rate": r"Output Rate", "SRC Ratio": r"Ratio",
          "MPX": r"\bMP\S?", "Maximum Hold": r"Hold", "Audio Level": r"udio Level",
          "Pilot Level": r"ilot Level", "Pilot Modulation": r"odulation", "RDS Injection": r"Injection"}
NUM = r"(\d+(?:[.,]\d+)?)"
GAP = r"[^A-Za-z0-9\-\n]*?"  # only spaces, %, | between label and value; "---" (no signal) leaves it blank
# SDR# shows these only in the spectrum hover tooltip. Peak/Floor must carry a minus and all show one
# decimal, so OCR slips like "276.6" (lost minus) or "3" stay blank instead of being logged wrong.
SDR = {"sdr_peak_dbfs": r"Peak\W*?(-\d+[.,]\d)", "sdr_floor_dbfs": r"Floor\W*?(-\d+[.,]\d)",
       "sdr_snr_db": r"SNR\W*?(\d{1,2}[.,]\d)"}  # SNR >= 100 dB is an OCR slip ("314,2" seen)

def window_box(words):
    for w in gw.getAllWindows():
        title = (w.title or "").lower()
        if any(word in title for word in words) and w.width > 0 and w.height > 0:
            return {"left": w.left, "top": w.top, "width": w.width, "height": w.height}
    return None

def read_sdr(text):
    out = {}
    for key, pattern in SDR.items():
        m = re.search(pattern, text)
        out[key] = m.group(1).replace(",", ".") if m else ""
    return out

def read_mpx(text):
    out = {}
    for key, label in LABELS.items():
        m = re.search(label + GAP + NUM + (GAP + NUM if key == "Audio Level" else ""), text)
        out[key] = ", ".join(g.replace(",", ".") for g in m.groups()) if m else ""
    return out

# Per window: title words, crop as fractions of the window (left, top, right, bottom), upscale, threshold, parser.
# ponytail: fractions measured on the 2026-12-19 recording; if a layout changes, look at output/check_*.png
TARGETS = {
    "sdr": (["airspy", "sdrsharp", "sdr#"], (0.25, 0.05, 1.0, 0.60), 3, None, read_sdr),  # spectrum + tooltip
    "mpx": (["mpxtool"], (0.13, 0.78, 0.70, 1.0), 4, 150, read_mpx),                     # measurement table
}

def find_vfo(img):
    """(x, y) inside SDR#'s filter band, in window pixels, or None.
    The band is a plain gray (~59) stripe drawn over the black spectrum, so the same gray run repeats on many
    rows; text boxes of the same gray are only a few rows tall."""
    g = img.convert("RGB")
    px, (w, h) = g.load(), g.size
    gray = lambda p: 45 <= p[1] <= 75 and max(p) - min(p) <= 8
    runs = {}  # (center, width) in 4-px bins -> rows where it appears
    for y in range(0, h, 2):  # ponytail: pure-Python scan, only runs while the tooltip is missing
        x = 0
        while x < w:
            if not gray(px[x, y]): x += 1; continue
            x0 = x
            while x < w and gray(px[x, y]): x += 1
            # pure-black plot on one side (the red VFO line splits the band in two halves); side panels are
            # gray ~24 on both sides, so their gray text boxes don't count
            if x - x0 >= 20 and 3 <= x0 and x + 3 < w and min(max(px[x0 - 3, y]), max(px[x + 3, y])) < 10:
                runs.setdefault(((x0 + x) // 2 // 4, (x - x0) // 8), []).append(y)
    if not runs: return None
    (cbin, _), ys = max(runs.items(), key=lambda kv: len(kv[1]))
    return (cbin * 4 + 2, ys[len(ys) // 2]) if len(ys) >= 5 else None

def read_window(img, name):
    """OCR one window screenshot; returns the image Tesseract saw and the parsed values."""
    _, (l, t, r, b), scale, threshold, parser = TARGETS[name]
    w, h = img.size
    img = img.crop((int(l * w), int(t * h), int(r * w), int(b * h))).convert("L")
    img = img.resize((img.width * scale, img.height * scale), Image.LANCZOS)  # small UI fonts need ~3-4x
    if threshold: img = img.point(lambda p: 0 if p > threshold else 255)  # light text -> black on white
    return img, parser(pytesseract.image_to_string(img, config="--psm 6"))

def main():
    outdir = Path(__file__).resolve().parent / "output"
    outdir.mkdir(exist_ok=True)
    print("Visible screen logger running. Keep SDR# and MPXTool open; Ctrl+C stops.")
    rows, checked = [], set()
    try:
        while True:
            t0 = time.monotonic()
            now = datetime.now().astimezone()
            row = {"timestamp": now.isoformat(timespec="seconds"), **{k:"" for k in FIELDS}}
            with getattr(mss, "MSS", mss.mss)() as sct:  # mss 10 renamed mss.mss -> mss.MSS
                for name in TARGETS:
                    box = window_box(TARGETS[name][0])
                    if box:
                        shot = sct.grab(box)
                        full = Image.frombytes("RGB", shot.size, shot.rgb)
                        img, values = read_window(full, name)
                        row.update(values)
                        # no tooltip read: hover SDR#'s filter band so the next sample shows Peak/Floor/SNR
                        # ponytail: re-aims on every empty sample; if it ever oscillates, aim only every N misses
                        if name == "sdr" and not any(values.values()) and (spot := find_vfo(full)):
                            ctypes.windll.user32.SetCursorPos(box["left"] + spot[0], box["top"] + spot[1])
                        if name not in checked:  # what OCR sees, to verify the crop once per run
                            img.save(outdir / f"check_{name}.png"); checked.add(name)
            rows.append(row)
            print(now.strftime("%H:%M:%S"), "sample captured")
            if len(rows) >= 60:
                path = outdir / f"readings_{now.strftime('%Y%m%d_%H%M%S')}.csv"
                with path.open("w", newline="", encoding="utf-8-sig") as f:
                    writer = csv.DictWriter(f, fieldnames=["timestamp", *FIELDS]); writer.writeheader(); writer.writerows(rows)
                print(f"Saved {path}"); rows.clear()
            time.sleep(max(0, 1 - (time.monotonic() - t0)))  # 1 s per sample unless OCR itself is slower
    except KeyboardInterrupt:
        print("Stopped. Incomplete minute was not written.")

if __name__ == "__main__": main()
