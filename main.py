"""Main entry point and PyWebView Desktop API for StatementParser."""

from __future__ import annotations

import argparse
import base64
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import webview

from backend.excel_generator import ExcelGenerator
from backend.file_manager import (
    build_unique_excel_path,
    clear_temp_directory,
    open_containing_folder,
    open_path_in_os,
    validate_pdf_upload,
)
from backend.ocr_engine import OCREngine
from backend.pipeline import ConversionPipeline
from config.settings import (
    APP_NAME,
    APP_VERSION,
    FRONTEND_DIR,
    TEMP_DIR,
    ensure_runtime_directories,
)
from database.database import AppDatabase
from parsers.registry import list_registered_banks


class StatementParserAPI:
    """Bridge API exposed to the HTML/JS frontend via window.pywebview.api."""

    def __init__(self) -> None:
        ensure_runtime_directories()
        self.db = AppDatabase()
        self.pipeline = ConversionPipeline(db=self.db)
        self.excel_generator = ExcelGenerator()
        self._window: Optional[webview.Window] = None

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    # ---- Dashboard & Settings ----
    def get_dashboard_data(self) -> Dict[str, Any]:
        return {
            "stats": self.db.get_dashboard_stats(),
            "history": self.db.get_recent_history(limit=30),
            "banks": list_registered_banks(),
        }

    def get_preferences(self) -> Dict[str, Any]:
        return self.db.get_preferences()

    def save_preferences(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        return self.db.save_preferences(updates or {})

    def delete_history_item(self, conversion_id: int) -> Dict[str, Any]:
        deleted = self.db.delete_conversion(conversion_id)
        return {"ok": deleted > 0, "deleted": deleted}

    def clear_history(self) -> Dict[str, Any]:
        count = self.db.clear_history()
        return {"ok": True, "deleted": count}

    def clear_temp_files(self) -> Dict[str, Any]:
        removed = clear_temp_directory()
        return {"ok": True, "removed": removed}

    def test_tesseract(self, custom_cmd: str = "") -> Dict[str, Any]:
        engine = OCREngine(tesseract_cmd=custom_cmd or None)
        ok, message = engine.is_available()
        return {"ok": ok, "message": message}

    # ---- Native Dialogs & File Staging ----
    def pick_pdf_files(self) -> Dict[str, Any]:
        if not self._window:
            return {"ok": False, "paths": []}
        try:
            dialog_type = getattr(webview, "FileDialog", None)
            mode = dialog_type.OPEN if dialog_type else webview.OPEN_DIALOG
            selected = self._window.create_file_dialog(
                mode,
                allow_multiple=True,
                file_types=("PDF Documents (*.pdf)",),
            )
            paths = list(selected) if selected else []
            return {"ok": True, "paths": paths}
        except Exception as exc:
            return {"ok": False, "paths": [], "error": str(exc)}

    def pick_folder(self) -> Dict[str, Any]:
        if not self._window:
            return {"ok": False, "path": ""}
        try:
            dialog_type = getattr(webview, "FileDialog", None)
            mode = dialog_type.FOLDER if dialog_type else webview.FOLDER_DIALOG
            selected = self._window.create_file_dialog(mode)
            path = selected[0] if selected else ""
            return {"ok": True, "path": path}
        except Exception as exc:
            return {"ok": False, "path": "", "error": str(exc)}

    def inspect_upload_candidate(self, file_path: str) -> Dict[str, Any]:
        ok, msg = validate_pdf_upload(file_path)
        if not ok:
            return {"ok": False, "error": msg}
        p = Path(file_path)
        return {
            "ok": True,
            "name": p.name,
            "size": p.stat().st_size,
            "path": str(p.resolve()),
        }

    def stage_dropped_pdf(self, filename: str, b64_content: str) -> Dict[str, Any]:
        """Save browser-dropped PDF bytes securely into TEMP_DIR for local processing."""
        try:
            TEMP_DIR.mkdir(parents=True, exist_ok=True)
            safe_name = Path(filename).name
            dest = TEMP_DIR / f"{uuid.uuid4().hex[:8]}_{safe_name}"
            raw_bytes = base64.b64decode(b64_content)
            dest.write_bytes(raw_bytes)
            ok, msg = validate_pdf_upload(dest)
            if not ok:
                dest.unlink(missing_ok=True)
                return {"ok": False, "error": msg}
            return {
                "ok": True,
                "name": safe_name,
                "size": len(raw_bytes),
                "path": str(dest.resolve()),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ---- Conversion & Preview ----
    def start_conversion(self, file_items: List[Dict[str, Any]]) -> Dict[str, Any]:
        batch_id = self.pipeline.start_batch(file_items)
        return {"ok": True, "batch_id": batch_id}

    def get_conversion_progress(self) -> Dict[str, Any]:
        return self.pipeline.get_progress()

    def reparse_with_bank(self, job_id: str, bank_code: str) -> Optional[Dict[str, Any]]:
        return self.pipeline.reparse_job_with_bank(job_id, bank_code)

    def save_transaction_edits(
        self, job_id: str, transactions: List[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        return self.pipeline.update_job_transactions(job_id, transactions)

    # ---- Export ----
    def get_export_template_columns(
        self, bank_code: str = "GENERIC", template_mode: str = "bank_specific"
    ) -> List[Dict[str, str]]:
        return self.excel_generator.get_template_columns(
            bank_code=bank_code, template_mode=template_mode
        )

    def export_to_excel(self, options: Dict[str, Any]) -> Dict[str, Any]:
        return self.pipeline.export_job_to_excel(
            job_id=options.get("job_id", ""),
            output_dir=options.get("output_dir") or None,
            template_mode=options.get("template_mode", "bank_specific"),
            excluded_columns=options.get("excluded_columns") or [],
            custom_filename=options.get("custom_filename") or None,
        )

    def export_multi_to_excel(self, options: Dict[str, Any]) -> Dict[str, Any]:
        jobs = self.pipeline.get_all_jobs()
        if not jobs:
            return {"ok": False, "error": "No processed statements available."}
        prefs = self.db.get_preferences()
        first_pdf = Path(jobs[0]["file_path"]).resolve()
        if TEMP_DIR.resolve() not in first_pdf.parents:
            default_dir = first_pdf.parent
        elif prefs.get("default_export_dir"):
            default_dir = Path(prefs["default_export_dir"])
        else:
            default_dir = Path.home() / "Downloads"

        dest_dir = Path(options.get("output_dir")) if options.get("output_dir") else default_dir
        custom_name = (options.get("custom_filename") or "").strip()
        if custom_name:
            fname = custom_name if custom_name.lower().endswith(".xlsx") else f"{custom_name}.xlsx"
            out_path = dest_dir / fname
        else:
            out_path = build_unique_excel_path(dest_dir, "Combined_Statements", suffix="batch")

        saved = self.excel_generator.generate_multi_statement_workbook(
            statements=jobs,
            output_path=out_path,
            template_mode=options.get("template_mode", "universal"),
            excluded_columns=options.get("excluded_columns") or [],
        )
        return {"ok": True, "output_path": str(saved)}

    def open_file(self, path: str) -> Dict[str, Any]:
        ok, msg = open_path_in_os(path)
        return {"ok": ok, "message": msg}

    def open_folder(self, path: str) -> Dict[str, Any]:
        ok, msg = open_containing_folder(path)
        return {"ok": ok, "message": msg}


def run_desktop_app(debug: bool = False) -> None:
    api = StatementParserAPI()
    entry_html = str((FRONTEND_DIR / "index.html").resolve())
    window = webview.create_window(
        title=f"{APP_NAME} v{APP_VERSION}",
        url=entry_html,
        js_api=api,
        width=1280,
        height=840,
        min_size=(980, 660),
    )
    api.attach_window(window)
    webview.start(debug=debug, http_server=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--debug", action="store_true", help="Enable PyWebView developer tools")
    parser.add_argument("--convert", type=str, help="Convert a PDF directly from CLI and print JSON summary")
    parser.add_argument("--out", type=str, help="Output Excel path when using --convert")
    args = parser.parse_args()

    if args.convert:
        import json

        ensure_runtime_directories()
        pipeline = ConversionPipeline()
        res = pipeline.process_single_sync(args.convert)
        if res.transactions:
            if args.out:
                out_path = Path(args.out)
            else:
                src_pdf = Path(args.convert).resolve()
                out_path = build_unique_excel_path(src_pdf.parent, src_pdf.name)
            ExcelGenerator().generate(
                transactions=res.transactions,
                output_path=out_path,
                bank_code=res.bank_code,
                bank_name=res.bank_name,
                statement_metadata=res.statement_metadata,
            )
        print(json.dumps({
            "status": res.status,
            "bank_code": res.bank_code,
            "bank_name": res.bank_name,
            "pdf_type": res.pdf_type,
            "transactions": len(res.transactions),
            "validation_summary": res.validation_summary,
            "error_message": res.error_message,
        }, indent=2))
        sys.exit(0 if res.status != "failed" else 1)

    run_desktop_app(debug=args.debug)


if __name__ == "__main__":
    main()
