"""Parser tests for HDFC, SBI, PNB, AU, ICICI, multi-page, scanned OCR, and hybrid PDFs."""

from pathlib import Path

from backend.bank_detector import BankDetector
from backend.pdf_processor import PDFProcessor
from backend.transaction_extractor import TransactionExtractor
from tests.synthetic_pdf_builder import (
    build_au_digital_pdf,
    build_hdfc_digital_pdf,
    build_hybrid_pdf,
    build_icici_digital_pdf,
    build_pnb_digital_pdf,
    build_sbi_digital_pdf,
    build_scanned_hdfc_pdf,
)


def _run_extract(pdf_path: Path):
    analysis = PDFProcessor().process_pdf(pdf_path)
    assert analysis.error_message is None
    bank = BankDetector().detect_from_analysis(analysis)
    txns, struct, conf = TransactionExtractor().extract(analysis, bank.bank_code)
    return analysis, bank, txns, struct, conf


def test_hdfc_digital_multipage_multiline(tmp_path: Path) -> None:
    pdf = build_hdfc_digital_pdf(tmp_path / "hdfc_multi.pdf", multipage=True)
    analysis, bank, txns, _, conf = _run_extract(pdf)
    assert bank.bank_code == "HDFC"
    assert analysis.page_count == 2
    assert len(txns) == 5
    assert conf > 0.7

    t0 = txns[0]
    assert t0.transaction_date == "01-12-2026"
    assert "UPI/PAYMENT/123456789" in t0.narration
    assert "JOHN DOE/ICICI BANK" in t0.narration
    assert "REF NO 987654321" in t0.narration
    assert t0.reference_number == "987654321"
    assert t0.debit == 500.0
    assert t0.credit is None
    assert t0.balance == 4500.0

    # Reference number leading zeros preserved on NEFT salary row
    t1 = txns[1]
    assert t1.reference_number == "0000445566778899"
    assert t1.credit == 50000.0
    assert t1.balance == 54500.0

    # Last transaction from page 2
    assert txns[-1].balance == 38569.75


def test_sbi_statement_extraction(tmp_path: Path) -> None:
    pdf = build_sbi_digital_pdf(tmp_path / "sbi.pdf")
    _, bank, txns, _, _ = _run_extract(pdf)
    assert bank.bank_code == "SBI"
    assert len(txns) == 2
    assert txns[0].branch_code == "00691"
    assert txns[0].debit == 1200.0
    assert "GROCERY MART" in txns[0].narration
    assert txns[1].credit == 10000.0
    assert txns[1].balance == 28800.0


def test_pnb_statement_extraction(tmp_path: Path) -> None:
    pdf = build_pnb_digital_pdf(tmp_path / "pnb.pdf")
    _, bank, txns, _, _ = _run_extract(pdf)
    assert bank.bank_code == "PNB"
    assert len(txns) == 2
    assert txns[0].debit == 2400.0
    assert txns[0].balance == 17600.0
    assert txns[1].credit == 5000.0
    assert txns[1].balance == 22600.0


def test_au_statement_extraction(tmp_path: Path) -> None:
    pdf = build_au_digital_pdf(tmp_path / "au.pdf")
    _, bank, txns, _, _ = _run_extract(pdf)
    assert bank.bank_code == "AU"
    assert len(txns) == 1
    assert txns[0].debit == 350.0
    assert txns[0].reference_number == "554433221100"
    assert txns[0].balance == 9650.0


def test_icici_different_column_order(tmp_path: Path) -> None:
    pdf = build_icici_digital_pdf(tmp_path / "icici.pdf")
    _, bank, txns, _, _ = _run_extract(pdf)
    assert bank.bank_code == "ICICI"
    assert len(txns) == 1
    assert txns[0].transaction_date == "04-12-2026"
    assert txns[0].value_date == "04-12-2026"
    assert txns[0].reference_number == "445566"
    assert txns[0].debit == 999.0
    assert txns[0].balance == 24001.0


def test_scanned_hdfc_ocr_extraction(tmp_path: Path) -> None:
    pdf = build_scanned_hdfc_pdf(tmp_path / "hdfc_scanned.pdf", tmp_path)
    analysis, bank, txns, _, _ = _run_extract(pdf)
    assert analysis.pdf_type == "scanned"
    assert bank.bank_code == "HDFC"
    assert len(txns) >= 2
    assert any(t.debit == 500.0 for t in txns)
    assert any(t.credit == 2500.0 for t in txns)


def test_hybrid_pdf_digital_and_scanned(tmp_path: Path) -> None:
    pdf = build_hybrid_pdf(tmp_path / "hybrid.pdf", tmp_path)
    analysis, bank, txns, _, _ = _run_extract(pdf)
    assert analysis.pdf_type == "hybrid"
    assert analysis.pages[0].used_ocr is False
    assert analysis.pages[1].used_ocr is True
    assert bank.bank_code == "HDFC"
    assert len(txns) >= 2


def test_hsbc_paid_out_in_and_single_amount_drcr_formats(tmp_path: Path) -> None:
    """Verify multi-format header support (HSBC Paid Out/Paid In + single Amount/Dr-Cr format)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    # 1. HSBC format: Date | Narrative | Reference | Paid Out | Paid In | Balance
    hsbc_pdf = tmp_path / "hsbc.pdf"
    c = canvas.Canvas(str(hsbc_pdf), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 13)
    c.drawString(36, h - 42, "HSBC BANK")
    c.setFont("Helvetica", 9)
    c.drawString(36, h - 58, "IFSC: HSBC0400002")
    y = h - 90
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(36, y, "Date")
    c.drawString(110, y, "Narrative")
    c.drawString(290, y, "Reference")
    c.drawRightString(440, y, "Paid Out")
    c.drawRightString(505, y, "Paid In")
    c.drawRightString(574, y, "Balance")
    y -= 20
    c.setFont("Helvetica", 8.2)
    c.drawString(36, y, "02-12-2026")
    c.drawString(110, y, "CLOUD HOSTING INVOICE")
    c.drawString(290, y, "HSBC998877")
    c.drawRightString(440, y, "1,250.00")
    c.drawRightString(574, y, "8,750.00")
    c.save()

    _, bank, txns, _, _ = _run_extract(hsbc_pdf)
    assert bank.bank_code == "GENERIC"
    assert len(txns) == 1
    assert txns[0].debit == 1250.0
    assert txns[0].credit is None
    assert txns[0].balance == 8750.0
    assert txns[0].reference_number == "HSBC998877"

    # 2. Single Amount + Dr/Cr Type column format (e.g. Generic / Federal style)
    drcr_pdf = tmp_path / "single_amount_drcr.pdf"
    c2 = canvas.Canvas(str(drcr_pdf), pagesize=A4)
    c2.setFont("Helvetica-Bold", 13)
    c2.drawString(36, h - 42, "FEDERAL BANK")
    c2.setFont("Helvetica", 9)
    c2.drawString(36, h - 58, "IFSC: FDRL0001234")
    y = h - 90
    c2.setFont("Helvetica-Bold", 8.5)
    c2.drawString(36, y, "Date")
    c2.drawString(105, y, "Particulars")
    c2.drawString(295, y, "Chq No")
    c2.drawString(375, y, "Tran Type")
    c2.drawRightString(480, y, "Amount")
    c2.drawRightString(574, y, "Balance")
    y -= 20
    c2.setFont("Helvetica", 8.2)
    c2.drawString(36, y, "05-12-2026")
    c2.drawString(105, y, "NEFT RECEIPT CLIENT")
    c2.drawString(295, y, "445511")
    c2.drawString(375, y, "CR")
    c2.drawRightString(480, y, "12,000.00")
    c2.drawRightString(574, y, "22,000.00")
    c2.save()

    _, f_bank, f_txns, _, _ = _run_extract(drcr_pdf)
    assert f_bank.bank_code == "GENERIC"
    assert len(f_txns) == 1
    assert f_txns[0].credit == 12000.0
    assert f_txns[0].debit is None
    assert f_txns[0].balance == 22000.0


def test_unstructured_key_value_and_pipe_pdfs_to_excel(tmp_path: Path) -> None:
    """Verify unstructured vertical key-value PDFs and headerless pipe/prose PDFs convert to Excel."""
    from openpyxl import load_workbook
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    # 1. Unstructured vertical key-value block PDF (no table headers at all)
    kv_pdf = tmp_path / "unstructured_kv.pdf"
    c = canvas.Canvas(str(kv_pdf), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica", 10)
    lines = [
        "Account Activity Export",
        "Date: 01-12-2026",
        "Narration: UPI/PAYMENT/123456789",
        "JOHN DOE/ICICI BANK",
        "REF NO 987654321",
        "Debit: 500.00",
        "Credit: -",
        "Balance: 4500.00",
        "",
        "Date: 03-12-2026",
        "Narration: NEFT SALARY ACME CORP",
        "Debit: -",
        "Credit: 25,000.00",
        "Balance: 29,500.00",
    ]
    y = h - 60
    for ln in lines:
        c.drawString(40, y, ln)
        y -= 18
    c.save()

    db = AppDatabase(db_path=tmp_path / "unstruct.db")
    pipeline = ConversionPipeline(db=db)
    res1 = pipeline.process_single_sync(kv_pdf)
    assert res1.status == "success"
    assert len(res1.transactions) == 2
    assert res1.transactions[0]["transaction_date"] == "01-12-2026"
    assert "JOHN DOE/ICICI BANK" in res1.transactions[0]["narration"]
    assert res1.transactions[0]["reference_number"] == "987654321"
    assert res1.transactions[0]["debit"] == 500.0
    assert res1.transactions[0]["balance"] == 4500.0
    assert res1.transactions[1]["credit"] == 25000.0
    assert res1.transactions[1]["balance"] == 29500.0

    exp1 = pipeline.export_job_to_excel(res1.job_id)
    assert exp1["ok"] is True
    wb = load_workbook(exp1["output_path"])
    assert wb["Transactions"].cell(2, 1).value == "01-12-2026"

    # 2. Unstructured pipe-delimited + serial-prefixed PDF
    pipe_pdf = tmp_path / "unstructured_pipe.pdf"
    c2 = canvas.Canvas(str(pipe_pdf), pagesize=A4)
    c2.setFont("Helvetica", 10)
    y = h - 60
    for ln in [
        "1 | 05-12-2026 | Paid to Swiggy | Debit: 450.00 | Balance: 9,550.00",
        "2 | 06-12-2026 | Client Invoice NEFT | Credit: 12,000.00 | Balance: 21,550.00",
    ]:
        c2.drawString(40, y, ln)
        y -= 20
    c2.save()

    res2 = pipeline.process_single_sync(pipe_pdf)
    assert res2.status == "success"
    assert len(res2.transactions) == 2
    assert res2.transactions[0]["debit"] == 450.0
    assert res2.transactions[0]["balance"] == 9550.0
    assert res2.transactions[1]["credit"] == 12000.0
    assert res2.transactions[1]["balance"] == 21550.0


def test_skewed_noisy_scanned_pdf_to_excel(tmp_path: Path) -> None:
    """Verify a rotated + slightly noisy scanned PDF is deskewed, OCR'd, and exported to Excel."""
    from PIL import Image
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase
    from tests.synthetic_pdf_builder import _render_scanned_statement_image

    base_img_path = _render_scanned_statement_image(tmp_path / "base_scan.png")
    img = Image.open(base_img_path)
    # Rotate slightly (2.2 deg) to simulate crooked scanner feed
    rotated = img.rotate(2.2, fillcolor="white", expand=False)
    skewed_path = tmp_path / "skewed_scan.png"
    rotated.save(skewed_path)

    scanned_pdf = tmp_path / "skewed_scanned.pdf"
    c = canvas.Canvas(str(scanned_pdf), pagesize=A4)
    w, h = A4
    c.drawImage(ImageReader(str(skewed_path)), 0, 0, width=w, height=h)
    c.save()

    db = AppDatabase(db_path=tmp_path / "scan.db")
    pipeline = ConversionPipeline(db=db)
    res = pipeline.process_single_sync(scanned_pdf)
    assert res.pdf_type == "scanned"
    assert res.status == "success"
    assert len(res.transactions) >= 2
    exp = pipeline.export_job_to_excel(res.job_id)
    assert exp["ok"] is True
    assert Path(exp["output_path"]).exists()


def test_photographed_finacle_ledger_inquiry_pdf_to_excel(tmp_path: Path) -> None:
    """
    Simulate a photographed Finacle 'Account Ledger Inquiry' printout (like Panjab -426.pdf):
    - Uneven paper shadow gradient
    - Checkbox squares before each row's date
    - Two-line headers: Transaction Date | Value Date | Instrument No | Particulars | CCY | Debit Amt | Credit Amt | Bal.
    - 'CR.' suffix with no space (e.g. '3,99,289.98CR.')
    - Wrapped multiline Particulars ('NEFT/SCBLH07700698540/BAJAJ GENERAL INSURANCE' + 'LIMI')
    """
    import numpy as np
    from PIL import Image, ImageDraw
    from openpyxl import load_workbook
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase
    from tests.synthetic_pdf_builder import _load_pil_font

    w_px, h_px = 1800, 1300
    # Create uneven shadow paper gradient (darker at top-left, brighter at bottom-right)
    y_grad = np.linspace(195, 245, h_px, dtype=np.float32)[:, None]
    x_grad = np.linspace(0.92, 1.0, w_px, dtype=np.float32)[None, :]
    bg = np.clip(y_grad * x_grad, 165, 250).astype(np.uint8)
    rgb = np.stack([bg, bg, bg], axis=-1)
    img = Image.fromarray(rgb, mode="RGB")
    draw = ImageDraw.Draw(img)

    font_title = _load_pil_font(26)
    font_hdr = _load_pil_font(20)
    font_body = _load_pil_font(19)

    draw.text((80, 60), "Account Ledger Inquiry", fill=(20, 20, 20), font=font_title)
    draw.text((80, 105), "A/c. ID: 15611000003426 INR 1561 CUSTOMER", fill=(25, 25, 25), font=font_body)
    draw.line((70, 155, 1730, 155), fill=(40, 40, 40), width=2)

    # Two-line headers
    draw.text((120, 170), "Transaction", fill=(20, 20, 20), font=font_hdr)
    draw.text((120, 194), "Date", fill=(20, 20, 20), font=font_hdr)
    draw.text((290, 170), "Value", fill=(20, 20, 20), font=font_hdr)
    draw.text((290, 194), "Date", fill=(20, 20, 20), font=font_hdr)
    draw.text((430, 170), "Instrument", fill=(20, 20, 20), font=font_hdr)
    draw.text((430, 194), "No", fill=(20, 20, 20), font=font_hdr)
    draw.text((575, 182), "Particulars", fill=(20, 20, 20), font=font_hdr)
    draw.text((1120, 182), "CCY", fill=(20, 20, 20), font=font_hdr)
    draw.text((1220, 182), "Debit Amt", fill=(20, 20, 20), font=font_hdr)
    draw.text((1390, 170), "Credit", fill=(20, 20, 20), font=font_hdr)
    draw.text((1390, 194), "Amt", fill=(20, 20, 20), font=font_hdr)
    draw.text((1550, 182), "Bal.", fill=(20, 20, 20), font=font_hdr)
    draw.line((70, 225, 1730, 225), fill=(40, 40, 40), width=2)

    def draw_row(y_pos: int, tdate: str, vdate: str, narr1: str, narr2: str, dr: str, cr: str, bal: str) -> int:
        # Checkbox icon on left
        draw.rectangle((82, y_pos + 3, 102, y_pos + 21), outline=(40, 40, 40), width=2)
        draw.text((120, y_pos), tdate, fill=(15, 15, 15), font=font_body)
        draw.text((290, y_pos), vdate, fill=(15, 15, 15), font=font_body)
        draw.text((575, y_pos), narr1, fill=(15, 15, 15), font=font_body)
        draw.text((1120, y_pos), "INR", fill=(15, 15, 15), font=font_body)
        if dr:
            draw.text((1220, y_pos), dr, fill=(15, 15, 15), font=font_body)
        if cr:
            draw.text((1390, y_pos), cr, fill=(15, 15, 15), font=font_body)
        draw.text((1535, y_pos), bal, fill=(15, 15, 15), font=font_body)
        if narr2:
            y_pos += 28
            draw.text((575, y_pos), narr2, fill=(15, 15, 15), font=font_body)
        return y_pos + 38

    y = 245
    y = draw_row(y, "26-03-2026", "26-03-2026", "SMS Alerts Charges 15611000003426", "", "3.54", "", "3,99,289.98CR.")
    y = draw_row(
        y,
        "18-03-2026",
        "18-03-2026",
        "NEFT/SCBLH07700698540/BAJAJ GENERAL",
        "INSURANCE LIMI",
        "",
        "1,20,351.00",
        "3,99,293.52CR.",
    )
    y = draw_row(
        y,
        "17-02-2026",
        "17-02-2026",
        "RTGS/PSIBR26048228402",
        "",
        "10,00,000.00",
        "",
        "6,230.52CR.",
    )

    photo_path = tmp_path / "finacle_photo.png"
    img.save(photo_path)

    pdf_path = tmp_path / "Panjab_426.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=(A4[1], A4[0]))
    c.drawImage(ImageReader(str(photo_path)), 0, 0, width=A4[1], height=A4[0])
    c.save()

    db = AppDatabase(db_path=tmp_path / "finacle.db")
    pipeline = ConversionPipeline(db=db)
    res = pipeline.process_single_sync(pdf_path)
    assert res.pdf_type == "scanned"
    assert res.bank_code == "GENERIC"
    assert len(res.transactions) == 3

    t0, t1, t2 = res.transactions
    assert t0["transaction_date"] == "26-03-2026"
    assert t0["debit"] == 3.54
    assert t0["balance"] == 399289.98
    assert t1["credit"] == 120351.0
    assert "INSURANCE LIMI" in t1["narration"]
    assert t2["debit"] == 1000000.0
    assert t2["balance"] == 6230.52

    exp = pipeline.export_job_to_excel(res.job_id)
    assert exp["ok"] is True
    out_xlsx = Path(exp["output_path"])
    assert out_xlsx.name == "Panjab_426.xlsx"
    wb = load_workbook(out_xlsx)
    assert wb["Transactions"].max_row >= 4


def test_multipage_shifted_columns_and_exact_pdf_fidelity(tmp_path: Path) -> None:
    """
    Verify multi-page PDFs with shifted column positions across pages extract 100% of rows
    and preserve exact PDF values (including narrations starting with 'TOTAL' and blank Value Date).
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    pdf_path = tmp_path / "multipage_shifted.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    w, h = A4

    # Page 1: columns starting at x=36, includes narration line starting with 'TOTAL'
    c.setFont("Helvetica-Bold", 13)
    c.drawString(36, h - 42, "HDFC BANK LIMITED")
    c.setFont("Helvetica", 9)
    c.drawString(36, h - 58, "IFSC: HDFC0001234  |  Page 1")
    y = h - 88
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(36, y, "Date")
    c.drawString(110, y, "Narration")
    c.drawString(320, y, "Chq./Ref.No.")
    c.drawRightString(450, y, "Withdrawal Amt.")
    c.drawRightString(515, y, "Deposit Amt.")
    c.drawRightString(574, y, "Closing Balance")
    y -= 20
    c.setFont("Helvetica", 8.2)
    c.drawString(36, y, "01-12-2026")
    c.drawString(110, y, "POS FUEL STATION")
    c.drawString(320, y, "100100100")
    c.drawRightString(450, y, "1,500.00")
    c.drawRightString(574, y, "8,500.00")
    y -= 12
    c.drawString(110, y, "TOTAL ENERGIES INDIA")

    # Page 2: columns shifted right by 45pt (simulates multi-page scan/photo alignment drift)
    c.showPage()
    c.setFont("Helvetica-Bold", 13)
    c.drawString(80, h - 42, "HDFC BANK LIMITED")
    c.setFont("Helvetica", 9)
    c.drawString(80, h - 58, "IFSC: HDFC0001234  |  Page 2")
    y = h - 88
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(80, y, "Date")
    c.drawString(155, y, "Narration")
    c.drawString(365, y, "Chq./Ref.No.")
    c.drawRightString(495, y, "Withdrawal Amt.")
    c.drawRightString(545, y, "Deposit Amt.")
    c.drawRightString(588, y, "Closing Balance")
    y -= 20
    c.setFont("Helvetica", 8.2)
    c.drawString(80, y, "02-12-2026")
    c.drawString(155, y, "NEFT CLIENT PAYMENT")
    c.drawString(365, y, "200200200")
    c.drawRightString(545, y, "5,000.00")
    c.drawRightString(588, y, "13,500.00")
    c.save()

    db = AppDatabase(db_path=tmp_path / "shifted.db")
    pipeline = ConversionPipeline(db=db)
    res = pipeline.process_single_sync(pdf_path)
    assert res.status == "success"
    assert len(res.transactions) == 2

    t0, t1 = res.transactions
    assert t0["narration"] == "POS FUEL STATION TOTAL ENERGIES INDIA"
    assert t0["value_date"] == ""  # Blank in PDF -> must remain blank, not fabricated
    assert t0["debit"] == 1500.0
    assert t0["balance"] == 8500.0

    assert t1["transaction_date"] == "02-12-2026"
    assert t1["narration"] == "NEFT CLIENT PAYMENT"
    assert t1["reference_number"] == "200200200"
    assert t1["credit"] == 5000.0
    assert t1["balance"] == 13500.0


def test_all_columns_extracted_and_wide_numeric_columns_aligned(tmp_path: Path) -> None:
    """
    Verify all columns (Date, Value Date, Ref/Chq No, Branch Code, Narration, Debit, Credit, Balance)
    extract accurately and wide amounts extending left of narrow headers stay in the right column.
    """
    from openpyxl import load_workbook
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    pdf_path = tmp_path / "all_cols_axis.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 13)
    c.drawString(30, h - 42, "AXIS BANK LTD")
    c.setFont("Helvetica", 9)
    c.drawString(30, h - 58, "IFSC: UTIB0000201  |  A/c: 918010012345678")

    y = h - 88
    c.setFont("Helvetica-Bold", 7.8)
    c.drawString(28, y, "Tran Date")
    c.drawString(82, y, "Value Date")
    c.drawString(138, y, "Chq No")
    c.drawString(192, y, "Particulars")
    c.drawString(342, y, "Init. Br")
    c.drawRightString(435, y, "Debit")
    c.drawRightString(505, y, "Credit")
    c.drawRightString(576, y, "Balance")

    rows = [
        ("01-12-2026", "01-12-2026", "112233", "RTGS SUPPLIER PAYMENT", "02684", "14,25,000.00", "", "1,17,122.24"),
        ("02-12-2026", "02-12-2026", "445566", "NEFT CUSTOMER RECEIPT", "08103", "", "2,50,000.00", "3,67,122.24"),
    ]
    y -= 20
    c.setFont("Helvetica", 7.8)
    for td, vd, chq, part, br, dr, cr, bal in rows:
        c.drawString(28, y, td)
        c.drawString(82, y, vd)
        c.drawString(138, y, chq)
        c.drawString(192, y, part)
        c.drawString(342, y, br)
        if dr:
            c.drawRightString(435, y, dr)
        if cr:
            c.drawRightString(505, y, cr)
        c.drawRightString(576, y, bal)
        y -= 18
    c.save()

    db = AppDatabase(db_path=tmp_path / "all_cols.db")
    pipeline = ConversionPipeline(db=db)
    res = pipeline.process_single_sync(pdf_path)
    assert res.status == "success"
    assert res.bank_code == "AXIS"
    assert len(res.transactions) == 2

    t0, t1 = res.transactions
    assert t0["transaction_date"] == "01-12-2026"
    assert t0["value_date"] == "01-12-2026"
    assert t0["reference_number"] == "112233"
    assert t0["narration"] == "RTGS SUPPLIER PAYMENT"
    assert t0["branch_code"] == "02684"
    assert t0["debit"] == 1425000.0
    assert t0["credit"] is None
    assert t0["balance"] == 117122.24

    assert t1["debit"] is None
    assert t1["credit"] == 250000.0
    assert t1["balance"] == 367122.24

    exp = pipeline.export_job_to_excel(res.job_id)
    assert exp["ok"] is True
    wb = load_workbook(exp["output_path"])
    ws = wb["Transactions"]
    headers = [ws.cell(1, col).value for col in range(1, ws.max_column + 1)]
    assert "Value Date" in headers
    assert "Init. Br" in headers
    assert "Debit" in headers
    assert "Credit" in headers
    assert "Balance" in headers


def test_od_cc_account_separate_columns_not_swapped(tmp_path: Path) -> None:
    """
    Verify OD/CC accounts (where Deposit decreases DR balance and Withdrawal increases DR balance)
    keep Debit and Credit in their exact PDF columns without flipping.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    pdf_path = tmp_path / "od_account.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 13)
    c.drawString(36, h - 42, "HDFC BANK LIMITED")
    c.setFont("Helvetica", 9)
    c.drawString(36, h - 58, "IFSC: HDFC0001234  |  CC/OD Account")
    y = h - 88
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(36, y, "Date")
    c.drawString(96, y, "Narration")
    c.drawString(270, y, "Chq./Ref.No.")
    c.drawString(355, y, "Value Dt")
    c.drawRightString(462, y, "Withdrawal Amt.")
    c.drawRightString(520, y, "Deposit Amt.")
    c.drawRightString(578, y, "Closing Balance")
    y -= 20
    c.setFont("Helvetica", 8.2)
    # Row 1: Deposit (Credit) 2,25,049 reduces OD DR balance from 10,00,000 to 7,74,951
    c.drawString(36, y, "01-07-2026")
    c.drawString(96, y, "NEFT BY PHONEPE")
    c.drawString(270, y, "101")
    c.drawString(355, y, "01-07-2026")
    c.drawRightString(520, y, "2,25,049.00")
    c.drawRightString(578, y, "7,74,951.00")
    y -= 18
    # Row 2: Withdrawal (Debit) 1,250 increases OD DR balance from 7,74,951 to 7,76,201
    c.drawString(36, y, "02-07-2026")
    c.drawString(96, y, "TO TRF-STAMP")
    c.drawString(270, y, "102")
    c.drawString(355, y, "02-07-2026")
    c.drawRightString(462, y, "1,250.00")
    c.drawRightString(578, y, "7,76,201.00")
    c.save()

    db = AppDatabase(db_path=tmp_path / "od.db")
    pipeline = ConversionPipeline(db=db)
    res = pipeline.process_single_sync(pdf_path)
    assert len(res.transactions) == 2
    assert res.transactions[0]["credit"] == 225049.0
    assert res.transactions[0]["debit"] is None
    assert res.transactions[1]["debit"] == 1250.0
    assert res.transactions[1]["credit"] is None


def test_wide_vs_narrow_amounts_and_opening_balance_skip(tmp_path: Path) -> None:
    """
    Verify right-aligned wide vs narrow amounts in Deposit/Withdrawal columns never shift the
    column boundary across columns, and balance-only Opening Balance summary rows are skipped.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    pdf_path = tmp_path / "Ambika_wide_narrow.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 13)
    c.drawString(36, h - 42, "HDFC BANK LIMITED")
    y = h - 80
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(36, y, "Date")
    c.drawString(96, y, "Narration")
    c.drawString(270, y, "Chq./Ref.No.")
    c.drawString(345, y, "Value Dt")
    c.drawRightString(452, y, "Withdrawal Amt.")
    c.drawRightString(520, y, "Deposit Amt.")
    c.drawRightString(578, y, "Closing Balance")
    y -= 18
    c.setFont("Helvetica", 8.2)
    # Summary row with no debit/credit -> should be skipped
    c.drawString(36, y, "01-07-2026")
    c.drawString(96, y, "Opening Balance")
    c.drawRightString(578, y, "5,00,000.00")
    y -= 16
    rows = [
        ("01-07-2026", "NEFT BY PHONEPE", "2,25,049.00", "", "7,25,049.00"),
        ("02-07-2026", "TO TRF-STAMP", "1,250.00", "", "7,23,799.00"),
        ("02-07-2026", "PROCESSING CHARGE", "540.00", "", "7,23,259.00"),
        ("02-07-2026", "RTGS TO SHRI AMBICA", "16,15,000.00", "", "8,91,741.00"),
        ("03-07-2026", "CASH RECEIVED", "", "90,000.00", "8,01,741.00"),
    ]
    for dt, narr, dr, cr, bal in rows:
        c.drawString(36, y, dt)
        c.drawString(96, y, narr)
        c.drawString(345, y, dt)
        if dr:
            c.drawRightString(452, y, dr)
        if cr:
            c.drawRightString(520, y, cr)
        c.drawRightString(578, y, bal)
        y -= 16
    c.save()

    db = AppDatabase(db_path=tmp_path / "ambika.db")
    pipeline = ConversionPipeline(db=db)
    res = pipeline.process_single_sync(pdf_path)
    assert len(res.transactions) == 5
    assert res.transactions[0]["narration"] == "NEFT BY PHONEPE"
    assert res.transactions[0]["debit"] == 225049.0
    assert res.transactions[0]["credit"] is None
    assert res.transactions[2]["debit"] == 540.0
    assert res.transactions[3]["debit"] == 1615000.0
    assert res.transactions[4]["credit"] == 90000.0
    assert res.transactions[4]["debit"] is None


def test_credit_first_deposit_withdrawal_column_order(tmp_path: Path) -> None:
    """
    Verify tables with Credit/Deposit column before Debit/Withdrawal map both columns accurately.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    pdf_path = tmp_path / "credit_first.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 13)
    c.drawString(36, h - 42, "EXAMPLE COMMERCIAL BANK")
    y = h - 80
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(36, y, "Date")
    c.drawString(100, y, "Narration")
    c.drawRightString(420, y, "Deposit Amt.")
    c.drawRightString(500, y, "Withdrawal Amt.")
    c.drawRightString(575, y, "Balance")
    y -= 18
    c.setFont("Helvetica", 8.2)
    rows = [
        ("01-07-2026", "NEFT I/W PHONEPE", "2,25,049.00", "", "2,25,049.00"),
        ("02-07-2026", "CASH RECEIVED", "90,000.00", "", "3,15,049.00"),
        ("02-07-2026", "TO TRF STAMP", "", "1,250.00", "3,13,799.00"),
        ("03-07-2026", "RTGS O/W AMBICA", "", "1,60,000.00", "1,53,799.00"),
    ]
    for dt, narr, cr, dr, bal in rows:
        c.drawString(36, y, dt)
        c.drawString(100, y, narr)
        if cr:
            c.drawRightString(420, y, cr)
        if dr:
            c.drawRightString(500, y, dr)
        c.drawRightString(575, y, bal)
        y -= 16
    c.save()

    db = AppDatabase(db_path=tmp_path / "cf.db")
    pipeline = ConversionPipeline(db=db)
    res = pipeline.process_single_sync(pdf_path)
    assert len(res.transactions) == 4
    assert res.transactions[0]["credit"] == 225049.0
    assert res.transactions[0]["debit"] is None
    assert res.transactions[1]["credit"] == 90000.0
    assert res.transactions[2]["debit"] == 1250.0
    assert res.transactions[2]["credit"] is None
    assert res.transactions[3]["debit"] == 160000.0
    assert res.transactions[3]["credit"] is None


def test_au_bordered_vertically_centered_and_dash_columns(tmp_path: Path) -> None:
    """
    Verify AU Small Finance Bank style bordered tables with vertically centered rows,
    multiline narration/ref cells, and '-' placeholders in Debit/Credit keep exact positive
    Credit/Debit amounts, full Narration text, and unshifted Reference numbers.
    Also verify coordinate extraction keeps right-aligned '-' in Debit separate from Credit.
    """
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    # 1. Bordered vertically-centered AU-style PDF
    au_pdf = tmp_path / "AU_bordered.pdf"
    doc = SimpleDocTemplate(str(au_pdf), pagesize=A4, leftMargin=24, rightMargin=24, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    body_style = styles["Normal"].clone("au_body")
    body_style.fontSize = 7.5
    body_style.leading = 9.5

    hdr = [
        "Transaction\nDate",
        "Value\nDate",
        "Description/Narration",
        "Cheque/\nReference No.",
        "Debit (INR)",
        "Credit (INR)",
        "Balance (INR)",
    ]
    data = [
        hdr,
        [
            "30 Jan 2026",
            "30 Jan 2026",
            Paragraph("NEFT CR-<br/>ICICN42026013052145329 -<br/>BHARAT CARGO MOVERS<br/>-ICIC0SF0002", body_style),
            "ICICN4202601305214\n5329",
            "-",
            "3,62,156.00",
            "6,65,091.95",
        ],
        [
            "31 Jan 2026",
            "31 Jan 2026",
            Paragraph("NEFT CR-<br/>ICICN22026013144537377 -<br/>CREDIT CARD OPERATIONS", body_style),
            "ICICN2202601314453\n7377",
            "-",
            "10,924.00",
            "6,76,015.95",
        ],
        [
            "31 Jan 2026",
            "31 Jan 2026",
            Paragraph("RTGS DR-<br/>AUBLR6202601312166375<br/>-E COLLECTION-RETAIL", body_style),
            "AUBLR620260131216\n6375",
            "7,50,000.00",
            "-",
            "13,114.95",
        ],
    ]
    table = Table(data, colWidths=[56, 56, 160, 88, 62, 62, 62])
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (-1, 0), "CENTER"),
                ("ALIGN", (4, 1), (-1, -1), "RIGHT"),
            ]
        )
    )
    doc.build([Paragraph("AU SMALL FINANCE BANK - ACCOUNT STATEMENT", styles["Heading3"]), table])

    db = AppDatabase(db_path=tmp_path / "au_b.db")
    pipeline = ConversionPipeline(db=db)
    res = pipeline.process_single_sync(au_pdf)
    assert len(res.transactions) == 3
    assert res.transactions[0]["narration"].startswith("NEFT CR-")
    assert res.transactions[0]["reference_number"] == "ICICN42026013052145329"
    assert res.transactions[0]["credit"] == 362156.0
    assert res.transactions[0]["debit"] is None
    assert res.transactions[1]["reference_number"] == "ICICN22026013144537377"
    assert res.transactions[1]["credit"] == 10924.0
    assert res.transactions[2]["debit"] == 750000.0
    assert res.transactions[2]["credit"] is None
    assert res.validation_summary["total_credit"] == 373080.0
    assert res.validation_summary["total_debit"] == 750000.0

    # 2. Borderless centered-header coordinate case with right-aligned '-' in Debit
    coord_pdf = tmp_path / "AU_borderless_dashes.pdf"
    c = canvas.Canvas(str(coord_pdf), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 12)
    c.drawString(36, h - 42, "AU SMALL FINANCE BANK")
    y = h - 80
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(36, y, "Date")
    c.drawString(110, y, "Narration")
    c.drawCentredString(410, y, "Debit (INR)")
    c.drawCentredString(485, y, "Credit (INR)")
    c.drawRightString(570, y, "Balance")
    y -= 18
    c.setFont("Helvetica", 8.2)
    # Right edge of Debit at 442 (well right of centered header 'Debit (INR)' end ~433)
    c.drawString(36, y, "30-01-2026")
    c.drawString(110, y, "NEFT CR BHARAT CARGO")
    c.drawRightString(442, y, "-")
    c.drawRightString(512, y, "3,62,156.00")
    c.drawRightString(570, y, "6,65,091.95")
    y -= 16
    c.drawString(36, y, "31-01-2026")
    c.drawString(110, y, "NEFT CR OPERATIONS")
    c.drawRightString(442, y, "-")
    c.drawRightString(512, y, "10,924.00")
    c.drawRightString(570, y, "6,76,015.95")
    y -= 16
    c.drawString(36, y, "31-01-2026")
    c.drawString(110, y, "RTGS DR RETAIL")
    c.drawRightString(442, y, "7,50,000.00")
    c.drawRightString(512, y, "-")
    c.drawRightString(570, y, "13,114.95")
    c.save()

    res2 = pipeline.process_single_sync(coord_pdf)
    assert len(res2.transactions) == 3
    assert res2.transactions[0]["credit"] == 362156.0
    assert res2.transactions[0]["debit"] is None
    assert res2.transactions[1]["credit"] == 10924.0
    assert res2.transactions[2]["debit"] == 750000.0
    assert res2.transactions[2]["credit"] is None


def test_bandhan_bank_month_first_and_wrapped_dates(tmp_path: Path) -> None:
    """
    Verify Bandhan Bank statements with Month-first ('May 11, 2025'), full/4-letter month names,
    'Tran Date'/'Effect Date' headers, and wrapped 2-line dates extract all transactions accurately.
    """
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    db = AppDatabase(db_path=tmp_path / "bandhan.db")
    pipeline = ConversionPipeline(db=db)

    # 1. Borderless Bandhan NetBanking style with 'May 11, 2025' and wrapped year
    pdf_path = tmp_path / "Bandhan_netbanking.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 13)
    c.drawString(36, h - 42, "BANDHAN BANK LIMITED")
    c.setFont("Helvetica", 9)
    c.drawString(36, h - 58, "IFSC: BDBL0001234  |  Account: XXXXXX3490")
    y = h - 84
    c.setFont("Helvetica-Bold", 8.2)
    c.drawString(36, y, "Tran Date")
    c.drawString(102, y, "Effect Date")
    c.drawString(168, y, "Description")
    c.drawString(330, y, "Instrument No")
    c.drawRightString(448, y, "Debit")
    c.drawRightString(512, y, "Credit")
    c.drawRightString(574, y, "Balance")
    y -= 18
    c.setFont("Helvetica", 8.0)
    # Row 1: May 11, 2025
    c.drawString(36, y, "May 11, 2025")
    c.drawString(102, y, "May 11, 2025")
    c.drawString(168, y, "NEFT CR SALARY")
    c.drawString(330, y, "123456")
    c.drawRightString(512, y, "45,000.00")
    c.drawRightString(574, y, "45,000.00")
    y -= 16
    # Row 2: Wrapped 2-line coordinate date: 'June 02,' / '2025'
    c.drawString(36, y, "June 02,")
    c.drawString(102, y, "June 02, 2025")
    c.drawString(168, y, "UPI DEBIT GROCERY")
    c.drawString(330, y, "998877")
    c.drawRightString(448, y, "1,500.00")
    c.drawRightString(574, y, "43,500.00")
    y -= 10
    c.drawString(36, y, "2025")
    c.drawString(168, y, "SUPERMARKET")
    y -= 16
    # Row 3: '15 Sept 2025'
    c.drawString(36, y, "15 Sept 2025")
    c.drawString(102, y, "15 Sept 2025")
    c.drawString(168, y, "ATM CASH WITHDRAWAL")
    c.drawString(330, y, "554433")
    c.drawRightString(448, y, "3,500.00")
    c.drawRightString(574, y, "40,000.00")
    c.save()

    res1 = pipeline.process_single_sync(pdf_path)
    assert res1.bank_code == "BANDHAN"
    assert len(res1.transactions) == 3
    assert res1.transactions[0]["transaction_date"] == "11-05-2025"
    assert res1.transactions[0]["credit"] == 45000.0
    assert res1.transactions[1]["transaction_date"] == "02-06-2025"
    assert res1.transactions[1]["debit"] == 1500.0
    assert "SUPERMARKET" in res1.transactions[1]["narration"]
    assert res1.transactions[2]["transaction_date"] == "15-09-2025"
    assert res1.transactions[2]["debit"] == 3500.0

    # 2. Bordered Bandhan statement with 2-row table header and wrapped cell dates
    b_pdf = tmp_path / "Bandhan_bordered.pdf"
    doc = SimpleDocTemplate(str(b_pdf), pagesize=A4, leftMargin=24, rightMargin=24, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    tbl_data = [
        ["Transaction", "Value", "Description", "Cheque /", "Withdrawals", "Deposits", "Balance"],
        ["Date", "Date", "", "Instrument", "(Dr)", "(Cr)", ""],
        ["01-Apr-\n2026", "01-Apr-\n2026", "NEFT CR CLIENT", "887766", "-", "25,000.00", "25,000.00"],
        ["May 11,\n2026", "May 11,\n2026", "RTGS DR VENDOR", "112233", "5,000.00", "-", "20,000.00"],
    ]
    tbl = Table(tbl_data, colWidths=[64, 64, 150, 74, 64, 64, 66])
    tbl.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 8.0),
            ]
        )
    )
    doc.build([Paragraph("BANDHAN BANK LIMITED - IFSC BDBL0000101", styles["Heading3"]), tbl])

    res2 = pipeline.process_single_sync(b_pdf)
    assert res2.bank_code == "BANDHAN"
    assert len(res2.transactions) == 2
    assert res2.transactions[0]["transaction_date"] == "01-04-2026"
    assert res2.transactions[0]["credit"] == 25000.0
    assert res2.transactions[1]["transaction_date"] == "11-05-2026"
    assert res2.transactions[1]["debit"] == 5000.0


def test_vertical_lines_only_packed_table_and_combined_drcr_column(tmp_path: Path) -> None:
    """
    Verify two common Indian bank layouts:
    1) Vertical column lines + outer frame without horizontal row dividers (where pdfplumber packs
       all transactions into a single newline-separated cell -> coordinate extraction extracts all rows).
    2) Combined 'Debit/Credit' single amount column with prefix/suffix 'Cr'/'Dr', leading Tran ID
       column before Date, and compact ('01Apr2026') / ISO-T timestamps ('2026-04-02T10:15:00').
    """
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    db = AppDatabase(db_path=tmp_path / "multiformat.db")
    pipeline = ConversionPipeline(db=db)

    # 1. Vertical lines + outer border without inner horizontal row lines
    v_pdf = tmp_path / "vertical_only.pdf"
    doc = SimpleDocTemplate(str(v_pdf), pagesize=A4, leftMargin=24, rightMargin=24, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    tbl_data = [
        ["Transaction Date", "Description", "Debit", "Credit", "Balance"],
        [
            "01-04-2026\n02-04-2026\n03-04-2026",
            "NEFT CR SALARY\nUPI DR GROCERY\nATM WITHDRAWAL",
            "-\n1,200.00\n2,000.00",
            "50,000.00\n-\n-",
            "50,000.00\n48,800.00\n46,800.00",
        ],
    ]
    tbl = Table(tbl_data, colWidths=[90, 200, 80, 80, 90])
    tbl.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.75, colors.black),
                ("LINEAFTER", (0, 0), (-2, -1), 0.5, colors.grey),
                ("LINEBELOW", (0, 0), (-1, 0), 0.75, colors.black),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ]
        )
    )
    doc.build([Paragraph("KARUR VYSYA BANK - IFSC KVBL0001102", styles["Heading3"]), tbl])

    res1 = pipeline.process_single_sync(v_pdf)
    assert res1.bank_code == "GENERIC"
    assert len(res1.transactions) == 3
    assert res1.transactions[0]["credit"] == 50000.0
    assert res1.transactions[1]["debit"] == 1200.0
    assert res1.transactions[2]["debit"] == 2000.0
    assert res1.transactions[2]["balance"] == 46800.0

    # 2. Leading Tran ID + compact/ISO-T dates + combined Debit/Credit column with prefix/suffix Cr/Dr
    c_pdf = tmp_path / "combined_drcr.pdf"
    c = canvas.Canvas(str(c_pdf), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 12)
    c.drawString(36, h - 40, "PAYTM PAYMENTS BANK - PYTM0123456")
    y = h - 75
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(36, y, "Ref No")
    c.drawString(110, y, "Date")
    c.drawString(210, y, "Transaction Details")
    c.drawRightString(470, y, "Debit/Credit")
    c.drawRightString(565, y, "Balance")
    y -= 18
    c.setFont("Helvetica", 8.2)
    c.drawString(36, y, "TXN1001")
    c.drawString(110, y, "01Apr2026")
    c.drawString(210, y, "NEFT RECEIPT CLIENT")
    c.drawRightString(470, y, "Cr 5,000.00")
    c.drawRightString(565, y, "15,000.00")
    y -= 16
    c.drawString(36, y, "TXN1002")
    c.drawString(110, y, "2026-04-02T10:15:00")
    c.drawString(210, y, "MERCHANT PAYMENT")
    c.drawRightString(470, y, "1,250.00(Dr)")
    c.drawRightString(565, y, "13,750.00")
    c.save()

    res2 = pipeline.process_single_sync(c_pdf)
    assert res2.bank_code == "GENERIC"
    assert len(res2.transactions) == 2
    assert res2.transactions[0]["transaction_date"] == "01-04-2026"
    assert res2.transactions[0]["credit"] == 5000.0
    assert res2.transactions[0]["debit"] is None
    assert res2.transactions[1]["transaction_date"] == "02-04-2026"
    assert res2.transactions[1]["debit"] == 1250.0
    assert res2.transactions[1]["credit"] is None


def test_bandhan_ac_statement_march31_inr_drcr_layout(tmp_path: Path) -> None:
    """
    Verify exact Bandhan Bank 'Statement Details' PDF format:
    - Headers: Transaction Date | Value Date | Description | Amount | Dr / Cr | Balance
    - Date format without space between month & day ('March31, 2026', 'March05, 2026')
    - Currency glued to amount ('INR25,000.00', 'INR27,357.86')
    - Separate 'Dr / Cr' column ('Cr' / 'Dr')
    """
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    pdf_path = tmp_path / "Bandhan_AC_3490_sample.pdf"
    doc = SimpleDocTemplate(str(pdf_path), pagesize=A4, leftMargin=24, rightMargin=24, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    body_style = styles["Normal"].clone("bandhan_body")
    body_style.fontSize = 8.0
    body_style.leading = 10.0

    rows = [
        ["Transaction Date", "Value Date", "Description", "Amount", "Dr / Cr", "Balance"],
        [
            "March31, 2026",
            "March31, 2026",
            Paragraph("NEFT Cr-ICIC0SF0002-<br/>JITENDRA NAVINCHANDRA<br/>NARSINGANI-<br/>ICICN12026033130567445", body_style),
            "INR25,000.00",
            "Cr",
            "INR27,357.86",
        ],
        [
            "March31, 2026",
            "March31, 2026",
            Paragraph("CASA Credit Interest<br/>Capitalized", body_style),
            "INR34.00",
            "Cr",
            "INR2,357.86",
        ],
        [
            "March26, 2026",
            "March26, 2026",
            Paragraph("UPI/DR/D120593276861/<br/>GUJARAT ST/ptyb", body_style),
            "INR1,140.00",
            "Dr",
            "INR2,323.86",
        ],
        [
            "March05, 2026",
            "March05, 2026",
            Paragraph("Successful-Withdrawal- ACH<br/>Debit-Bandhan Bank Limited-<br/>BDBL0000000003693242", body_style),
            "INR22,907.00",
            "Dr",
            "INR4,262.86",
        ],
    ]
    tbl = Table(rows, colWidths=[82, 82, 180, 74, 46, 78])
    tbl.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#102a43")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 8.0),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("ALIGN", (2, 1), (2, -1), "LEFT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    doc.build([Paragraph("BANDHAN BANK LIMITED - Statement Details", styles["Heading3"]), tbl])

    db = AppDatabase(db_path=tmp_path / "bandhan_exact.db")
    pipeline = ConversionPipeline(db=db)
    res = pipeline.process_single_sync(pdf_path)
    assert res.bank_code == "BANDHAN"
    assert len(res.transactions) == 4
    assert res.transactions[0]["transaction_date"] == "31-03-2026"
    assert res.transactions[0]["value_date"] == "31-03-2026"
    assert res.transactions[0]["credit"] == 25000.0
    assert res.transactions[0]["debit"] is None
    assert res.transactions[0]["balance"] == 27357.86
    assert res.transactions[1]["credit"] == 34.0
    assert res.transactions[2]["transaction_date"] == "26-03-2026"
    assert res.transactions[2]["debit"] == 1140.0
    assert res.transactions[2]["credit"] is None
    assert res.transactions[3]["transaction_date"] == "05-03-2026"
    assert res.transactions[3]["debit"] == 22907.0
    assert res.transactions[3]["balance"] == 4262.86
    assert res.validation_summary["total_credit"] == 25034.0
    assert res.validation_summary["total_debit"] == 24047.0


def test_bob_tightly_spaced_wrapped_narration_and_footer_filtering(tmp_path: Path) -> None:
    """
    Verify tightly spaced digital BOB-style rows do not bleed wrapped narration suffixes
    (like 'ent' or '11253307051@ok') into the following row's TextLine, and clipped
    footer disclaimer fragments are excluded from narrations.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    pdf_path = tmp_path / "BOB_tight_rows.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 12)
    c.drawString(30, h - 38, "BANK OF BARODA")
    c.setFont("Helvetica", 8.5)
    c.drawString(30, h - 52, "IFSC: BARB0BHAVNA  |  Account Statement")

    y = h - 82
    c.setFont("Helvetica-Bold", 7.8)
    c.drawString(30, y, "Tran Date")
    c.drawString(90, y, "Value Date")
    c.drawString(150, y, "Narration")
    c.drawString(345, y, "Chq.No.")
    c.drawRightString(445, y, "Withdrawal")
    c.drawRightString(505, y, "Deposit")
    c.drawRightString(570, y, "Balance")

    c.setFont("Helvetica", 7.5)
    # Row 1: wrapped 'ent' only 3.2pt above Row 2
    y -= 16
    c.drawString(30, y, "02-04-2025")
    c.drawString(90, y, "01-04-2025")
    c.drawString(150, y, "UPI/765057159248/08:36:37/UPI/BBPSBP@ybl/Paym")
    c.drawString(345, y, "765057159248")
    c.drawRightString(445, y, "823.50")
    c.drawRightString(570, y, "9,000.00")
    y -= 8.5
    c.drawString(150, y, "ent")

    # Row 2: starts 3.2pt below 'ent', also wraps 'gpay-' -> '11253307051@ok'
    y -= 11.7
    c.drawString(30, y, "02-04-2025")
    c.drawString(90, y, "01-04-2025")
    c.drawString(150, y, "UPI/230588674502/08:37:35/UPI/gpay-")
    c.drawString(345, y, "230588674502")
    c.drawRightString(445, y, "823.50")
    c.drawRightString(570, y, "8,176.50")
    y -= 8.5
    c.drawString(150, y, "11253307051@ok")

    # Row 3: starts 3.2pt below '11253307051@ok'
    y -= 11.7
    c.drawString(30, y, "02-04-2025")
    c.drawString(90, y, "01-04-2025")
    c.drawString(150, y, "UPI/462343344903/08:38:40/UPI/BBPSBP@ybl/Paym")
    c.drawString(345, y, "462343344903")
    c.drawRightString(445, y, "823.50")
    c.drawRightString(570, y, "7,353.00")
    y -= 8.5
    c.drawString(150, y, "ent")

    # Clipped BOB disclaimer footer in middle column
    y -= 16
    c.drawString(150, y, "discrepancy, we advise you to take up with your base branch or raise a")
    y -= 9
    c.drawString(150, y, "hence does not require signature. Statement is generated on 18/05/2026")
    y -= 9
    c.drawString(150, y, "maintained in the bank containing transactions carried out in normal")
    c.save()

    db = AppDatabase(db_path=tmp_path / "bob_tight.db")
    pipeline = ConversionPipeline(db=db)
    res = pipeline.process_single_sync(pdf_path)
    assert res.bank_code == "BOB"
    assert len(res.transactions) == 3

    assert res.transactions[0]["narration"] == "UPI/765057159248/08:36:37/UPI/BBPSBP@ybl/Payment"
    assert res.transactions[1]["narration"] == "UPI/230588674502/08:37:35/UPI/gpay-11253307051@ok"
    assert res.transactions[2]["narration"] == "UPI/462343344903/08:38:40/UPI/BBPSBP@ybl/Payment"
    for txn in res.transactions:
        assert "discrepancy" not in txn["narration"].lower()
        assert "signature" not in txn["narration"].lower()


def test_bob_rep31_ledger_report_detection_and_footer_skip(tmp_path: Path) -> None:
    """Verify BOB REP31 Customer Account Ledger Report detects BOB and skips date-prefixed URL/page footers."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    pdf_path = tmp_path / "BOB_REP31.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica", 8)
    c.drawString(30, h - 25, "Transaction Details")
    c.drawRightString(w - 30, h - 25, "Page 13 of 19")
    c.setFont("Courier", 7.2)
    y = h - 55
    for line in [
        "Service OutLet : 4234  SUKHPUR, GUJARAT",
        "Account No     : 42340100006411   INR TARUNSINH BHAVSANGJI BARACH",
        "B/F Balance    : 82.92Cr",
        "Peg Review date: 31-12-2099                                    Order by GL. Date.",
        "-" * 115,
    ]:
        c.drawString(30, y, line)
        y -= 10

    c.setFont("Courier-Bold", 7.0)
    c.drawString(30, y, "GL.")
    c.drawString(82, y, "Value")
    c.drawString(134, y, "Tran Id")
    c.drawString(182, y, "Instrmnt")
    c.drawString(228, y, "Particulars")
    c.drawRightString(440, y, "Transaction")
    c.drawRightString(505, y, "Transaction")
    c.drawRightString(565, y, "Balance")
    y -= 9
    c.drawString(30, y, "Date")
    c.drawString(82, y, "Date")
    c.drawString(182, y, "Number")
    c.drawRightString(440, y, "Debit Amount")
    c.drawRightString(505, y, "Credit Amount")
    y -= 14

    c.setFont("Courier", 6.8)
    rows = [
        ("02-04-2025", "01-04-2025", "S2620482", "", "UPI/873748599036/22:10:11/UPI/gpay-11193562935@ok", "60.00", "", "22.92Cr"),
        ("05-04-2025", "05-04-2025", "00577544", "", "SATGURU INDUSTRIES", "", "20,000.00", "20,022.92Cr"),
        ("05-04-2025", "05-04-2025", "S64962905", "", "UPI/509524282377/21:38:55/UPI/42340100006983@barb", "500.00", "", "19,522.92Cr"),
    ]
    for gdt, vdt, tid, inst, part, dr, cr, bal in rows:
        c.drawString(30, y, gdt)
        c.drawString(82, y, vdt)
        c.drawString(134, y, tid)
        if inst:
            c.drawString(182, y, inst)
        c.drawString(228, y, part)
        if dr:
            c.drawRightString(440, y, dr)
        if cr:
            c.drawRightString(505, y, cr)
        c.drawRightString(565, y, bal)
        y -= 11

    y -= 12
    c.drawString(140, y, "Page Total Credit :     20,000.00")
    y -= 10
    c.drawString(140, y, "Page Total Debit  :        560.00")
    y -= 12
    c.drawString(30, y, "07-09-2026 15:34:18    BANK OF BARODA SUKHPUR, GUJARAT    Page 21")
    c.drawString(30, 20, "https://cbdrpt001.bankofbaroda.co.in:22000/finbranch/arjspmorph/INFENG/tran_rpt.jsp?... 07-09-2026")
    c.save()

    db = AppDatabase(db_path=tmp_path / "bob_rep31.db")
    res = ConversionPipeline(db=db).process_single_sync(pdf_path)
    assert res.bank_code == "BOB"
    assert len(res.transactions) == 3
    assert res.validation_summary["failed_count"] == 0
    assert res.validation_summary["valid_count"] == 3


def test_sbi_date_value_date_bordered_table_and_icici_beneficiary(tmp_path: Path) -> None:
    """Verify SBI bordered table with Date (Value Date) and ICICI beneficiary text detects SBI and maps Ref/Cheque No."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    pdf_path = tmp_path / "SBI_bordered.pdf"
    doc = SimpleDocTemplate(str(pdf_path), pagesize=A4, leftMargin=20, rightMargin=20, topMargin=28, bottomMargin=28)
    styles = getSampleStyleSheet()
    body = styles["Normal"].clone("sbi_body_t")
    body.fontSize = 6.8
    body.leading = 8.2

    hdr = ["Date (Value Date)", "Narration", "Ref/Cheque No.", "Branch Code", "Debit", "Credit", "Balance"]
    data = [
        hdr,
        [
            "01-May-26\n(01-May-2026)",
            Paragraph("BY TRANSFER<br/>NEFT*UTIB0001506*AXNPN12148610028*PHONEPE<br/>LIMITED-", body),
            "TRANSFER FROM 99509044300",
            "4430",
            "",
            "3,26,314.69",
            "3,27,089.69",
        ],
        [
            "01-May-26\n(01-May-2026)",
            Paragraph("TO TRANSFER<br/>INB RTGS UTR NO: SBINR12026050126249249<br/>ICICI BANK EDFS", body),
            Paragraph("RTGS INB: CR0BIFZPY0 TRANSFER<br/>TO 4599113044303 ICICI BANK EDFS", body),
            "99922",
            "4,29,000.00",
            "",
            "2,491.19",
        ],
        [
            "01-May-26\n(01-May-2026)",
            "MIN BAL CHGS",
            "",
            "99999",
            "1,432.60",
            "",
            "1,058.59",
        ],
    ]
    tbl = Table(data, colWidths=[65, 165, 120, 42, 52, 52, 54])
    tbl.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("FONTSIZE", (0, 0), (-1, -1), 6.8),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    doc.build([
        Paragraph("SBI - Account Statement for the period 01/05/2026 to 31/05/2026", styles["Heading4"]),
        Paragraph("Account Number: 00000039217863996  |  Branch: KESHOD  |  Opening Balance: 775.00", body),
        tbl,
        Paragraph("**This is a computer generated statement and does not require a signature.", body),
    ])

    db = AppDatabase(db_path=tmp_path / "sbi_t.db")
    res = ConversionPipeline(db=db).process_single_sync(pdf_path)
    assert res.bank_code == "SBI"
    assert len(res.transactions) == 3
    assert res.transactions[0]["transaction_date"] == "01-05-2026"
    assert res.transactions[0]["value_date"] == "01-05-2026"
    assert res.transactions[0]["reference_number"] == "TRANSFER FROM 99509044300"
    assert "TRANSFER FROM" not in res.transactions[0]["narration"]
    assert res.transactions[2]["narration"] == "MIN BAL CHGS"


def test_mandvi_coop_sponsor_ifsc_and_dr_overdraft_validation(tmp_path: Path) -> None:
    """Verify co-op bank with sponsor UTIB IFSC falls back to GENERIC and DR overdraft balances validate cleanly."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    pdf_path = tmp_path / "Mandvi_Coop.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 10)
    c.drawCentredString(w / 2, h - 35, "THE MANDVI MERCANTILE CO-OPERATIVE BANK LTD")
    c.setFont("Helvetica", 8.5)
    c.drawCentredString(w / 2, h - 48, "HEAD OFFICE G.T.ROAD, MANDVI, KUTCH")
    c.drawCentredString(w / 2, h - 70, "STATEMENT OF ACCOUNT")
    c.drawString(30, h - 95, "JALARAM PETROLEUM")
    c.drawString(300, h - 95, "IFSC CODE : UTIB0SMMCB1")

    y = h - 130
    c.line(25, y + 12, w - 25, y + 12)
    c.setFont("Helvetica-Bold", 8)
    c.drawString(28, y, "DATE")
    c.drawString(90, y, "DESCRIPTION")
    c.drawString(260, y, "Mode")
    c.drawString(300, y, "Chq.No")
    c.drawRightString(410, y, "Withdrawal")
    c.drawRightString(480, y, "Deposit")
    c.drawRightString(565, y, "Balance")
    c.line(25, y - 4, w - 25, y - 4)

    c.setFont("Helvetica", 8)
    y -= 16
    c.drawString(90, y, "Opening Balance")
    c.drawRightString(565, y, "1087541.99  DR")
    y -= 14
    c.drawString(28, y, "02/04/2026")
    c.drawString(90, y, "[N/I]SBIN226091837674-JALARAM")
    c.drawString(260, y, "TRF")
    c.drawString(300, y, "-")
    c.drawRightString(480, y, "113000.00")
    c.drawRightString(565, y, "974541.99  DR")
    y -= 11
    c.drawString(90, y, "PETROLEUM-UTIB Value")
    y -= 14
    c.drawString(28, y, "02/04/2026")
    c.drawString(90, y, "BY CASH")
    c.drawString(260, y, "CASH")
    c.drawString(300, y, "-")
    c.drawRightString(480, y, "256000.00")
    c.drawRightString(565, y, "718541.99  DR")
    y -= 14
    c.drawString(28, y, "02/04/2026")
    c.drawString(90, y, "[R/O]GSCBH26092192470-SBIN0000")
    c.drawString(260, y, "TRF")
    c.drawString(300, y, "1069")
    c.drawRightString(410, y, "1780059.00")
    c.drawRightString(565, y, "2498600.99  DR")
    y -= 11
    c.drawString(90, y, "424-JALARAM PETROLEUM")
    y -= 14
    c.drawString(90, y, "Closing Balance")
    c.drawRightString(565, y, "2498600.99  DR")
    y -= 16
    c.setFont("Helvetica-Bold", 8)
    c.drawString(28, y, "Grand Total :")
    c.drawRightString(410, y, "1780059.00")
    c.drawRightString(480, y, "369000.00")
    c.save()

    db = AppDatabase(db_path=tmp_path / "mandvi.db")
    res = ConversionPipeline(db=db).process_single_sync(pdf_path)
    assert res.bank_code == "GENERIC"
    assert len(res.transactions) == 3
    assert res.transactions[1]["narration"] == "BY CASH"
    assert res.validation_summary["valid_count"] == 3
    assert res.validation_summary["review_count"] == 0
    assert res.validation_summary["failed_count"] == 0


def test_bccb_and_junagadh_coop_with_sponsor_ifsc(tmp_path: Path) -> None:
    """Verify BCCB (CO-OP.) and Junagadh Commercial Co-op do not get hijacked by sponsor IFSCs."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    # 1. BCCB (UTIB0BCCB01)
    bccb_pdf = tmp_path / "BCCB.pdf"
    doc = SimpleDocTemplate(str(bccb_pdf), pagesize=A4, leftMargin=20, rightMargin=20, topMargin=28, bottomMargin=28)
    styles = getSampleStyleSheet()
    tbl = Table(
        [
            ["Date", "Narration", "Cheque No./Ref.No", "Withdrawal", "Deposit", "Balance"],
            ["01/07/2026", "Opening Balance", "", "", "", "2126087.69 DR"],
            ["01/07/2026", "NEFT,BY-PHONEPE", "", "", "225049.00", "1901038.69 DR"],
            ["02/07/2026", "TO TRF-STAMP", "", "1250.00", "", "1902288.69 DR"],
            ["31/07/2026", "Closing Balance", "", "", "", "1902288.69 DR"],
        ],
        colWidths=[65, 210, 80, 65, 65, 70],
    )
    tbl.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 7.5)]))
    doc.build([
        Paragraph("The Bhuj Commercial Co-op. Bank Ltd.", styles["Heading4"]),
        Paragraph("IFSC Code : UTIB0BCCB01", styles["Normal"]),
        tbl,
    ])
    res1 = ConversionPipeline(db=AppDatabase(db_path=tmp_path / "bccb.db")).process_single_sync(bccb_pdf)
    assert res1.bank_code == "GENERIC"
    assert len(res1.transactions) == 2
    assert res1.validation_summary["valid_count"] == 2

    # 2. Junagadh Commercial Co-Operative (HDFC0CJCCBL)
    j_pdf = tmp_path / "Junagadh.pdf"
    doc2 = SimpleDocTemplate(str(j_pdf), pagesize=A4, leftMargin=20, rightMargin=20, topMargin=28, bottomMargin=28)
    tbl2 = Table(
        [
            ["Date", "Particulars", "Instruments", "Dr Amount", "Cr Amount", "Total Amount Dr/Cr"],
            ["2026-04-01", "BY TRF NEFT PAYTM", "0", "", "58019", "66781.11 CR"],
            ["2026-04-03", "TO TRF IMPS/OUT", "0", "800", "", "65981.11 CR"],
        ],
        colWidths=[65, 200, 60, 65, 65, 85],
    )
    tbl2.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 7.5)]))
    doc2.build([
        Paragraph("The Junagadh Commercial Co-Operative", styles["Heading4"]),
        Paragraph("IFSC: HDFC0CJCCBL", styles["Normal"]),
        tbl2,
    ])
    res2 = ConversionPipeline(db=AppDatabase(db_path=tmp_path / "j.db")).process_single_sync(j_pdf)
    assert res2.bank_code == "GENERIC"
    assert len(res2.transactions) == 2
    assert res2.transactions[0]["credit"] == 58019.0
    assert res2.transactions[1]["debit"] == 800.0
    assert res2.transactions[1]["balance"] == 65981.11


def test_bhuj_mercantile_and_icici_idfc_wrapped_cells(tmp_path: Path) -> None:
    """Verify Bhuj Mercantile (HDFC0CBMCBJ -> BHUJ_MCB), ICICI wrapped amounts/dates, and IDFC wrapped dates."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase

    # 1. Bhuj Mercantile Co-Op Bank
    bm_pdf = tmp_path / "BMCB.pdf"
    doc_bm = SimpleDocTemplate(str(bm_pdf), pagesize=A4, leftMargin=20, rightMargin=20, topMargin=28, bottomMargin=28)
    styles = getSampleStyleSheet()
    tbl_bm = Table(
        [
            ["Tran Date", "Value Date", "Narration", "Cheque No.", "Debit", "Credit", "Balance", "Tr.Br."],
            ["01/05/2026", "01/05/2026", "NEFT,BY-PINE LABS", "1543069", "", "189625.44", "", "001"],
            ["01/05/2026", "01/05/2026", "CASH RECEIVED-", "0", "", "1000000.00", "1213717.35 CR", "006"],
        ],
        colWidths=[58, 58, 150, 55, 55, 65, 75, 34],
    )
    tbl_bm.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 7.0)]))
    doc_bm.build([
        Paragraph("THE BHUJ MERCANTILE CO OP BANK LTD", styles["Heading4"]),
        Paragraph("IFSC:-HDFC0CBMCBJ", styles["Normal"]),
        tbl_bm,
    ])
    res_bm = ConversionPipeline(db=AppDatabase(db_path=tmp_path / "bm.db")).process_single_sync(bm_pdf)
    assert res_bm.bank_code == "BHUJ_MCB"
    assert len(res_bm.transactions) == 2
    assert res_bm.transactions[0]["branch_code"] == "001"
    assert res_bm.transactions[1]["balance"] == 1213717.35

    # 2. ICICI Bank Detailed Statement with wrapped dates & numbers
    icici_pdf = tmp_path / "ICICI_wrapped.pdf"
    doc_ic = SimpleDocTemplate(str(icici_pdf), pagesize=A4, leftMargin=15, rightMargin=15, topMargin=28, bottomMargin=28)
    tbl_ic = Table(
        [
            ["Sl No", "Tran Id", "Value Date", "Transaction Date", "Transaction Posted Date", "Cheque no / Ref No", "Transaction Remarks", "Withdra\nwal (Dr)", "Deposit (Cr)", "Balance"],
            ["1", "S8303\n2369", "01/May/2\n026", "01/May/2026", "01/05/2026 11:41 AM", "", "RTGS-HDFC", "-", "5,28,000.\n00", "94,66,305\n.92"],
            ["2", "S8304\n0221", "01/May/2\n026", "01/May/2026", "01/05/2026 11:41 AM", "", "RTGS/ICIC", "5,30,000.\n00", "-", "1,00,77,7\n23.92"],
        ],
        colWidths=[24, 38, 46, 54, 62, 42, 110, 56, 56, 62],
    )
    tbl_ic.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 6.5)]))
    doc_ic.build([
        Paragraph("ICICI Bank Detailed Statement - IFSC Code: ICIC0000102", styles["Heading4"]),
        tbl_ic,
    ])
    res_ic = ConversionPipeline(db=AppDatabase(db_path=tmp_path / "ic.db")).process_single_sync(icici_pdf)
    assert res_ic.bank_code == "ICICI"
    assert len(res_ic.transactions) == 2
    assert res_ic.transactions[0]["value_date"] == "01-05-2026"
    assert res_ic.transactions[0]["credit"] == 528000.0
    assert res_ic.transactions[0]["balance"] == 9466305.92
    assert res_ic.transactions[1]["debit"] == 530000.0
    assert res_ic.transactions[1]["balance"] == 10077723.92

    # 3. IDFC FIRST Bank Loan Statement with 27/07\n/2025 wrapped dates
    idfc_pdf = tmp_path / "IDFC_loan.pdf"
    doc_id = SimpleDocTemplate(str(idfc_pdf), pagesize=A4, leftMargin=20, rightMargin=20, topMargin=28, bottomMargin=28)
    tbl_id = Table(
        [
            ["DATE", "VALUE DATE", "PARTICULARS", "INCREASED BY", "DECREASED BY"],
            ["27/07\n/2025", "27/07\n/2025", "Amt Financed- Payable", "0", "122,856"],
            ["05/09\n/2025", "05/09\n/2025", "Due For Instalment 1", "4,336", "0"],
        ],
        colWidths=[65, 65, 220, 90, 90],
    )
    tbl_id.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 7.5)]))
    doc_id.build([
        Paragraph("IDFC FIRST Bank Limited - Account Statement", styles["Heading4"]),
        tbl_id,
    ])
    res_id = ConversionPipeline(db=AppDatabase(db_path=tmp_path / "idfc.db")).process_single_sync(idfc_pdf)
    assert res_id.bank_code == "GENERIC"
    assert len(res_id.transactions) == 2
    assert res_id.transactions[0]["transaction_date"] == "27-07-2025"
    assert res_id.transactions[0]["credit"] == 122856.0
    assert res_id.transactions[1]["transaction_date"] == "05-09-2025"
    assert res_id.transactions[1]["debit"] == 4336.0


def test_rajkot_dccb_statement_detection_extraction_and_excel(tmp_path: Path) -> None:
    """Verify Shri Rajkot District Co-Op. Bank Ltd. statement detects RAJKOT_DCCB, extracts all rows, and exports Excel."""
    from openpyxl import load_workbook
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
    from backend.pipeline import ConversionPipeline
    from database.database import AppDatabase
    from parsers.registry import list_registered_banks

    assert any(b["bank_code"] == "RAJKOT_DCCB" for b in list_registered_banks())

    pdf_path = tmp_path / "Rajkot_DCCB.pdf"
    doc = SimpleDocTemplate(str(pdf_path), pagesize=A4, leftMargin=20, rightMargin=20, topMargin=28, bottomMargin=28)
    styles = getSampleStyleSheet()
    body = styles["Normal"].clone("rdccb_body")
    body.fontSize = 7.5
    body.leading = 9.0

    tbl = Table(
        [
            ["Post Date", "Value Date", "Narration", "Cheque Details", "Debit", "Credit", "Balance"],
            ["04-11-2026", "04-11-2026", "CSH DEP:Deposit by CASH", "-", "", "5000.00", "5000.00Cr"],
            ["05-11-2026", "05-11-2026", "CHQ BK ISSUE CH", "-", "120.00", "", "4880.00Cr"],
            [
                "10-11-2026",
                "10-11-2026",
                Paragraph("WDL TFR:NEFT SHREE GANESH FUE<br/>GSCRJ26314582201 I:TRF TO<br/>INTERNAL ACCOUNT", body),
                "-",
                "1000.00",
                "",
                "3880.00Cr",
            ],
            [
                "11-11-2026",
                "11-11-2026",
                Paragraph("CSH DEP:Deposit by CASH<br/>AICPV8473C", body),
                "-",
                "",
                "480000.00",
                "483880.00Cr",
            ],
            ["11-11-2026", "11-11-2026", "NEFT CHRG", "-", "5.00", "", "483875.00Cr"],
        ],
        colWidths=[60, 60, 195, 55, 60, 60, 65],
    )
    tbl.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    doc.build(
        [
            Paragraph("Shri Rajkot District Co-Op. Bank Ltd.", styles["Heading4"]),
            Paragraph("Shri Rajkot Dist Coop Bank Ltd | IFSC code : GSCB0RJT005 | Branch Code : 00004", body),
            tbl,
            Paragraph("Open Bal Dr count 88 Cr count 14 Debits 4301330 Credits 4385000 Clo Bal 83670.00Cr", body),
            Paragraph("This is a computer-generated document. No signature is required.", body),
        ]
    )

    db = AppDatabase(db_path=tmp_path / "rajkot.db")
    pipeline = ConversionPipeline(db=db)
    res = pipeline.process_single_sync(pdf_path)
    assert res.bank_code == "RAJKOT_DCCB"
    assert res.bank_name == "Shri Rajkot District Co-Op. Bank Ltd."
    assert len(res.transactions) == 5
    assert res.transactions[0]["credit"] == 5000.0
    assert res.transactions[1]["debit"] == 120.0
    assert res.transactions[2]["narration"] == "WDL TFR:NEFT SHREE GANESH FUE GSCRJ26314582201 I:TRF TO INTERNAL ACCOUNT"
    assert res.transactions[2]["debit"] == 1000.0
    assert res.transactions[2]["balance"] == 3880.0
    assert res.validation_summary["valid_count"] == 5
    assert res.validation_summary["failed_count"] == 0

    exp = pipeline.export_job_to_excel(res.job_id)
    assert exp["ok"] is True
    wb = load_workbook(exp["output_path"])
    ws = wb["Transactions"]
    headers = [ws.cell(1, col).value for col in range(1, ws.max_column + 1)]
    assert headers == ["Post Date", "Value Date", "Narration", "Cheque Details", "Debit", "Credit", "Balance"]
    assert ws.max_row == 7  # 1 header + 5 txns + 1 TOTAL row
