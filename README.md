# SDR / MPX logger prototype

Once per second it copies the latest SDR# SNR Logger row and reads the MPXTool measurement table by OCR. A CSV is written every 60 samples to `output/`.

## Target environment

This is intended to run on the Windows VM where SDR# v1.0.0.1921 (32-bit) and MPXTool 2.10.03 are installed.

- **SDR#:** open the SNR Logger panel, set the interval to 1 s and start it. The logger finds the SDR# folder from its running window and reads the newest `SDRSharp_*_SNR.csv` there; if SNR Logger writes elsewhere, pass that folder: `python logger.py "D:\folder"`. Its columns are copied with their own names, prefixed `SDR# `. A file not written for 5 s counts as stopped and leaves those cells blank.
- **MPXTool:** keep its window visible and unobstructed; the table is read from the screen. Check `output/check_mpx.png` after the first sample.

## Run from source

1. Install Python 3.11+ and Tesseract OCR on the VM (`winget install UB-Mannheim.TesseractOCR`, or the installer from https://github.com/UB-Mannheim/tesseract/wiki). `pip` does not install Tesseract itself.
2. In this folder run `python -m pip install -r requirements.txt`.
3. Check the parsers: `python test_logger.py` prints `OK`.
4. Run `python logger.py` in a terminal. Stop with Ctrl+C.

The MPXTool OCR only records the text it recognizes; blank cells mean OCR did not find a value, but it can also misread digits (0 read as 6 was seen). Verify every field against the application before using readings in a thesis or compliance assessment. This prototype does not determine regulatory compliance.

## Executable

After validating OCR, package on the target Windows machine with PyInstaller: `pyinstaller --onefile --console logger.py`. Tesseract must still be installed or bundled separately and its executable discoverable by pytesseract.
