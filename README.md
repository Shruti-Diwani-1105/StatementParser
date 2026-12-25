<div align="center">

<img src="frontend/assets/logo.png" alt="StatementParser Logo" width="88" />

# StatementParser

**Convert digital, scanned, and hybrid bank statement PDFs into clean, accounting-ready Excel (`.xlsx`) files — 100% offline.**

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS-0078D6?style=for-the-badge&logo=windows&logoColor=white)](#direct-download-windows)
[![100% Local](https://img.shields.io/badge/Privacy-100%25%20Offline-2EA44F?style=for-the-badge)](#key-features)

<br />

[![Download Windows Setup](https://img.shields.io/badge/Download_for_Windows-StatementParser_Setup_1.0.0.exe-0078D6?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/Shruti-Diwani-1105/StatementParser/releases/latest/download/StatementParser_Setup_1.0.0.exe)

</div>

---

## Direct Download (Windows)

- **[Download StatementParser Setup (v1.0.0)](https://github.com/Shruti-Diwani-1105/StatementParser/releases/latest/download/StatementParser_Setup_1.0.0.exe)** — Windows installer (`StatementParser_Setup_1.0.0.exe`)

> **Note:** Digital PDFs work out of the box. For scanned or image-based PDFs (OCR), install [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) at `C:\Program Files\Tesseract-OCR\tesseract.exe`.

---

## Key Features

| Feature | Description |
| :--- | :--- |
| **100% Local & Private** | Zero cloud uploads or external APIs. Parsing, OCR, validation, and Excel export run completely offline. |
| **Digital, Scanned & Hybrid PDFs** | Analyzes each page independently—coordinate-aware extraction for digital pages, and high-DPI rendering + OpenCV preprocessing (denoising, CLAHE contrast, Hough deskewing, adaptive/Otsu thresholding) + Tesseract OCR for scanned pages. |
| **Automatic Bank Detection** | Multi-signal identification (IFSC prefix, header text, column layout, bank-specific keywords/regex) with confidence scoring. |
| **Multiline Narration Joining** | Merges wrapped transaction descriptions onto a single row without swallowing debit/credit/balance values, while preserving UPI IDs, UTRs, and cheque/reference numbers as exact text strings. |
| **Validation & Interactive Preview** | Flags missing dates, invalid amounts, duplicates, low OCR confidence, and running balance mismatches (`Prev Balance - Debit + Credit = Current Balance`) for inline editing before export. |
| **Accounting-Ready Excel Export** | Bank-specific and Universal `.xlsx` templates with column removal, frozen headers, auto-filters, `SUM` totals, and Summary sheets. |

---

## Supported Banks

- **HDFC Bank**
- **State Bank of India (SBI)**
- **Punjab National Bank (PNB)**
- **ICICI Bank**
- **Axis Bank**
- **Bank of Baroda**
- **AU Small Finance Bank**
- **Kotak Mahindra Bank**
- **IDFC FIRST Bank**
- **Union Bank of India**
- **Canara Bank**
- **Generic / Unknown** fallback for other statements

---

## Tech Stack

- **Desktop GUI:** PyWebView + HTML5 / CSS3 / Vanilla JS
- **PDF & OCR:** PyMuPDF, `pdfplumber`, OpenCV, Tesseract OCR (`pytesseract`)
- **Data & Export:** Pandas, OpenPyXL, NumPy
- **Local Storage:** SQLite (`database/`)

---

## Installation & Running from Source

### Prerequisites
1. **Python 3.11+**
2. **Tesseract OCR** *(optional, required only for scanned/hybrid PDFs)*:
   - **Windows:** Install from [UB-Mannheim](https://github.com/UB-Mannheim/tesseract/wiki) (`C:\Program Files\Tesseract-OCR\tesseract.exe`)
   - **macOS:** `brew install tesseract`

### Setup
```bash
git clone https://github.com/Shruti-Diwani-1105/StatementParser.git
cd StatementParser
python -m venv .venv
```

Activate the virtual environment and install dependencies:

- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  pip install -r requirements.txt
  ```
- **macOS / Linux:**
  ```bash
  source .venv/bin/activate
  pip install -r requirements.txt
  ```

### Usage

- **Launch Desktop App:**
  ```bash
  python main.py
  ```
- **CLI Single-File Conversion:**
  ```bash
  python main.py --convert path/to/statement.pdf
  # Or specify an explicit output file:
  python main.py --convert path/to/statement.pdf --out path/to/statement.xlsx
  ```
- **Run Automated Tests:**
  ```bash
  pytest -v
  ```

---

<details>
<summary><strong>Project Structure</strong></summary>

```text
StatementParser/
├── main.py                      # Desktop app entry point & PyWebView JS-Python bridge
├── requirements.txt
├── config/
│   ├── settings.py              # Paths, runtime directories, default preferences
│   └── bank_config.json         # Bank signatures, header aliases, Excel templates
├── backend/
│   ├── models.py                # Standardized Transaction & Analysis dataclasses
│   ├── pdf_detector.py          # Per-page Digital / Scanned / Hybrid / Encryption check
│   ├── image_preprocessor.py    # OpenCV deskew, denoise, contrast & thresholding
│   ├── ocr_engine.py            # Tesseract OCR with PDF-point coordinate mapping
│   ├── pdf_processor.py         # Unified page-by-page extraction engine
│   ├── bank_detector.py         # Multi-signal bank identification engine
│   ├── structure_detector.py    # Column boundary & statement header detector
│   ├── narration_processor.py   # Multiline narration joining & ID extraction
│   ├── transaction_extractor.py # Structure + Parser coordinator
│   ├── transaction_validator.py # Balance math, duplicate, date & OCR validation
│   ├── excel_generator.py       # OpenPyXL workbook formatter
│   ├── file_manager.py          # Safe upload checks, temp cleanup, OS file opening
│   └── pipeline.py              # Async background batch processing orchestrator
├── parsers/                     # Modular per-bank parser plugins
├── database/                    # SQLite local conversion history & settings
├── frontend/                    # HTML5 / CSS3 / Vanilla JS desktop UI
├── tests/                       # Automated unit & integration tests
└── build/                       # Windows (.exe / Inno Setup) & macOS (.app / .dmg) scripts
```

</details>

<details>
<summary><strong>Adding a New Bank Parser</strong></summary>

1. Add the bank's detection keywords, IFSC prefix, `header_aliases`, and `excel_template` inside `config/bank_config.json`.
2. Create a new module in `parsers/` (e.g., `parsers/indusind_parser.py`) inheriting from `BaseBankParser` and decorated with `@register_parser("INDUSIND")`.
3. Import the new module inside `_ensure_builtin_parsers_loaded()` in `parsers/registry.py`.

No changes to the UI, Excel generator, or pipeline are required.

</details>

<details>
<summary><strong>Packaging & Distribution (Windows & macOS)</strong></summary>

### Windows (`.exe` + Installer)
1. Run `build\windows\build_windows.bat` on Windows to generate `dist\StatementParser\StatementParser.exe` (bundles Python, PyWebView, dependencies, and local Tesseract if installed).
2. Compile `build\windows\installer.iss` with **Inno Setup 6** to produce `dist\installer\StatementParser_Setup_1.0.0.exe`.

### macOS (`.app` + `.dmg`)
1. Run `./build/macos/build_macos.sh` on macOS:
   - Builds `dist/StatementParser.app`
   - Packages `dist/StatementParser-1.0.0-macOS.dmg`
2. **Architecture notes:** Build natively on Apple Silicon (`arm64`) or Intel (`x86_64`), or pass `TARGET_ARCH=universal2 ./build/macos/build_macos.sh` when using universal Python frameworks and wheels.
3. **Code Signing & Notarization:**
   ```bash
   codesign --deep --force --verify --verbose --options runtime \
     --entitlements build/macos/entitlements.plist \
     --sign "Developer ID Application: YOUR NAME (TEAMID)" \
     "dist/StatementParser.app"
   ```
   Submit the `.dmg` to Apple Notarization via `xcrun notarytool submit` and staple with `xcrun stapler staple`.

</details>
