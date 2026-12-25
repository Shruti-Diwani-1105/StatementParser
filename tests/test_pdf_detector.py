"""Tests for PDF type detection (Digital, Scanned, Hybrid, Encrypted, Corrupted)."""

from pathlib import Path

from backend.pdf_detector import PDFDetector
from tests.synthetic_pdf_builder import (
    build_hdfc_digital_pdf,
    build_hybrid_pdf,
    build_scanned_hdfc_pdf,
)


def test_detect_digital_pdf(tmp_path: Path) -> None:
    pdf_path = build_hdfc_digital_pdf(tmp_path / "hdfc_digital.pdf")
    summary = PDFDetector().inspect_pdf(pdf_path)
    assert summary.is_valid is True
    assert summary.is_encrypted is False
    assert summary.pdf_type == "digital"
    assert summary.page_count == 1
    assert summary.pages[0].needs_ocr is False


def test_detect_scanned_pdf(tmp_path: Path) -> None:
    pdf_path = build_scanned_hdfc_pdf(tmp_path / "hdfc_scanned.pdf", tmp_path)
    summary = PDFDetector().inspect_pdf(pdf_path)
    assert summary.is_valid is True
    assert summary.pdf_type == "scanned"
    assert summary.pages[0].needs_ocr is True


def test_detect_hybrid_pdf(tmp_path: Path) -> None:
    pdf_path = build_hybrid_pdf(tmp_path / "hdfc_hybrid.pdf", tmp_path)
    summary = PDFDetector().inspect_pdf(pdf_path)
    assert summary.is_valid is True
    assert summary.pdf_type == "hybrid"
    assert summary.page_count == 2
    assert summary.pages[0].needs_ocr is False
    assert summary.pages[1].needs_ocr is True


def test_password_protected_pdf_handled_safely(tmp_path: Path) -> None:
    pdf_path = build_hdfc_digital_pdf(tmp_path / "locked.pdf", password="secret123")
    detector = PDFDetector()

    locked_res = detector.inspect_pdf(pdf_path)
    assert locked_res.is_valid is False
    assert locked_res.is_encrypted is True
    assert "password" in (locked_res.error_message or "").lower()

    unlocked_res = detector.inspect_pdf(pdf_path, password="secret123")
    assert unlocked_res.is_valid is True
    assert unlocked_res.is_encrypted is False


def test_corrupted_pdf_handled_safely(tmp_path: Path) -> None:
    bad_pdf = tmp_path / "corrupted.pdf"
    bad_pdf.write_bytes(b"%PDF-1.4\n%%corrupted garbage bytes without xref")
    res = PDFDetector().inspect_pdf(bad_pdf)
    assert res.is_valid is False
    assert res.error_message
