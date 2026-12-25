"""PDF type detection engine (Digital / Scanned / Hybrid) with safe corruption and encryption handling."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import fitz  # PyMuPDF


@dataclass
class PageDetectionInfo:
    """Per-page classification metadata."""

    page_num: int
    page_type: str  # 'digital' | 'scanned' | 'hybrid' | 'empty'
    char_count: int
    word_count: int
    image_count: int
    image_coverage_ratio: float
    text_quality_score: float
    needs_ocr: bool
    width: float
    height: float


@dataclass
class DocumentDetectionSummary:
    """Document-level classification metadata."""

    file_path: str
    file_name: str
    file_size_bytes: int
    is_valid: bool
    is_encrypted: bool
    error_message: Optional[str]
    pdf_type: str  # 'digital' | 'scanned' | 'hybrid' | 'unknown'
    page_count: int
    pages: List[PageDetectionInfo] = field(default_factory=list)


CID_PATTERN = re.compile(r"\(cid:\d+\)")


def compute_text_quality_score(text: str) -> float:
    """
    Evaluate whether extracted PDF text is clean, human-readable text
    versus corrupted font-encoding / gibberish / replacement characters.
    Returns a score in [0.0, 1.0].
    """
    if not text or not text.strip():
        return 0.0

    stripped = text.strip()
    total_chars = len(stripped)
    if total_chars < 10:
        return 0.2

    # Detect (cid:123) missing-ToUnicode artifacts
    cid_matches = len(CID_PATTERN.findall(stripped))
    if cid_matches > 3:
        return max(0.0, 0.3 - (cid_matches / max(1, total_chars)) * 5.0)

    # Replacement chars or control chars
    bad_chars = sum(1 for ch in stripped if ch == "\ufffd" or (ord(ch) < 32 and ch not in "\n\r\t"))
    bad_ratio = bad_chars / total_chars
    if bad_ratio > 0.05:
        return max(0.0, 0.4 - bad_ratio)

    # Readable ASCII/Unicode printable ratio
    alnum_space_punct = sum(
        1 for ch in stripped if ch.isalnum() or ch.isspace() or ch in ".,/-:()[]&*+₹$%"
    )
    readable_ratio = alnum_space_punct / total_chars

    # Check word-like tokens (to catch weird symbol-only font encodings)
    tokens = stripped.split()
    alpha_or_digit_tokens = sum(1 for t in tokens if any(c.isalnum() for c in t))
    token_ratio = alpha_or_digit_tokens / max(1, len(tokens))

    score = 0.6 * readable_ratio + 0.4 * token_ratio
    return round(min(1.0, max(0.0, score)), 3)


def _calculate_image_coverage(page: fitz.Page) -> Tuple[int, float]:
    """Compute number of images and fraction of page area covered by images."""
    page_rect = page.rect
    page_area = max(1.0, float(page_rect.width * page_rect.height))
    covered_area = 0.0
    image_infos = page.get_image_info(xrefs=False)

    for info in image_infos:
        bbox = info.get("bbox")
        if bbox and len(bbox) == 4:
            x0, y0, x1, y1 = bbox
            w = max(0.0, min(page_rect.x1, x1) - max(page_rect.x0, x0))
            h = max(0.0, min(page_rect.y1, y1) - max(page_rect.y0, y0))
            covered_area += w * h

    coverage_ratio = min(1.0, covered_area / page_area)
    return len(image_infos), round(coverage_ratio, 3)


class PDFDetector:
    """Analyzes a PDF file and classifies each page as digital, scanned, or hybrid."""

    MIN_DIGITAL_CHARS = 40
    MIN_DIGITAL_WORDS = 8
    MIN_QUALITY_THRESHOLD = 0.65
    HIGH_IMAGE_COVERAGE = 0.55

    def inspect_pdf(self, file_path: str | Path, password: Optional[str] = None) -> DocumentDetectionSummary:
        path = Path(file_path)
        file_name = path.name

        if not path.exists() or not path.is_file():
            return DocumentDetectionSummary(
                file_path=str(path),
                file_name=file_name,
                file_size_bytes=0,
                is_valid=False,
                is_encrypted=False,
                error_message="File does not exist.",
                pdf_type="unknown",
                page_count=0,
            )

        file_size = path.stat().st_size
        if file_size < 16:
            return DocumentDetectionSummary(
                file_path=str(path),
                file_name=file_name,
                file_size_bytes=file_size,
                is_valid=False,
                is_encrypted=False,
                error_message="File is empty or too small to be a valid PDF.",
                pdf_type="unknown",
                page_count=0,
            )

        # Quick magic-byte check
        try:
            with path.open("rb") as fh:
                header = fh.read(1024)
            if b"%PDF-" not in header:
                return DocumentDetectionSummary(
                    file_path=str(path),
                    file_name=file_name,
                    file_size_bytes=file_size,
                    is_valid=False,
                    is_encrypted=False,
                    error_message="Invalid file format: missing PDF signature.",
                    pdf_type="unknown",
                    page_count=0,
                )
        except OSError as exc:
            return DocumentDetectionSummary(
                file_path=str(path),
                file_name=file_name,
                file_size_bytes=file_size,
                is_valid=False,
                is_encrypted=False,
                error_message=f"Unable to read file: {exc}",
                pdf_type="unknown",
                page_count=0,
            )

        doc: Optional[fitz.Document] = None
        try:
            doc = fitz.open(str(path))
            if doc.is_encrypted:
                if password is not None:
                    auth_ok = bool(doc.authenticate(password))
                    if not auth_ok:
                        return DocumentDetectionSummary(
                            file_path=str(path),
                            file_name=file_name,
                            file_size_bytes=file_size,
                            is_valid=False,
                            is_encrypted=True,
                            error_message="Invalid password for password-protected PDF.",
                            pdf_type="unknown",
                            page_count=len(doc),
                        )
                else:
                    # Try empty password (some PDFs have owner permissions only)
                    auth_ok = bool(doc.authenticate(""))
                    if not auth_ok or doc.needs_pass:
                        return DocumentDetectionSummary(
                            file_path=str(path),
                            file_name=file_name,
                            file_size_bytes=file_size,
                            is_valid=False,
                            is_encrypted=True,
                            error_message="PDF is password-protected. Please provide the password or unlock it first.",
                            pdf_type="unknown",
                            page_count=len(doc),
                        )

            page_count = len(doc)
            if page_count == 0:
                return DocumentDetectionSummary(
                    file_path=str(path),
                    file_name=file_name,
                    file_size_bytes=file_size,
                    is_valid=False,
                    is_encrypted=False,
                    error_message="PDF contains zero pages.",
                    pdf_type="unknown",
                    page_count=0,
                )

            pages: List[PageDetectionInfo] = []
            for idx in range(page_count):
                page = doc[idx]
                info = self._classify_page(page, idx + 1)
                pages.append(info)

            doc_type = self._summarize_document_type(pages)
            return DocumentDetectionSummary(
                file_path=str(path),
                file_name=file_name,
                file_size_bytes=file_size,
                is_valid=True,
                is_encrypted=False,
                error_message=None,
                pdf_type=doc_type,
                page_count=page_count,
                pages=pages,
            )

        except Exception as exc:
            return DocumentDetectionSummary(
                file_path=str(path),
                file_name=file_name,
                file_size_bytes=file_size,
                is_valid=False,
                is_encrypted=False,
                error_message=f"Corrupted or unreadable PDF: {exc}",
                pdf_type="unknown",
                page_count=0,
            )
        finally:
            if doc is not None:
                try:
                    doc.close()
                except Exception:
                    pass

    def _classify_page(self, page: fitz.Page, page_num: int) -> PageDetectionInfo:
        rect = page.rect
        text = page.get_text("text") or ""
        words = page.get_text("words") or []
        char_count = len(text.strip())
        word_count = len(words)
        quality = compute_text_quality_score(text)
        image_count, image_coverage = _calculate_image_coverage(page)

        has_reliable_text = (
            char_count >= self.MIN_DIGITAL_CHARS
            and word_count >= self.MIN_DIGITAL_WORDS
            and quality >= self.MIN_QUALITY_THRESHOLD
        )

        if char_count == 0 and image_count == 0:
            page_type = "empty"
            needs_ocr = False
        elif has_reliable_text and image_coverage < self.HIGH_IMAGE_COVERAGE:
            page_type = "digital"
            needs_ocr = False
        elif has_reliable_text and image_coverage >= self.HIGH_IMAGE_COVERAGE:
            # Verify embedded text actually contains date-like tokens rather than just scanner watermark text
            date_hits = len(re.findall(r"\b\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b", text))
            if date_hits >= 1 or char_count >= 180:
                page_type = "hybrid"
                needs_ocr = False
            else:
                page_type = "scanned"
                needs_ocr = True
        elif not has_reliable_text and (image_count > 0 or char_count > 0):
            # Scanned image page or broken-font text layer that requires OCR
            page_type = "scanned"
            needs_ocr = True
        else:
            page_type = "scanned"
            needs_ocr = True

        return PageDetectionInfo(
            page_num=page_num,
            page_type=page_type,
            char_count=char_count,
            word_count=word_count,
            image_count=image_count,
            image_coverage_ratio=image_coverage,
            text_quality_score=quality,
            needs_ocr=needs_ocr,
            width=float(rect.width),
            height=float(rect.height),
        )

    @staticmethod
    def _summarize_document_type(pages: List[PageDetectionInfo]) -> str:
        non_empty = [p for p in pages if p.page_type != "empty"]
        if not non_empty:
            return "digital"

        types = {p.page_type for p in non_empty}
        if types == {"digital"}:
            return "digital"
        if types == {"scanned"}:
            return "scanned"
        return "hybrid"
