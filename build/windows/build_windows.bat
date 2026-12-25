@echo off
setlocal enabledelayedexpansion

echo ============================================
echo  Building StatementParser (Windows)
echo ============================================

cd /d "%~dp0..\.."

if not exist ".venv\Scripts\python.exe" (
    echo Creating Python virtual environment...
    python -m venv .venv
)

call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt

echo Running PyInstaller...
pyinstaller --noconfirm --clean build\windows\statement_parser.spec

if exist "C:\Program Files\Tesseract-OCR\tesseract.exe" (
    echo Bundling local Tesseract OCR runtime into dist...
    xcopy /E /I /Y "C:\Program Files\Tesseract-OCR" "dist\StatementParser\tesseract"
) else (
    echo [NOTE] Tesseract-OCR not found at C:\Program Files\Tesseract-OCR.
    echo        Place tesseract binaries inside dist\StatementParser\tesseract or install Tesseract-OCR via the Inno Setup installer.
)

echo.
echo Build complete: dist\StatementParser\StatementParser.exe
echo To build a Windows Setup installer, compile build\windows\installer.iss with Inno Setup 6.
endlocal
