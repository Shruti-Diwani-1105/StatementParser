"""Synthetic PDF bank statement generator for automated unit and integration tests."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.lib.pdfencrypt import StandardEncryption


def _load_pil_font(size: int = 24) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in (
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ):
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def build_hdfc_digital_pdf(
    dest: Path,
    multipage: bool = False,
    password: Optional[str] = None,
) -> Path:
    """Create a realistic digital HDFC Bank statement PDF with multiline narrations."""
    enc = StandardEncryption(userPassword=password, ownerPassword=password or "owner") if password else None
    c = canvas.Canvas(str(dest), pagesize=A4, encrypt=enc)
    w, h = A4

    def draw_header(page_no: int) -> float:
        c.setFont("Helvetica-Bold", 14)
        c.drawString(36, h - 42, "HDFC BANK LIMITED")
        c.setFont("Helvetica", 9)
        c.drawString(36, h - 58, "Account No: 50100234889912  |  IFSC: HDFC0001234  |  Statement Period: 01-12-2026 to 15-12-2026")
        c.drawRightString(w - 36, h - 58, f"Page {page_no}")

        y_hdr = h - 88
        c.setFillColor(colors.HexColor("#1E3A5F"))
        c.rect(32, y_hdr - 5, w - 64, 18, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(36, y_hdr, "Date")
        c.drawString(96, y_hdr, "Narration")
        c.drawString(270, y_hdr, "Chq./Ref.No.")
        c.drawString(355, y_hdr, "Value Dt")
        c.drawRightString(462, y_hdr, "Withdrawal Amt.")
        c.drawRightString(520, y_hdr, "Deposit Amt.")
        c.drawRightString(578, y_hdr, "Closing Balance")
        c.setFillColor(colors.black)
        return y_hdr - 22

    rows_page1 = [
        ("01-12-2026", ["UPI/PAYMENT/123456789", "JOHN DOE/ICICI BANK", "REF NO 987654321"], "987654321", "01-12-2026", "500.00", "", "4,500.00"),
        ("03-12-2026", ["NEFT CR-SBIN0004321-ACME CORP", "SALARY DECEMBER 2026"], "0000445566778899", "03-12-2026", "", "50,000.00", "54,500.00"),
        ("05-12-2026", ["POS 411122XXXXXX3344", "AMAZON INDIA MARKETPLACE"], "0000881122334455", "05-12-2026", "1,250.50", "", "53,249.50"),
    ]
    rows_page2 = [
        ("08-12-2026", ["IMPS-991122334455-RENT", "LANDLORD APARTMENT"], "991122334455", "08-12-2026", "15,000.00", "", "38,249.50"),
        ("10-12-2026", ["INTEREST CREDIT Q4"], "INT20261210", "10-12-2026", "", "320.25", "38,569.75"),
    ]

    def draw_rows(rows: List[Tuple], start_y: float) -> None:
        y = start_y
        c.setFont("Helvetica", 8.2)
        for dt, narr_lines, ref, vdt, wdr, dep, bal in rows:
            c.drawString(36, y, dt)
            c.drawString(96, y, narr_lines[0])
            c.drawString(270, y, ref)
            c.drawString(355, y, vdt)
            if wdr:
                c.drawRightString(462, y, wdr)
            if dep:
                c.drawRightString(520, y, dep)
            c.drawRightString(578, y, bal)
            for cont in narr_lines[1:]:
                y -= 12
                c.drawString(96, y, cont)
            y -= 18

    y1 = draw_header(1)
    draw_rows(rows_page1, y1)

    if multipage:
        c.showPage()
        y2 = draw_header(2)
        draw_rows(rows_page2, y2)

    c.save()
    return dest


def build_sbi_digital_pdf(dest: Path) -> Path:
    """Create a synthetic State Bank of India statement PDF."""
    c = canvas.Canvas(str(dest), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 13)
    c.drawString(36, h - 42, "STATE BANK OF INDIA")
    c.setFont("Helvetica", 9)
    c.drawString(36, h - 58, "Account No: 30987654321  |  IFSC: SBIN0000691")

    y = h - 88
    c.setFont("Helvetica-Bold", 8)
    c.drawString(34, y, "Txn Date")
    c.drawString(90, y, "Value Date")
    c.drawString(150, y, "Description")
    c.drawString(310, y, "Ref No./Cheque No.")
    c.drawString(395, y, "Branch Code")
    c.drawRightString(465, y, "Debit")
    c.drawRightString(518, y, "Credit")
    c.drawRightString(574, y, "Balance")

    rows = [
        ("01-12-2026", "01-12-2026", ["TO TRANSFER-UPI/DR/432198765432/", "GROCERY MART"], "432198765432", "00691", "1,200.00", "", "18,800.00"),
        ("04-12-2026", "04-12-2026", ["BY TRANSFER-NEFT*HDFC0001234*", "CLIENT INVOICE 104"], "NEFT88776655", "00691", "", "10,000.00", "28,800.00"),
    ]
    y -= 20
    c.setFont("Helvetica", 8)
    for dt, vdt, narr_lines, ref, br, dr, cr, bal in rows:
        c.drawString(34, y, dt)
        c.drawString(90, y, vdt)
        c.drawString(150, y, narr_lines[0])
        c.drawString(310, y, ref)
        c.drawString(395, y, br)
        if dr:
            c.drawRightString(465, y, dr)
        if cr:
            c.drawRightString(518, y, cr)
        c.drawRightString(574, y, bal)
        for cont in narr_lines[1:]:
            y -= 12
            c.drawString(150, y, cont)
        y -= 18

    c.save()
    return dest


def build_pnb_digital_pdf(dest: Path) -> Path:
    """Create a synthetic Punjab National Bank statement PDF."""
    c = canvas.Canvas(str(dest), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 13)
    c.drawString(36, h - 42, "PUNJAB NATIONAL BANK")
    c.setFont("Helvetica", 9)
    c.drawString(36, h - 58, "IFSC: PUNB0123400  |  A/c No: 0123000100998877")

    y = h - 88
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(34, y, "Date")
    c.drawString(105, y, "Narration")
    c.drawString(305, y, "Cheque/Reference No.")
    c.drawRightString(445, y, "Withdrawal(Dr)")
    c.drawRightString(515, y, "Deposit(Cr)")
    c.drawRightString(576, y, "Balance")

    rows = [
        ("02-12-2026", ["IMPS/P2A/776655443322/", "ELECTRICITY BILL"], "776655443322", "2,400.00", "", "17,600.00 Cr"),
        ("06-12-2026", ["BY CASH DEPOSIT BRANCH"], "001122", "", "5,000.00", "22,600.00 Cr"),
    ]
    y -= 20
    c.setFont("Helvetica", 8.2)
    for dt, narr_lines, ref, dr, cr, bal in rows:
        c.drawString(34, y, dt)
        c.drawString(105, y, narr_lines[0])
        c.drawString(305, y, ref)
        if dr:
            c.drawRightString(445, y, dr)
        if cr:
            c.drawRightString(515, y, cr)
        c.drawRightString(576, y, bal)
        for cont in narr_lines[1:]:
            y -= 12
            c.drawString(105, y, cont)
        y -= 18
    c.save()
    return dest


def build_au_digital_pdf(dest: Path) -> Path:
    """Create a synthetic AU Small Finance Bank statement PDF."""
    c = canvas.Canvas(str(dest), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 13)
    c.drawString(36, h - 42, "AU SMALL FINANCE BANK")
    c.setFont("Helvetica", 9)
    c.drawString(36, h - 58, "IFSC: AUBL0002101  |  Account Number: 21012233445566")

    y = h - 88
    c.setFont("Helvetica-Bold", 8.2)
    c.drawString(34, y, "Date")
    c.drawString(98, y, "Description")
    c.drawString(285, y, "Chq./Ref. No.")
    c.drawString(365, y, "Value Date")
    c.drawRightString(452, y, "Debit(INR)")
    c.drawRightString(515, y, "Credit(INR)")
    c.drawRightString(576, y, "Balance(INR)")

    y -= 20
    c.setFont("Helvetica", 8)
    c.drawString(34, y, "03-12-2026")
    c.drawString(98, y, "UPI/DR/554433221100/CAFE COFFEE")
    c.drawString(285, y, "554433221100")
    c.drawString(365, y, "03-12-2026")
    c.drawRightString(452, y, "350.00")
    c.drawRightString(576, y, "9,650.00")
    c.save()
    return dest


def build_icici_digital_pdf(dest: Path) -> Path:
    """Create a synthetic ICICI Bank statement PDF with Value Date before Transaction Date."""
    c = canvas.Canvas(str(dest), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 13)
    c.drawString(36, h - 42, "ICICI BANK LIMITED")
    c.setFont("Helvetica", 9)
    c.drawString(36, h - 58, "IFSC: ICIC0000104  |  Account No: 010401008899")

    y = h - 88
    c.setFont("Helvetica-Bold", 7.5)
    c.drawString(24, y, "S No.")
    c.drawString(52, y, "Value Date")
    c.drawString(108, y, "Transaction Date")
    c.drawString(182, y, "Cheque Number")
    c.drawString(252, y, "Transaction Remarks")
    c.drawRightString(468, y, "Withdrawal Amount (INR)")
    c.drawRightString(542, y, "Deposit Amount (INR)")
    c.drawRightString(586, y, "Balance")

    y -= 20
    c.setFont("Helvetica", 7.8)
    c.drawString(24, y, "1")
    c.drawString(52, y, "04-12-2026")
    c.drawString(108, y, "04-12-2026")
    c.drawString(182, y, "445566")
    c.drawString(252, y, "BIL/INFT/8899001122/BROADBAND")
    c.drawRightString(468, y, "999.00")
    c.drawRightString(586, y, "24,001.00")
    c.save()
    return dest


def _render_scanned_statement_image(img_path: Path) -> Path:
    """Render a crisp rasterized bank statement image for OCR & scanned-PDF tests."""
    img = Image.new("RGB", (1654, 2339), "white")
    draw = ImageDraw.Draw(img)
    font_hdr = _load_pil_font(34)
    font_body = _load_pil_font(23)

    draw.text((80, 90), "HDFC BANK LIMITED", fill="black", font=font_hdr)
    draw.text((80, 145), "Account No: 50100234889912   IFSC: HDFC0001234", fill="black", font=font_body)
    draw.line((70, 200, 1580, 200), fill="black", width=3)

    draw.text((80, 220), "Date", fill="black", font=font_body)
    draw.text((260, 220), "Narration", fill="black", font=font_body)
    draw.text((820, 220), "Chq./Ref.No.", fill="black", font=font_body)
    draw.text((1080, 220), "Withdrawal", fill="black", font=font_body)
    draw.text((1280, 220), "Deposit", fill="black", font=font_body)
    draw.text((1440, 220), "Balance", fill="black", font=font_body)
    draw.line((70, 260, 1580, 260), fill="black", width=2)

    draw.text((80, 290), "01-12-2026", fill="black", font=font_body)
    draw.text((260, 290), "UPI/PAYMENT/123456789", fill="black", font=font_body)
    draw.text((820, 290), "987654321", fill="black", font=font_body)
    draw.text((1080, 290), "500.00", fill="black", font=font_body)
    draw.text((1440, 290), "4500.00", fill="black", font=font_body)
    draw.text((260, 330), "JOHN DOE/ICICI BANK", fill="black", font=font_body)

    draw.text((80, 390), "03-12-2026", fill="black", font=font_body)
    draw.text((260, 390), "NEFT CREDIT ACME CORP", fill="black", font=font_body)
    draw.text((820, 390), "778899001", fill="black", font=font_body)
    draw.text((1280, 390), "2500.00", fill="black", font=font_body)
    draw.text((1440, 390), "7000.00", fill="black", font=font_body)

    img.save(str(img_path))
    return img_path


def build_scanned_hdfc_pdf(dest: Path, tmp_dir: Path) -> Path:
    """Create an image-only (scanned) HDFC statement PDF with zero selectable text."""
    img_path = _render_scanned_statement_image(tmp_dir / "scanned_hdfc.png")
    c = canvas.Canvas(str(dest), pagesize=A4)
    w, h = A4
    c.drawImage(ImageReader(str(img_path)), 0, 0, width=w, height=h)
    c.save()
    return dest


def build_hybrid_pdf(dest: Path, tmp_dir: Path) -> Path:
    """Create a 2-page hybrid PDF: Page 1 digital HDFC text, Page 2 scanned image."""
    img_path = _render_scanned_statement_image(tmp_dir / "hybrid_p2.png")
    c = canvas.Canvas(str(dest), pagesize=A4)
    w, h = A4

    # Page 1: Digital
    c.setFont("Helvetica-Bold", 14)
    c.drawString(36, h - 42, "HDFC BANK LIMITED")
    c.setFont("Helvetica", 9)
    c.drawString(36, h - 58, "IFSC: HDFC0001234  |  Page 1 (Digital)")
    y = h - 90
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
    c.drawString(110, y, "DIGITAL ROW ONE")
    c.drawString(320, y, "111222333")
    c.drawRightString(450, y, "100.00")
    c.drawRightString(574, y, "4,900.00")

    # Page 2: Scanned image
    c.showPage()
    c.drawImage(ImageReader(str(img_path)), 0, 0, width=w, height=h)
    c.save()
    return dest
