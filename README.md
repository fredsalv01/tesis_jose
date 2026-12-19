# SDR / MPX logger

Logs SDR# and MPXTool values once per second. Capture and reading are separate steps, so a run can be read again later without measuring again.

1. **Capture**: each second it stores the latest SDR# SNR Logger row and the raw image of the MPXTool measurement table (`output/run_*/capture.csv` and `output/run_*/mpx/*.png`). Every row is written to disk at once, so Ctrl+C or a crash loses nothing.
2. **Processing**: after Ctrl+C it reads every table image and writes `output/run_*/readings.csv`.

The MPXTool table is read by comparing each character with exact templates of MPXTool's pixel font, not by OCR. A cell containing a character with no template (today the digit **6**, and the `---` shown when there is no signal) is left blank. Values are never guessed.

## Target environment

The Windows VM with SDR# v1.0.0.1921 (32-bit) and MPXTool 2.10.03.

- **SDR#:** open the SNR Logger panel, set the interval to 1 s and start it. The logger finds the SDR# folder from its running window and reads the newest `SDRSharp_*_SNR.csv` there. If SNR Logger writes somewhere else, pass that folder: `python logger.py "D:\folder"`. If the file is not written for 5 s, SNR Logger counts as stopped and those cells stay blank.
- **MPXTool:** keep its window visible and unobstructed, at its usual size. The table is cropped from the window.

## Run

1. Install Python 3.11+, then in this folder run `python -m pip install -r requirements.txt`. Tesseract is no longer needed.
2. Check: `python test_logger.py` prints `OK`.
3. Run `python logger.py`. Stop with Ctrl+C; it then builds `readings.csv` and lists how many MPXTool cells stayed blank.
4. To read a run again (for example after adding the "6" template): `python logger.py --process output\run_YYYYMMDD_HHMMSS`.

Images are saved in grayscale, about 26 KB each: roughly 90 MB per hour of capture.

Verify the readings against the applications before using them in a thesis or compliance assessment. This prototype does not determine regulatory compliance.
