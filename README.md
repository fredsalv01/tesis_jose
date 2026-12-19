# SDR / MPX logger prototype

Captures visible SDR# and MPXTool windows and attempts to OCR requested values once per second. A CSV is written every 60 samples to `output/`.

## Target environment

This is intended to run on the Windows VM where SDR# v1.0.0.1921 (32-bit) and MPXTool 2.10.03 are installed. Keep both windows visible and unobstructed. SDR# Peak/Floor/SNR depend on its spectrum hover tooltip; the logger moves the mouse onto the tuned filter band itself whenever the tooltip is missing, so leave the mouse alone while it runs.

## Run from source

1. Install Python 3.11+ and Tesseract OCR on the VM (`winget install UB-Mannheim.TesseractOCR`, or the installer from https://github.com/UB-Mannheim/tesseract/wiki). `pip` does not install Tesseract itself.
2. In this folder run `python -m pip install -r requirements.txt`.
3. Run `python logger.py` in a terminal. Stop with Ctrl+C.

The current parser is an initial OCR scaffold and needs validation against a real VM screenshot. It only records the visible text it recognizes; blank cells mean OCR did not find a value. Verify every field against the application before using readings in a thesis or compliance assessment. This prototype does not determine regulatory compliance.

## Executable

After validating OCR, package on the target Windows machine with PyInstaller: `pyinstaller --onefile --console logger.py`. Tesseract must still be installed or bundled separately and its executable discoverable by pytesseract.
