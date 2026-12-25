"""Tests for Excel Generator verifying formatting, text ref numbers, templates, and column removal."""

from pathlib import Path

from openpyxl import load_workbook

from backend.excel_generator import ExcelGenerator


def test_excel_generation_preserves_long_reference_as_text(tmp_path: Path) -> None:
    txns = [
        {
            "transaction_date": "01-12-2026",
            "value_date": "01-12-2026",
            "narration": "UPI/PAYMENT/123456789 JOHN DOE/ICICI BANK REF NO 987654321",
            "reference_number": "00004455667788991122",
            "branch_code": "00691",
            "debit": 500.0,
            "credit": None,
            "balance": 4500.0,
            "validation_status": "valid",
        }
    ]
    out_file = tmp_path / "hdfc_out.xlsx"
    ExcelGenerator().generate(
        transactions=txns,
        output_path=out_file,
        bank_code="HDFC",
        bank_name="HDFC Bank",
        template_mode="bank_specific",
        excluded_columns=["value_date"],
    )

    assert out_file.exists()
    wb = load_workbook(out_file)
    assert "Transactions" in wb.sheetnames
    assert "Summary" in wb.sheetnames

    ws = wb["Transactions"]
    headers = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
    assert "Value Dt" not in headers
    assert headers == ["Date", "Narration", "Chq./Ref.No.", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"]
    for c in range(1, ws.max_column + 1):
        assert ws.cell(row=1, column=c).alignment.horizontal == "left"

    ref_cell = ws.cell(row=2, column=3)
    assert ref_cell.value == "00004455667788991122"
    assert ref_cell.data_type == "s"
    assert ref_cell.number_format == "General"
    assert ws.cell(row=2, column=1).number_format == "General"
    assert ws.cell(row=2, column=2).number_format == "General"
    assert not ws.cell(row=2, column=2).alignment.wrap_text
    assert ws.cell(row=2, column=4).value == 500.0
    assert ws.cell(row=2, column=4).number_format == "0.00"
    assert ws.cell(row=2, column=5).value is None
    assert ws.cell(row=2, column=5).number_format == "0.00"
    assert ws.cell(row=2, column=6).value == 4500.0
    assert ws.cell(row=2, column=6).number_format == "0.00"
    assert ws.freeze_panes == "A2"


def test_excel_narration_always_single_line_no_wrap(tmp_path: Path) -> None:
    txns = [
        {
            "transaction_date": "02-04-2025",
            "value_date": "01-04-2025",
            "narration": "UPI/765057159248/08:36:37/UPI/BBPSBP@ybl/Paym\nent\r\nEXTRA LINE",
            "reference_number": "765057159248",
            "branch_code": "",
            "debit": 823.5,
            "credit": None,
            "balance": 9000.0,
            "validation_status": "valid",
        }
    ]
    out_file = tmp_path / "bob_out.xlsx"
    ExcelGenerator().generate(
        transactions=txns,
        output_path=out_file,
        bank_code="BOB",
        bank_name="Bank of Baroda",
        template_mode="bank_specific",
    )

    wb = load_workbook(out_file)
    ws = wb["Transactions"]
    narr_cell = ws.cell(row=2, column=3)
    assert "\n" not in str(narr_cell.value)
    assert "\r" not in str(narr_cell.value)
    assert narr_cell.value == "UPI/765057159248/08:36:37/UPI/BBPSBP@ybl/Paym ent EXTRA LINE"
    assert not narr_cell.alignment.wrap_text
