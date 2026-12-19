# Parser self-check, no screen needed: python test_logger.py
from PIL import Image, ImageDraw
from logger import find_vfo, read_mpx, read_sdr

# Synthetic SDR# window: gray text boxes on the side panel must lose to the filter band on the black plot.
win = Image.new("RGB", (400, 300), (24, 24, 24)); d = ImageDraw.Draw(win)
d.rectangle((20, 40, 100, 60), fill=(59, 59, 59)); d.rectangle((20, 70, 100, 90), fill=(59, 59, 59))
d.rectangle((150, 20, 390, 280), fill=(0, 0, 0))          # spectrum plot
d.rectangle((250, 20, 330, 280), fill=(59, 59, 59))       # filter band
d.line((290, 20, 290, 280), fill=(130, 54, 56))           # red VFO line splits it
x, y = find_vfo(win)
assert 250 <= x <= 330 and 20 <= y <= 280, (x, y)
assert find_vfo(Image.new("RGB", (400, 300), (24, 24, 24))) is None

# Tesseract output of the real MPXTool 2.10.03 table (x4, threshold 150), slips kept: SRE, MP�, "---".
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

sdr = read_sdr("VFO: 92,900 MHz\nPeak: -45,9 dBFS\nFloor: -74,1 dBFS\nSNR: 28,3 dB")
assert sdr == {"sdr_peak_dbfs": "-45.9", "sdr_floor_dbfs": "-74.1", "sdr_snr_db": "28.3"}, sdr
# OCR slips from the VM CSV: lost minus, trailing dot, lost digits -> blank or cleaned, never wrong
bad = read_sdr("Peak: -37.1. dBFS\nFloor: 276.6 dBFS\nSNR: 3 dB")
assert bad == {"sdr_peak_dbfs": "-37.1", "sdr_floor_dbfs": "", "sdr_snr_db": ""}, bad
assert read_sdr("SNR: 314,2 dB")["sdr_snr_db"] == "", "SNR >= 100 dB must be rejected"
print("OK")
