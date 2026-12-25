"""End-to-end integration tests from PDF ingestion through SQLite history and Excel export."""

from pathlib import Path

from openpyxl import load_workbook

from backend.pipeline import ConversionPipeline
from database.database import AppDatabase
from tests.synthetic_pdf_builder import build_hdfc_digital_pdf


def test_full_pipeline_hdfc_to_excel(tmp_path: Path) -> None:
    db = AppDatabase(db_path=tmp_path / "test.db")
    pipeline = ConversionPipeline(db=db)
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    pdf_path = build_hdfc_digital_pdf(upload_dir / "hdfc_e2e.pdf", multipage=True)

    res = pipeline.process_single_sync(pdf_path)
    assert res.status == "success"
    assert res.bank_code == "HDFC"
    assert len(res.transactions) == 5

    # Export without specifying output_dir -> must write Excel into the PDF's upload folder
    export_res = pipeline.export_job_to_excel(
        job_id=res.job_id,
        template_mode="bank_specific",
    )
    assert export_res["ok"] is True
    xlsx_path = Path(export_res["output_path"])
    assert xlsx_path.exists()
    assert xlsx_path.parent.resolve() == upload_dir.resolve()
    assert xlsx_path.name == "hdfc_e2e.xlsx"

    wb = load_workbook(xlsx_path)
    ws = wb["Transactions"]
    # Headers at row 1, 5 transaction rows at rows 2..6 -> row 7 is TOTAL
    assert ws.cell(row=7, column=1).value == "TOTAL"

    stats = db.get_dashboard_stats()
    assert stats["total_pdfs"] == 1
    assert stats["total_transactions"] == 5
    assert stats["successful_conversions"] == 1


def test_history_delete_individual_and_clear_all(tmp_path: Path) -> None:
    db = AppDatabase(db_path=tmp_path / "history_test.db")
    id1 = db.record_conversion("j1", "a.pdf", "HDFC", "HDFC Bank", "digital", 10, 10, 0, 0, "success")
    id2 = db.record_conversion("j2", "b.pdf", "SBI", "State Bank of India (SBI)", "digital", 20, 20, 0, 0, "success")
    assert len(db.get_recent_history()) == 2
    assert db.get_dashboard_stats()["total_pdfs"] == 2

    deleted = db.delete_conversion(id1)
    assert deleted == 1
    remaining = db.get_recent_history()
    assert len(remaining) == 1
    assert remaining[0]["id"] == id2
    assert db.get_dashboard_stats()["total_pdfs"] == 1
    assert db.get_dashboard_stats()["total_transactions"] == 20

    cleared = db.clear_history()
    assert cleared == 1
    assert db.get_recent_history() == []
    assert db.get_dashboard_stats()["total_pdfs"] == 0
