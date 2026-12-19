# SDR/MPX one-minute screen logger
# Prototype scaffold: on the target VM, install Python 3.11+ and Tesseract OCR, then run:
#   python logger.py
# The logger captures visible SDR# and MPXTool windows, OCRs selected rows once per second,
# and writes a timestamped CSV every 60 seconds under ./output.
# OCR is not a calibrated measurement; verify readings against the applications before research use.
import csv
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

FIELDS = [
    "sdr_peak_dbfs", "sdr_floor_dbfs", "sdr_snr_db",
    "source_input_rate", "source_output_rate", "source_ratio", "mpx", "maximum_hold",
    "pilot_level", "pilot_modulation", "rds_injection",
]
# OCR text labels as visible in MPXTool 2.10.03. The application layout may require tuning.
LABELS = {
    "source_input_rate": ["Source Input Rate", "Input Rate"],
    "source_output_rate": ["Source Output Rate", "Output Rate"],
    "source_ratio": ["Source Ratio", "Ratio"],
    "mpx": ["MPX"], "maximum_hold": ["Maximum Hold", "Max Hold"],
    "pilot_level": ["Pilot Level"], "pilot_modulation": ["Pilot Modulation"],
    "rds_injection": ["RDS Injection"],
}

def window_box(words):
    for w in gw.getAllWindows():
        title = (w.title or "").lower()
        if any(word in title for word in words) and w.width > 0 and w.height > 0:
            return {"left": w.left, "top": w.top, "width": w.width, "height": w.height}
    return None

def number(text):
    m = re.search(r"[-+]?\d+(?:[.,]\d+)?", text.replace(" ", ""))
    return m.group(0).replace(",", ".") if m else ""

def read_sdr(text):
    # SDR# displays Peak/Floor/SNR in the spectrum hover tooltip. Leave blank unless OCR sees it.
    out = {}
    for key, patterns in {"sdr_peak_dbfs": [r"Peak\s*[:=]?\s*([-+\d.,]+)"],
                          "sdr_floor_dbfs": [r"Floor\s*[:=]?\s*([-+\d.,]+)"],
                          "sdr_snr_db": [r"SNR\s*[:=]?\s*([-+\d.,]+)"]}.items():
        out[key] = ""
        for p in patterns:
            m = re.search(p, text, re.I)
            if m: out[key] = m.group(1).replace(",", ".")
    return out

def read_mpx(text):
    out = {k: "" for k in LABELS}
    lines = [re.sub(r"\s+", " ", x).strip() for x in text.splitlines() if x.strip()]
    for key, aliases in LABELS.items():
        for i, line in enumerate(lines):
            if any(a.lower() in line.lower() for a in aliases):
                val = number(line)
                if not val and i + 1 < len(lines): val = number(lines[i+1])
                if val: out[key] = val; break
    return out

def main():
    outdir = Path(__file__).resolve().parent / "output"
    outdir.mkdir(exist_ok=True)
    print("Visible screen logger running. Keep SDR# and MPXTool open; Ctrl+C stops.")
    rows = []
    try:
        while True:
            now = datetime.now().astimezone()
            row = {"timestamp": now.isoformat(timespec="seconds"), **{k:"" for k in FIELDS}}
            with getattr(mss, "MSS", mss.mss)() as sct:  # mss 10 renamed mss.mss -> mss.MSS
                for title, words, parser in [("sdr", ["airspy", "sdrsharp", "sdr#"], read_sdr),
                                             ("mpx", ["mpxtool"], read_mpx)]:
                    box = window_box(words)
                    if box:
                        img = Image.frombytes("RGB", sct.grab(box).size, sct.grab(box).rgb)
                        text = pytesseract.image_to_string(img, config="--psm 6")
                        row.update(parser(text))
            rows.append(row)
            print(now.strftime("%H:%M:%S"), "sample captured")
            if len(rows) >= 60:
                path = outdir / f"readings_{now.strftime('%Y%m%d_%H%M%S')}.csv"
                with path.open("w", newline="", encoding="utf-8-sig") as f:
                    writer = csv.DictWriter(f, fieldnames=["timestamp", *FIELDS]); writer.writeheader(); writer.writerows(rows)
                print(f"Saved {path}"); rows.clear()
            time.sleep(1)
    except KeyboardInterrupt:
        print("Stopped. Incomplete minute was not written.")

if __name__ == "__main__": main()
