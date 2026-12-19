# Self-check, no screen or SDR# needed: python test_logger.py
import os, tempfile, time
from pathlib import Path
from logger import parse_snr, read_mpx, read_snr_logger

# Real SNR Logger format (SDRSharp_20261219_142621Z_SNR.csv from the VM, CRLF line ends).
HEAD = "Timestamp,Frequency,SNR,Peak,Floor"
assert parse_snr(HEAD, "2026-12-19 14:34:30.773,107700000,33.39,-40.98,-74.37") == {
    "SDR# Timestamp": "2026-12-19 14:34:30.773", "SDR# Frequency": "107700000",
    "SDR# SNR": "33.39", "SDR# Peak": "-40.98", "SDR# Floor": "-74.37"}
assert parse_snr(HEAD, "2026-12-19 14:34:30.773,107700000") == {}, "short row must stay blank"

# Newest file, last complete row; a row SDR# is still writing is skipped; a stopped logger gives {}.
with tempfile.TemporaryDirectory() as d:
    old = Path(d, "SDRSharp_20261219_100000Z_SNR.csv"); old.write_bytes(f"{HEAD}\r\n2026-12-19 10:00:00.000,1,1,1,1\r\n".encode())
    os.utime(old, (time.time() - 60, time.time() - 60))
    Path(d, "SDRSharp_20261219_142621Z_SNR.csv").write_bytes((f"{HEAD}\r\n2026-12-19 14:27:00.783,107700000,35.96,-38.59,-74.55\r\n"
                                                             "2026-12-19 14:27:01.783,107700000,32.5,-39.95,-72.45\r\n2026-12-19 14:27:0").encode())
    assert read_snr_logger(Path(d)) == {"SDR# Timestamp": "2026-12-19 14:27:01.783", "SDR# Frequency": "107700000",
                                        "SDR# SNR": "32.5", "SDR# Peak": "-39.95", "SDR# Floor": "-72.45"}, read_snr_logger(Path(d))
    for f in Path(d).iterdir(): os.utime(f, (time.time() - 60, time.time() - 60))
    assert read_snr_logger(Path(d)) == {}, "stale file must not be logged"

# Tesseract output of the real MPXTool 2.10.03 table (x4, threshold 150), slips kept: SRE, MP\ufffd, "---".
idle = read_mpx("""MpxTool Version 2.10,03 | MP\ufffd 0.0 %
SRE Input Rate. --- | Maximum Hold 0.0%
SRC Output Rate --- | Audio Level 0.0 %, 0.0 %
SRE Ratio. --- | Pilot Level 0.00 %
SRC Underruns --- | Pilot Modulation 0.0% |
SRC. Ovenuns ~~ | RDS Injection 0.0%""")
assert idle == {"SRC Input Rate": "", "SRC Output Rate": "", "SRC Ratio": "", "MPX": "0.0",
                "Maximum Hold": "0.0", "Audio Level": "0.0, 0.0", "Pilot Level": "0.00",
                "Pilot Modulation": "0.0", "RDS Injection": "0.0"}, idle

live = read_mpx("""MpxTool Version 2.10.03 | MPX 105.5 %
SRC Input Rate 48003.42 | Maximum Hold 158.7 %
SRC Output Rate 48001.50 | Audio Level 102.6 %, 101.2 %
SRC Ratio 1.0001 | Pilot Level 10.54 %
SRC Underruns 0 | Pilot Modulation 1.4 %
SRC Overruns 0 | RDS Injection 5.1 %""")
assert live == {"SRC Input Rate": "48003.42", "SRC Output Rate": "48001.50", "SRC Ratio": "1.0001",
                "MPX": "105.5", "Maximum Hold": "158.7", "Audio Level": "102.6, 101.2",
                "Pilot Level": "10.54", "Pilot Modulation": "1.4", "RDS Injection": "5.1"}, live

# Misreads from the first VM run (2026-12-19): decimal point lost -> blank, not a value 10-100x off.
lost = read_mpx("""SRC Output Rate 4801150 | Audio Level 157.4 %, 1475 %
SRC Ratio 1.6003 | Pilot Level 9.4 %
SRC Underruns 0 | Pilot Modulation 15 %
SRC Overruns 0 | RDS Injection 45 %""")
assert lost == {"SRC Input Rate": "", "SRC Output Rate": "", "SRC Ratio": "1.6003", "MPX": "",
                "Maximum Hold": "", "Audio Level": "", "Pilot Level": "", "Pilot Modulation": "",
                "RDS Injection": ""}, lost  # 1.6003 (0 read as 6) keeps its format: only templates catch it
print("OK")
