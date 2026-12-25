"""Local file validation, temporary directory hygiene, and OS file/folder opening."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Tuple

from config.settings import TEMP_DIR


def validate_pdf_upload(file_path: str | Path) -> Tuple[bool, str]:
    """Validate that a selected file exists, is a .pdf, is non-empty, and starts with %PDF-."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return False, f"File not found: {path.name}"
    if path.suffix.lower() != ".pdf":
        return False, f"Unsupported file type '{path.suffix}'. Only PDF files are allowed."
    if path.stat().st_size == 0:
        return False, f"File '{path.name}' is empty (0 bytes)."
    try:
        with path.open("rb") as fh:
            head = fh.read(512)
        if b"%PDF-" not in head:
            return False, f"File '{path.name}' does not have a valid PDF header."
    except OSError as exc:
        return False, f"Cannot read '{path.name}': {exc}"
    return True, "OK"


def clear_temp_directory(temp_dir: Path = TEMP_DIR) -> int:
    """Delete temporary artifacts safely and return count of removed items."""
    if not temp_dir.exists():
        return 0
    removed = 0
    for item in temp_dir.iterdir():
        try:
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)
            removed += 1
        except OSError:
            continue
    return removed


def open_path_in_os(target_path: str | Path) -> Tuple[bool, str]:
    """Open a file or folder using the native OS file manager / default viewer."""
    path = Path(target_path)
    if not path.exists():
        return False, f"Path does not exist: {path}"
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        elif os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return True, "Opened"
    except Exception as exc:
        return False, str(exc)


def open_containing_folder(file_path: str | Path) -> Tuple[bool, str]:
    """Open the directory containing a generated Excel file."""
    path = Path(file_path)
    folder = path if path.is_dir() else path.parent
    return open_path_in_os(folder)


def build_unique_excel_path(output_dir: str | Path, source_pdf_name: str, suffix: str = "") -> Path:
    """Create a collision-free .xlsx output filename."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(source_pdf_name).stem
    safe_stem = "".join(c if c.isalnum() or c in " -_." else "_" for c in stem).strip() or "Statement"
    tag = f"_{suffix}" if suffix else ""
    candidate = out_dir / f"{safe_stem}{tag}.xlsx"
    counter = 1
    while candidate.exists():
        candidate = out_dir / f"{safe_stem}{tag}_{counter}.xlsx"
        counter += 1
    return candidate
