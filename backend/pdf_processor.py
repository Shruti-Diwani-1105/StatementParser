"""Unified PDF Processing Engine supporting Digital, Scanned, and Hybrid PDFs."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional

import fitz
import pdfplumber

from backend.models import PageContent, PDFDocumentAnalysis, TextLine, TextWord
from backend.ocr_engine import OCREngine, cluster_words_into_lines
from backend.pdf_detector import PDFDetector


class PDFProcessor:
    """
    Processes each page of a PDF independently:
    - Digital pages: extract positioned words via PyMuPDF and structured tables via pdfplumber.
    - Scanned pages: render at high DPI, preprocess with OpenCV, and run Tesseract OCR.
    - Hybrid PDFs: combine digital extraction on digital pages with OCR on scanned pages.
    """

    def __init__(
        self,
        ocr_engine: Optional[OCREngine] = None,
        pdf_detector: Optional[PDFDetector] = None,
    ) -> None:
        self.pdf_detector = pdf_detector or PDFDetector()
        self.ocr_engine = ocr_engine or OCREngine()

    def process_pdf(
        self,
        file_path: str | Path,
        password: Optional[str] = None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> PDFDocumentAnalysis:
        path = Path(file_path)
        detection = self.pdf_detector.inspect_pdf(path, password=password)

        if not detection.is_valid:
            return PDFDocumentAnalysis(
                file_path=str(path),
                file_name=detection.file_name,
                file_size_bytes=detection.file_size_bytes,
                page_count=detection.page_count,
                pdf_type=detection.pdf_type,
                is_encrypted=detection.is_encrypted,
                error_message=detection.error_message,
            )

        pages_out: List[PageContent] = []
        fitz_doc: Optional[fitz.Document] = None
        plumber_doc: Optional[pdfplumber.PDF] = None

        try:
            fitz_doc = fitz.open(str(path))
            if fitz_doc.is_encrypted:
                ok = bool(fitz_doc.authenticate(password if password is not None else ""))
                if not ok:
                    return PDFDocumentAnalysis(
                        file_path=str(path),
                        file_name=detection.file_name,
                        file_size_bytes=detection.file_size_bytes,
                        page_count=detection.page_count,
                        pdf_type=detection.pdf_type,
                        is_encrypted=True,
                        error_message="PDF authentication failed.",
                    )

            # Open pdfplumber for table structure extraction on digital pages
            try:
                plumber_doc = pdfplumber.open(str(path), password=password or "")
            except Exception:
                plumber_doc = None

            total_pages = len(fitz_doc)
            ocr_confidences: List[float] = []

            for idx in range(total_pages):
                page_num = idx + 1
                page_info = detection.pages[idx]
                fitz_page = fitz_doc[idx]

                if progress_callback:
                    mode_label = "OCR" if page_info.needs_ocr else "Digital"
                    progress_callback(page_num, total_pages, f"Reading page {page_num}/{total_pages} ({mode_label})")

                if page_info.page_type == "empty":
                    pages_out.append(
                        PageContent(
                            page_num=page_num,
                            page_type="empty",
                            width=page_info.width,
                            height=page_info.height,
                            raw_text="",
                        )
                    )
                    continue

                if page_info.needs_ocr:
                    raw_text, words, lines, avg_conf = self.ocr_engine.ocr_pdf_page(fitz_page, page_num)
                    ocr_confidences.append(avg_conf)
                    pages_out.append(
                        PageContent(
                            page_num=page_num,
                            page_type="scanned",
                            width=page_info.width,
                            height=page_info.height,
                            raw_text=raw_text,
                            words=words,
                            lines=lines,
                            tables=[],
                            ocr_confidence=avg_conf,
                            text_quality_score=page_info.text_quality_score,
                            used_ocr=True,
                        )
                    )
                else:
                    words = self._extract_digital_words(fitz_page, page_num)
                    lines = cluster_words_into_lines(words, y_tolerance=2.2)
                    raw_text = "\n".join(line.text for line in lines) if lines else (fitz_page.get_text("text") or "")
                    tables, table_strategy = self._extract_plumber_tables(plumber_doc, idx)
                    pages_out.append(
                        PageContent(
                            page_num=page_num,
                            page_type=page_info.page_type,
                            width=page_info.width,
                            height=page_info.height,
                            raw_text=raw_text,
                            words=words,
                            lines=lines,
                            tables=tables,
                            table_strategy=table_strategy,
                            ocr_confidence=100.0,
                            text_quality_score=page_info.text_quality_score,
                            used_ocr=False,
                        )
                    )

            avg_doc_ocr_conf = (
                round(sum(ocr_confidences) / len(ocr_confidences), 2) if ocr_confidences else 100.0
            )

            return PDFDocumentAnalysis(
                file_path=str(path),
                file_name=detection.file_name,
                file_size_bytes=detection.file_size_bytes,
                page_count=total_pages,
                pdf_type=detection.pdf_type,
                is_encrypted=False,
                error_message=None,
                pages=pages_out,
                average_ocr_confidence=avg_doc_ocr_conf,
            )

        except Exception as exc:
            return PDFDocumentAnalysis(
                file_path=str(path),
                file_name=detection.file_name,
                file_size_bytes=detection.file_size_bytes,
                page_count=detection.page_count,
                pdf_type=detection.pdf_type,
                is_encrypted=False,
                error_message=f"Error during PDF processing: {exc}",
            )
        finally:
            if plumber_doc is not None:
                try:
                    plumber_doc.close()
                except Exception:
                    pass
            if fitz_doc is not None:
                try:
                    fitz_doc.close()
                except Exception:
                    pass

    @staticmethod
    def _extract_digital_words(page: fitz.Page, page_num: int) -> List[TextWord]:
        raw_words = page.get_text("words") or []
        words: List[TextWord] = []
        for item in raw_words:
            # PyMuPDF word tuple: (x0, y0, x1, y1, "word", block_no, line_no, word_no)
            if len(item) < 5:
                continue
            txt = (
                str(item[4])
                .replace("\u00a0", " ")
                .replace("\u2010", "-")
                .replace("\u2011", "-")
                .replace("\u2012", "-")
                .replace("\u2212", "-")
                .strip()
            )
            if not txt:
                continue
            words.append(
                TextWord(
                    text=txt,
                    x0=round(float(item[0]), 2),
                    y0=round(float(item[1]), 2),
                    x1=round(float(item[2]), 2),
                    y1=round(float(item[3]), 2),
                    page_num=page_num,
                    confidence=100.0,
                    source="digital",
                )
            )
        return words

    @staticmethod
    def _extract_plumber_tables(
        plumber_doc: Optional[pdfplumber.PDF], page_idx: int
    ) -> tuple[List[List[List[str]]], str]:
        if plumber_doc is None or page_idx >= len(plumber_doc.pages):
            return [], "none"
        try:
            page = plumber_doc.pages[page_idx]
            extracted: List[List[List[str]]] = []
            # First try default line-based table extraction (true bordered cells)
            strategy = "lines"
            tables = page.extract_tables() or []
            if not tables:
                # Fallback to text-alignment strategy for borderless bank statements
                strategy = "text"
                tables = page.extract_tables(
                    table_settings={
                        "vertical_strategy": "text",
                        "horizontal_strategy": "text",
                        "snap_tolerance": 4,
                        "join_tolerance": 4,
                    }
                ) or []
            for table in tables:
                cleaned_rows: List[List[str]] = []
                for row in table:
                    if row is None:
                        continue
                    cleaned_cells = [(cell or "").strip() for cell in row]
                    if any(cleaned_cells):
                        cleaned_rows.append(cleaned_cells)
                if len(cleaned_rows) >= 2:
                    extracted.append(cleaned_rows)
            return extracted, (strategy if extracted else "none")
        except Exception:
            return [], "none"
