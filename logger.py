# SDR/MPX one-minute logger
# On the target VM, install Python 3.11+ and Tesseract OCR, then run:
#   python logger.py                      (finds the SDR# folder from its running window)
#   python logger.py "D:\path\to\folder"  (folder where SNR Logger writes, if it is not the SDR# folder)
# SDR#: values come from its SNR Logger panel (start it, interval 1 s). This script copies the latest row
#   of the newest SDRSharp_*_SNR.csv, keeping SNR Logger's own column names.
# MPXTool: its measurement table is read by OCR. A CSV is written every 60 samples under ./output.
# OCR is not a calibrated measurement; verify MPXTool readings against the application before research use.
import csv
import ctypes
import re
import sys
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

# --- SDR# via SNR Logger ---------------------------------------------------------------------------
SDR_WORDS = ["airspy", "sdrsharp", "sdr#"]
SNR_GLOB = "SDRSharp_*_SNR.csv"  # e.g. SDRSharp_20210315_140603Z_SNR.csv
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

# --- MPXTool via OCR ---------------------------------------------------------------------------------
# MPXTool columns are named exactly like its on-screen labels. Audio Level keeps both bars as "L, R".
MPX_FIELDS = ["SRC Input Rate", "SRC Output Rate", "SRC Ratio", "MPX", "Maximum Hold",
              "Audio Level", "Pilot Level", "Pilot Modulation", "RDS Injection"]
# Case-sensitive label patterns, loose on OCR slips seen in tests (SRC->SRE/SRG, MPX->MP?, Pilot->Bilot).
# Case matters: "MP" must not hit "MpxTool Version 2.10.03", which OCR puts on the same line as MPX.
LABELS = {"SRC Input Rate": r"Input Rate", "SRC Output Rate": r"Output Rate", "SRC Ratio": r"Ratio",
          "MPX": r"\bMP\S?", "Maximum Hold": r"Hold", "Audio Level": r"udio Level",
          "Pilot Level": r"ilot Level", "Pilot Modulation": r"odulation", "RDS Injection": r"Injection"}
NUM = r"(\d+(?:[.,]\d+)?)"
GAP = r"[^A-Za-z0-9\-\n]*?"  # only spaces, %, | between label and value; "---" (no signal) leaves it blank
# Decimals MPXTool 2.10.03 always shows per field. OCR often drops the 1-2 px decimal point ("4.5" -> "45",
# "48011.50" -> "4801150"), so a value without exactly these decimals is left blank instead of logged 10-100x off.
DECIMALS = {"SRC Input Rate": 2, "SRC Output Rate": 2, "SRC Ratio": 4, "MPX": 1, "Maximum Hold": 1,
            "Audio Level": 1, "Pilot Level": 2, "Pilot Modulation": 1, "RDS Injection": 1}
# ponytail: table crop as fractions of the window, measured on the 2026-12-19 recording; check output/check_mpx.png
MPX_CROP, MPX_SCALE, MPX_THRESHOLD = (0.13, 0.78, 0.70, 1.0), 4, 150

def find_window(words):
    for w in gw.getAllWindows():
        title = (w.title or "").lower()
        if any(word in title for word in words) and w.width > 0 and w.height > 0:
            return w
    return None

def read_mpx(text):
    out = {}
    for key, label in LABELS.items():
        m = re.search(label + GAP + NUM + (GAP + NUM if key == "Audio Level" else ""), text)
        ok = m and all(re.fullmatch(rf"\d+[.,]\d{{{DECIMALS[key]}}}", g) for g in m.groups())
        out[key] = ", ".join(g.replace(",", ".") for g in m.groups()) if ok else ""
    return out

def read_mpx_window(img):
    """OCR an MPXTool window screenshot; returns the raw table crop, the image Tesseract saw, its text, values."""
    l, t, r, b = MPX_CROP
    w, h = img.size
    raw = img.crop((int(l * w), int(t * h), int(r * w), int(b * h)))
    # BICUBIC, not LANCZOS: LANCZOS ringing made Tesseract read this font's 0 as 6 ("10.55" -> "16.55")
    img = raw.convert("L").resize((raw.width * MPX_SCALE, raw.height * MPX_SCALE), Image.BICUBIC)
    img = img.point(lambda p: 0 if p > MPX_THRESHOLD else 255)  # light text -> black on white
    text = pytesseract.image_to_string(img, config="--psm 6")
    return raw, img, text, read_mpx(text)

def main():
    outdir = Path(__file__).resolve().parent / "output"
    outdir.mkdir(exist_ok=True)
    snr_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    print("Logger running. Keep SDR# (SNR Logger started) and MPXTool open; Ctrl+C stops.")
    rows, checked, raw = [], False, None
    ocr_log = outdir / f"ocr_{datetime.now():%Y%m%d_%H%M%S}.txt"  # MPXTool OCR text of every sample, to audit
    try:
        while True:
            t0 = time.monotonic()
            now = datetime.now().astimezone()
            if snr_dir is None and (w := find_window(SDR_WORDS)) and (snr_dir := process_folder(w._hWnd)):
                print(f"Reading SNR Logger files ({SNR_GLOB}) from {snr_dir}")
            sdr = read_snr_logger(snr_dir) if snr_dir else {}
            row = {"timestamp": now.isoformat(timespec="seconds"), **sdr, **{k: "" for k in MPX_FIELDS}}
            if w := find_window(["mpxtool"]):
                with getattr(mss, "MSS", mss.mss)() as sct:  # mss 10 renamed mss.mss -> mss.MSS
                    shot = sct.grab({"left": w.left, "top": w.top, "width": w.width, "height": w.height})
                raw, img, text, values = read_mpx_window(Image.frombytes("RGB", shot.size, shot.rgb))
                row.update(values)
                with ocr_log.open("a", encoding="utf-8") as f: f.write(f"== {row['timestamp']}\n{text}\n")
                if not checked:  # what OCR sees and reads, to verify the crop once per run
                    img.save(outdir / "check_mpx.png"); (outdir / "check_mpx.txt").write_text(text, encoding="utf-8")
                    checked = True
            rows.append(row)
            print(now.strftime("%H:%M:%S"), "SDR#:", "ok" if sdr else "no SNR Logger data",
                  "| MPXTool:", "ok" if any(row[k] for k in MPX_FIELDS) else "no values")
            if len(rows) >= 60:
                path = outdir / f"readings_{now.strftime('%Y%m%d_%H%M%S')}.csv"
                sdr_cols = dict.fromkeys(k for r in rows for k in r if k.startswith("SDR# "))  # from its header
                fields = ["timestamp", *sdr_cols, *MPX_FIELDS]
                with path.open("w", newline="", encoding="utf-8-sig") as f:
                    writer = csv.DictWriter(f, fieldnames=fields, restval="")
                    writer.writeheader(); writer.writerows(rows)
                if raw: raw.save(path.with_suffix(".png"))  # unprocessed table at the last row, to check OCR
                print(f"Saved {path}"); rows.clear()
            time.sleep(max(0, 1 - (time.monotonic() - t0)))  # 1 s per sample unless OCR itself is slower
    except KeyboardInterrupt:
        print("Stopped. Incomplete minute was not written.")

if __name__ == "__main__": main()
