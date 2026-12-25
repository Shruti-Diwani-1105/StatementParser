"""Background Conversion Pipeline coordinating all 8 processing stages."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.bank_detector import BankDetector
from backend.excel_generator import ExcelGenerator
from backend.file_manager import build_unique_excel_path, clear_temp_directory, validate_pdf_upload
from backend.models import ConversionResult, PDFDocumentAnalysis
from backend.ocr_engine import OCREngine
from backend.pdf_detector import PDFDetector
from backend.pdf_processor import PDFProcessor
from backend.transaction_extractor import TransactionExtractor
from backend.transaction_validator import TransactionValidator
from config.settings import TEMP_DIR
from database.database import AppDatabase

PROCESSING_STAGES = [
    "Reading PDF",
    "Detecting PDF type",
    "Detecting bank",
    "Detecting statement structure",
    "Extracting transactions",
    "Combining multiline narration",
    "Validating transaction data",
    "Ready for preview & Excel export",
]


@dataclass
class BatchProgress:
    """Thread-safe snapshot of active background conversion progress."""

    batch_id: str
    status: str = "idle"  # 'idle' | 'running' | 'completed' | 'error'
    total_files: int = 0
    completed_files: int = 0
    current_file: str = ""
    stage_index: int = 0
    stage_name: str = ""
    progress_percent: int = 0
    pages_processed: int = 0
    total_pages: int = 0
    transactions_extracted: int = 0
    results: List[Dict[str, Any]] = field(default_factory=list)
    error_message: str = ""


class ConversionPipeline:
    """Executes single and batch PDF-to-transactions conversions asynchronously."""

    def __init__(self, db: Optional[AppDatabase] = None) -> None:
        self.db = db or AppDatabase()
        self.bank_detector = BankDetector()
        self.excel_generator = ExcelGenerator()
        self._lock = threading.Lock()
        self._progress = BatchProgress(batch_id="")
        self._jobs: Dict[str, ConversionResult] = {}
        self._analyses: Dict[str, PDFDocumentAnalysis] = {}

    def get_progress(self) -> Dict[str, Any]:
        with self._lock:
            return asdict(self._progress)

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            res = self._jobs.get(job_id)
            return res.to_dict() if res else None

    def get_all_jobs(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [res.to_dict() for res in self._jobs.values()]

    def start_batch(self, file_items: List[Dict[str, Any]]) -> str:
        """
        Launch asynchronous background processing for one or multiple PDF files.
        Each item in file_items is {'path': str, 'password': Optional[str]}.
        """
        batch_id = str(uuid.uuid4())[:8]
        with self._lock:
            self._jobs.clear()
            self._analyses.clear()
            self._progress = BatchProgress(
                batch_id=batch_id,
                status="running",
                total_files=len(file_items),
                completed_files=0,
                current_file=Path(file_items[0]["path"]).name if file_items else "",
                stage_index=1,
                stage_name=PROCESSING_STAGES[0],
                progress_percent=2,
            )

        thread = threading.Thread(
            target=self._run_batch_worker,
            args=(batch_id, file_items),
            daemon=True,
        )
        thread.start()
        return batch_id

    def process_single_sync(
        self, file_path: str | Path, password: Optional[str] = None, record_db: bool = True
    ) -> ConversionResult:
        """Process a single PDF synchronously (used by tests and CLI/batch worker)."""
        t0 = time.time()
        path = Path(file_path)
        job_id = str(uuid.uuid4())[:8]
        prefs = self.db.get_preferences()

        valid_file, err_msg = validate_pdf_upload(path)
        if not valid_file:
            res = ConversionResult(
                job_id=job_id,
                file_path=str(path),
                file_name=path.name,
                file_size_bytes=path.stat().st_size if path.exists() else 0,
                status="failed",
                error_message=err_msg,
                processing_time_sec=round(time.time() - t0, 2),
            )
            if record_db:
                self.db.record_conversion(
                    job_id, path.name, "GENERIC", "Unknown / Generic Bank", "unknown", 0, 0, 0, 0, "failed", "", err_msg
                )
            return res

        ocr_engine = OCREngine(
            dpi=int(prefs.get("ocr_dpi", 300)),
            language=str(prefs.get("ocr_language", "eng")),
            psm=int(prefs.get("ocr_psm", 6)),
            tesseract_cmd=str(prefs.get("tesseract_cmd", "") or "") or None,
            enable_deskew=bool(prefs.get("enable_deskew", True)),
            enable_denoise=bool(prefs.get("enable_denoise", True)),
            enable_contrast_enhance=bool(prefs.get("enable_contrast_enhance", True)),
        )
        pdf_detector = PDFDetector()
        pdf_processor = PDFProcessor(ocr_engine=ocr_engine, pdf_detector=pdf_detector)
        extractor = TransactionExtractor()
        validator = TransactionValidator(balance_tolerance=float(prefs.get("balance_tolerance", 0.05)))

        self._update_stage(1, "Reading PDF", file_name=path.name)
        detection_summary = pdf_detector.inspect_pdf(path, password=password)
        self._update_stage(2, "Detecting PDF type", total_pages=detection_summary.page_count)

        if not detection_summary.is_valid:
            err = detection_summary.error_message or "Failed to read PDF."
            res = ConversionResult(
                job_id=job_id,
                file_path=str(path),
                file_name=path.name,
                file_size_bytes=detection_summary.file_size_bytes,
                status="failed",
                error_message=err,
                pdf_type=detection_summary.pdf_type,
                page_count=detection_summary.page_count,
                processing_time_sec=round(time.time() - t0, 2),
            )
            if record_db:
                self.db.record_conversion(
                    job_id, path.name, "GENERIC", "Unknown / Generic Bank",
                    detection_summary.pdf_type, 0, 0, 0, 0, "failed", "", err
                )
            return res

        def on_page(page_num: int, total_pages: int, _msg: str) -> None:
            self._update_stage(2, "Detecting PDF type", pages_processed=page_num, total_pages=total_pages)

        doc_analysis = pdf_processor.process_pdf(path, password=password, progress_callback=on_page)
        if doc_analysis.error_message:
            res = ConversionResult(
                job_id=job_id,
                file_path=str(path),
                file_name=path.name,
                file_size_bytes=doc_analysis.file_size_bytes,
                status="failed",
                error_message=doc_analysis.error_message,
                pdf_type=doc_analysis.pdf_type,
                page_count=doc_analysis.page_count,
                processing_time_sec=round(time.time() - t0, 2),
            )
            if record_db:
                self.db.record_conversion(
                    job_id, path.name, "GENERIC", "Unknown / Generic Bank",
                    doc_analysis.pdf_type, 0, 0, 0, 0, "failed", "", doc_analysis.error_message
                )
            return res

        self._update_stage(3, "Detecting bank")
        bank_res = self.bank_detector.detect_from_analysis(doc_analysis)

        self._update_stage(4, "Detecting statement structure")
        self._update_stage(5, "Extracting transactions")
        txns, structure, ext_conf = extractor.extract(doc_analysis, bank_code=bank_res.bank_code)

        self._update_stage(6, "Combining multiline narration", txns_count=len(txns))
        self._update_stage(7, "Validating transaction data", txns_count=len(txns))
        validated_txns, val_summary = validator.validate(txns)

        status = "success" if validated_txns else "partial"
        err_note = None if validated_txns else "No transactions could be extracted from this PDF."

        res = ConversionResult(
            job_id=job_id,
            file_path=str(path),
            file_name=path.name,
            file_size_bytes=doc_analysis.file_size_bytes,
            status=status,
            error_message=err_note,
            pdf_type=doc_analysis.pdf_type,
            page_count=doc_analysis.page_count,
            bank_code=bank_res.bank_code,
            bank_name=bank_res.bank_name,
            bank_confidence=bank_res.confidence,
            extraction_confidence=ext_conf,
            detection_signals=bank_res.signals,
            statement_metadata={
                "ifsc": bank_res.ifsc_found,
                "account_number_masked": bank_res.account_number_masked,
                "statement_period": bank_res.statement_period,
                "average_ocr_confidence": doc_analysis.average_ocr_confidence,
                "structure_method": structure.detection_method,
            },
            detected_columns=structure.detected_fields,
            transactions=validated_txns,
            validation_summary=asdict(val_summary),
            processing_time_sec=round(time.time() - t0, 2),
        )

        with self._lock:
            self._jobs[job_id] = res
            self._analyses[job_id] = doc_analysis

        if record_db:
            self.db.record_conversion(
                job_id=job_id,
                file_name=path.name,
                bank_code=res.bank_code,
                bank_name=res.bank_name,
                pdf_type=res.pdf_type,
                transaction_count=len(validated_txns),
                valid_count=val_summary.valid_count,
                review_count=val_summary.review_count,
                failed_count=val_summary.failed_count,
                status=status,
                error_message=err_note or "",
            )

        if prefs.get("auto_cleanup_temp", True):
            clear_temp_directory()

        self._update_stage(8, "Ready for preview & Excel export", txns_count=len(validated_txns))
        return res

    def reparse_job_with_bank(self, job_id: str, new_bank_code: str) -> Optional[Dict[str, Any]]:
        """Re-extract transactions for an already-parsed PDF when user manually overrides the bank."""
        with self._lock:
            job = self._jobs.get(job_id)
            doc_analysis = self._analyses.get(job_id)
        if not job or not doc_analysis:
            return None

        prefs = self.db.get_preferences()
        extractor = TransactionExtractor()
        validator = TransactionValidator(balance_tolerance=float(prefs.get("balance_tolerance", 0.05)))
        txns, structure, ext_conf = extractor.extract(doc_analysis, bank_code=new_bank_code)
        validated_txns, val_summary = validator.validate(txns)

        bank_cfg = self.bank_detector.banks.get(new_bank_code.upper(), {})
        bank_name = bank_cfg.get("display_name", new_bank_code)

        job.bank_code = new_bank_code.upper()
        job.bank_name = bank_name
        job.bank_confidence = 1.0
        job.extraction_confidence = ext_conf
        job.detected_columns = structure.detected_fields
        job.transactions = validated_txns
        job.validation_summary = asdict(val_summary)
        job.status = "success" if validated_txns else "partial"
        return job.to_dict()

    def update_job_transactions(self, job_id: str, updated_txns: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Persist user edits made in the Preview screen and re-run validation."""
        with self._lock:
            job = self._jobs.get(job_id)
        if not job:
            return None

        prefs = self.db.get_preferences()
        validator = TransactionValidator(balance_tolerance=float(prefs.get("balance_tolerance", 0.05)))
        validated_txns, val_summary = validator.validate(updated_txns)
        job.transactions = validated_txns
        job.validation_summary = asdict(val_summary)
        return job.to_dict()

    def export_job_to_excel(
        self,
        job_id: str,
        output_dir: Optional[str] = None,
        template_mode: str = "bank_specific",
        excluded_columns: Optional[List[str]] = None,
        custom_filename: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
        if not job:
            return {"ok": False, "error": "Conversion job not found."}

        prefs = self.db.get_preferences()
        pdf_path = Path(job.file_path).resolve()
        # Export directly into the folder where the PDF was uploaded (unless staged in TEMP_DIR)
        if TEMP_DIR.resolve() not in pdf_path.parents:
            source_dir = pdf_path.parent
        elif prefs.get("default_export_dir"):
            source_dir = Path(prefs["default_export_dir"])
        else:
            source_dir = Path.home() / "Downloads"

        dest_dir = Path(output_dir) if output_dir else source_dir
        if custom_filename:
            fname = custom_filename if custom_filename.lower().endswith(".xlsx") else f"{custom_filename}.xlsx"
            out_path = dest_dir / fname
        else:
            out_path = build_unique_excel_path(dest_dir, job.file_name)

        saved_path = self.excel_generator.generate(
            transactions=job.transactions,
            output_path=out_path,
            bank_code=job.bank_code,
            bank_name=job.bank_name,
            template_mode=template_mode,
            excluded_columns=excluded_columns,
            statement_metadata=job.statement_metadata,
            detected_columns=job.detected_columns,
        )
        self.db.update_export_path(job_id, str(saved_path))
        return {"ok": True, "output_path": str(saved_path)}

    def _run_batch_worker(self, batch_id: str, file_items: List[Dict[str, Any]]) -> None:
        results: List[Dict[str, Any]] = []
        try:
            for idx, item in enumerate(file_items):
                res = self.process_single_sync(
                    file_path=item["path"],
                    password=item.get("password"),
                    record_db=True,
                )
                results.append(res.to_dict())
                with self._lock:
                    if self._progress.batch_id != batch_id:
                        return
                    self._progress.completed_files = idx + 1
                    self._progress.results = results
                    self._progress.progress_percent = int(((idx + 1) / max(1, len(file_items))) * 100)
            with self._lock:
                self._progress.status = "completed"
                self._progress.progress_percent = 100
                self._progress.stage_name = "Completed"
        except Exception as exc:
            with self._lock:
                self._progress.status = "error"
                self._progress.error_message = str(exc)

    def _update_stage(
        self,
        stage_index: int,
        stage_name: str,
        file_name: Optional[str] = None,
        pages_processed: Optional[int] = None,
        total_pages: Optional[int] = None,
        txns_count: Optional[int] = None,
    ) -> None:
        with self._lock:
            if self._progress.status != "running":
                return
            self._progress.stage_index = stage_index
            self._progress.stage_name = stage_name
            if file_name is not None:
                self._progress.current_file = file_name
            if pages_processed is not None:
                self._progress.pages_processed = pages_processed
            if total_pages is not None:
                self._progress.total_pages = total_pages
            if txns_count is not None:
                self._progress.transactions_extracted = txns_count

            file_frac = self._progress.completed_files / max(1, self._progress.total_files)
            stage_frac = (stage_index / len(PROCESSING_STAGES)) / max(1, self._progress.total_files)
            self._progress.progress_percent = min(99, max(2, int((file_frac + stage_frac) * 100)))
