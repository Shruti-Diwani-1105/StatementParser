"""Application configuration and path resolution for StatementParser."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict


def get_base_dir() -> Path:
    """Return the application root directory, supporting PyInstaller bundles."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def get_user_data_dir() -> Path:
    """Return a writable per-user directory for SQLite DB, exports, and temp files."""
    env_override = os.environ.get("STATEMENT_PARSER_DATA_DIR")
    if env_override:
        override_path = Path(env_override)
        override_path.mkdir(parents=True, exist_ok=True)
        return override_path

    if getattr(sys, "frozen", False):
        if sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support" / "StatementParser"
        elif os.name == "nt":
            appdata = os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))
            base = Path(appdata) / "StatementParser"
        else:
            base = Path.home() / ".local" / "share" / "StatementParser"
        try:
            base.mkdir(parents=True, exist_ok=True)
            return base
        except PermissionError:
            fallback = Path(tempfile.gettempdir()) / "StatementParser"
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback
    return get_base_dir()


BASE_DIR: Path = get_base_dir()
USER_DATA_DIR: Path = get_user_data_dir()

CONFIG_DIR: Path = BASE_DIR / "config"
FRONTEND_DIR: Path = BASE_DIR / "frontend"
BANK_CONFIG_PATH: Path = CONFIG_DIR / "bank_config.json"

DB_PATH: Path = USER_DATA_DIR / "database" / "converter.db"
TEMP_DIR: Path = USER_DATA_DIR / "temp"

APP_NAME = "StatementParser"
APP_VERSION = "1.0.0"

DEFAULT_PREFERENCES: Dict[str, Any] = {
    "default_export_dir": "",
    "ocr_dpi": 300,
    "ocr_language": "eng",
    "ocr_psm": 6,
    "enable_deskew": True,
    "enable_denoise": True,
    "enable_contrast_enhance": True,
    "auto_cleanup_temp": True,
    "default_template": "bank_specific",  # 'bank_specific' | 'universal'
    "theme": "light",  # 'light' | 'slate'
    "balance_tolerance": 0.05,
    "tesseract_cmd": "",
}


def load_bank_config() -> Dict[str, Any]:
    """Load bank metadata, detection signatures, and Excel templates from bank_config.json."""
    if not BANK_CONFIG_PATH.exists():
        return {"banks": {}, "universal_columns": []}
    with BANK_CONFIG_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def ensure_runtime_directories() -> None:
    """Create required writable directories if they do not exist."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
