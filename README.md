# StatementParser

A cross-platform (Windows & macOS) local desktop application built with **Python**, **PyWebView**, **PyMuPDF**, **pdfplumber**, **OpenCV**, **Tesseract OCR**, **Pandas**, and **OpenPyXL** to convert digital, scanned, and hybrid bank statement PDFs into structured, accounting-ready Excel (`.xlsx`) files.

---

## Direct Download (Windows)

- **[Download StatementParser Setup (v1.0.0)](https://github.com/Shruti-Diwani-1105/StatementParser/releases/latest/download/StatementParser_Setup_1.0.0.exe)** — Windows installer (`StatementParser_Setup_1.0.0.exe`)
- View all releases on the [Releases page](https://github.com/Shruti-Diwani-1105/StatementParser/releases)

> **Note:** For scanned or image-based PDFs (OCR), install [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) (`C:\Program Files\Tesseract-OCR\tesseract.exe`). Digital PDFs work out of the box.

---

## Key Features

- **100% Local & Private**: No cloud uploads or external APIs. All PDF parsing, OCR, validation, and Excel generation run offline on your machine.
- **Digital, Scanned & Hybrid PDF Support**:
  - Analyzes every page independently.
  - Uses coordinate-aware text and table extraction on digital pages.
  - Renders scanned or corrupted-font pages at high DPI, applies OpenCV preprocessing (denoising, CLAHE contrast enhancement, Hough deskewing, adaptive/Otsu thresholding), and runs Tesseract OCR.
- **Automatic Bank Detection**:
  - Multi-signal identification (IFSC prefix, header text, column layout, bank-specific keywords/regex) with confidence scores.
  - Supports **HDFC Bank, SBI, PNB, ICICI Bank, Axis Bank, Bank of Baroda, AU Small Finance Bank, Kotak Mahindra Bank, IDFC FIRST Bank, Union Bank of India, Canara Bank**, and **Generic/Unknown** fallback.
- **Multiline Narration to Single-Line Conversion**:
  - Accurately joins wrapped descriptions without merging adjacent transactions or swallowing debit/credit/balance values.
  - Preserves UPI IDs, UTR numbers, cheque numbers, and reference numbers as exact text strings (never converted to scientific notation).
- **Transaction Validation & Interactive Preview**:
  - Flags missing dates, invalid amounts, duplicates, low OCR confidence, and running balance mismatches (`Prev Balance - Debit + Credit = Current Balance`) for manual inline editing prior to export.
- **Flexible Excel Export**:
  - Bank-specific and Universal standardized `.xlsx` templates, column removal, frozen headers, auto-filters, SUM totals, and Summary sheets.

---

## Project Structure

```
StatementParser/
├── main.py                     # Desktop app entry point & PyWebView JS-Python bridge
├── requirements.txt
├── config/
│   ├── settings.py             # Paths, runtime directories, default preferences
│   └── bank_config.json        # Bank signatures, header aliases, Excel templates
├── backend/
│   ├── models.py               # Standardized Transaction & Analysis dataclasses
│   ├── pdf_detector.py         # Per-page Digital / Scanned / Hybrid / Encryption check
│   ├── image_preprocessor.py   # OpenCV deskew, denoise, contrast & thresholding
│   ├── ocr_engine.py           # Tesseract OCR with PDF-point coordinate mapping
│   ├── pdf_processor.py        # Unified page-by-page extraction engine
│   ├── bank_detector.py        # Multi-signal bank identification engine
│   ├── structure_detector.py   # Column boundary & statement header detector
│   ├── narration_processor.py  # Multiline narration joining & ID extraction
│   ├── transaction_extractor.py# Structure + Parser coordinator
│   ├── transaction_validator.py# Balance math, duplicate, date & OCR validation
│   ├── excel_generator.py      # OpenPyXL workbook formatter
│   ├── file_manager.py         # Safe upload checks, temp cleanup, OS file opening
│   └── pipeline.py             # Async background batch processing orchestrator
├── parsers/                    # Modular per-bank parser plugins
├── database/                   # SQLite local conversion history & settings
├── frontend/                   # HTML5 / CSS3 / Vanilla JS desktop UI
├── tests/                      # Automated unit & integration tests
└── build/                      # Windows (.exe / Inno Setup) & macOS (.app / .dmg) scripts
```

---

## Installation & Running from Source

### Prerequisites
1. **Python 3.11+**
2. **Tesseract OCR**:
   - **macOS**: `brew install tesseract`
   - **Windows**: Install Tesseract OCR from UB-Mannheim (`C:\Program Files\Tesseract-OCR\tesseract.exe`)

### Setup
```bash
cd StatementParser
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Run Desktop Application
```bash
python main.py
```

### Run CLI Single-File Conversion
```bash
python main.py --convert path/to/statement.pdf
# Or specify an explicit output file:
python main.py --convert path/to/statement.pdf --out path/to/statement.xlsx
```

### Run Automated Tests
```bash
pytest -v
```

---

## Adding a New Bank Parser

1. Add the bank's detection keywords, IFSC prefix, `header_aliases`, and `excel_template` inside `config/bank_config.json`.
2. Create a new module in `parsers/` (e.g., `parsers/indusind_parser.py`) inheriting from `BaseBankParser` and decorated with `@register_parser("INDUSIND")`.
3. Import the new module inside `_ensure_builtin_parsers_loaded()` in `parsers/registry.py`.
No changes to the UI, Excel generator, or pipeline are required.

---

## Packaging & Distribution

### Windows (.exe + Installer)
1. Run `build\windows\build_windows.bat` on Windows to generate `dist\StatementParser\StatementParser.exe` (bundles Python, PyWebView, dependencies, and local Tesseract if installed).
2. Compile `build\windows\installer.iss` with **Inno Setup 6** to produce `StatementParser_Setup_1.0.0.exe`.

### macOS (.app + DMG)
1. Run `./build/macos/build_macos.sh` on macOS:
   - Builds `dist/StatementParser.app`
   - Packages `dist/StatementParser-1.0.0-macOS.dmg`
2. **Architecture notes**:
   - Build natively on Apple Silicon (`arm64`) or Intel (`x86_64`), or pass `TARGET_ARCH=universal2 ./build/macos/build_macos.sh` when using universal Python frameworks and universal wheels.
3. **Code Signing & Notarization (macOS distribution)**:
   - Sign the `.app` with a Developer ID Application certificate using `build/macos/entitlements.plist`:
     ```bash
     codesign --deep --force --verify --verbose --options runtime \
       --entitlements build/macos/entitlements.plist \
       --sign "Developer ID Application: YOUR NAME (TEAMID)" \
       "dist/StatementParser.app"
     ```
   - Submit the `.dmg` to Apple Notarization via `xcrun notarytool submit` and staple with `xcrun stapler staple`.
