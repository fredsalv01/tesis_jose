# Self-check, no screen or SDR# needed: python test_logger.py
import os, tempfile, time
from pathlib import Path
from PIL import Image
import logger
from logger import parse_snr, process, read_snr_logger, read_table

HERE = Path(__file__).resolve().parent
LIVE = Image.open(HERE / "test_mpx_live.png")  # VM table crop, 2026-12-19 15:57:56, values read off the image
IDLE = Image.open(HERE / "test_mpx_idle.png")  # MPXTool with no input: 0.0 and "---"
LIVE_VALUES = {"SRC Input Rate": "47980.18", "SRC Output Rate": "48023.97", "SRC Ratio": "1.0009", "MPX": "104.2",
               "Maximum Hold": "109.7", "Audio Level": "98.2, 97.9", "Pilot Level": "10.55",
               "Pilot Modulation": "1.7", "RDS Injection": "5.0"}

# MPXTool table by glyph templates (the OCR read 1.0009 as 1.6009 and 109.7 as 103.7)
assert read_table(LIVE) == LIVE_VALUES, read_table(LIVE)
assert read_table(IDLE) == {"SRC Input Rate": "", "SRC Output Rate": "", "SRC Ratio": "", "MPX": "0.0",
                            "Maximum Hold": "0.0", "Audio Level": "0.0, 0.0", "Pilot Level": "0.00",
                            "Pilot Modulation": "0.0", "RDS Injection": "0.0"}, read_table(IDLE)
# a glyph without template (like "6" today) blanks only the cells that contain it, never a guess
nine = next(k for k, v in logger.GLYPHS.items() if v == "9")
del logger.GLYPHS[nine]
assert read_table(LIVE) == {**LIVE_VALUES, "SRC Input Rate": "", "SRC Output Rate": "", "SRC Ratio": "",
                            "Maximum Hold": "", "Audio Level": ""}, read_table(LIVE)
logger.GLYPHS[nine] = "9"
# a table cut short (window partly covered) must not shift values into the wrong rows
assert not any(read_table(LIVE.crop((0, 0, LIVE.width, 90))).values())

# Real SNR Logger format (SDRSharp_20261219_142621Z_SNR.csv from the VM, CRLF line ends).
HEAD = "Timestamp,Frequency,SNR,Peak,Floor"
SDR = {"SDR# Timestamp": "2026-12-19 14:27:01.783", "SDR# Frequency": "107700000",
       "SDR# SNR": "32.5", "SDR# Peak": "-39.95", "SDR# Floor": "-72.45"}
assert parse_snr(HEAD, "2026-12-19 14:27:01.783,107700000,32.5,-39.95,-72.45") == SDR
assert parse_snr(HEAD, "2026-12-19 14:34:30.773,107700000") == {}, "short row must stay blank"

with tempfile.TemporaryDirectory() as d:
    # newest file, last complete row; a row SDR# is still writing is skipped; a stopped logger gives {}
    old = Path(d, "SDRSharp_20261219_100000Z_SNR.csv"); old.write_bytes(f"{HEAD}\r\n2026-12-19 10:00:00.000,1,1,1,1\r\n".encode())
    os.utime(old, (time.time() - 60, time.time() - 60))
    Path(d, "SDRSharp_20261219_142621Z_SNR.csv").write_bytes((f"{HEAD}\r\n2026-12-19 14:27:00.783,107700000,35.96,-38.59,-74.55\r\n"
                                                             "2026-12-19 14:27:01.783,107700000,32.5,-39.95,-72.45\r\n2026-12-19 14:27:0").encode())
    assert read_snr_logger(Path(d)) == SDR, read_snr_logger(Path(d))
    for f in Path(d).iterdir(): os.utime(f, (time.time() - 60, time.time() - 60))
    assert read_snr_logger(Path(d)) == {}, "stale file must not be logged"

    # end to end: a captured run (one row with image, one without) becomes readings.csv
    run = Path(d, "run"); (run / "mpx").mkdir(parents=True)
    LIVE.save(run / "mpx" / "a.png")
    cols = ["timestamp", *logger.SDR_COLS, "mpx_image"]
    (run / "capture.csv").write_text(",".join(cols) + "\n" + "t1," + ",".join(SDR.values()) + ",a.png\n" + "t2,,,,,,\n",
                                     encoding="utf-8-sig")
    process(run)
    import csv
    rows = list(csv.DictReader((run / "readings.csv").open(encoding="utf-8-sig")))
    assert rows[0] == {"timestamp": "t1", **SDR, **LIVE_VALUES}, rows[0]
    assert rows[1]["timestamp"] == "t2" and not any(rows[1][k] for k in logger.MPX_FIELDS)
print("OK")
