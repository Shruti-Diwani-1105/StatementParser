"""Tests for Automatic Bank Detection Engine."""

from backend.bank_detector import BankDetector


def test_detect_major_indian_banks() -> None:
    detector = BankDetector()

    cases = [
        ("HDFC BANK LIMITED IFSC: HDFC0001234 Chq./Ref.No. Withdrawal Amt. Closing Balance", "HDFC"),
        ("STATE BANK OF INDIA SBIN0000691 Txn Date Ref No./Cheque No. Branch Code", "SBI"),
        ("PUNJAB NATIONAL BANK IFSC PUNB0123400 Withdrawal(Dr) Deposit(Cr)", "PNB"),
        ("ICICI BANK LIMITED ICIC0000104 Transaction Remarks Withdrawal Amount (INR)", "ICICI"),
        ("AXIS BANK LTD UTIB0000201 Tran Date Particulars Init. Br", "AXIS"),
        ("BANK OF BARODA BARB0MUMBAI Tran Date Chq.No.", "BOB"),
        ("AU SMALL FINANCE BANK AUBL0002101 Chq./Ref. No. Debit(INR) Credit(INR)", "AU"),
        ("KOTAK MAHINDRA BANK KKBK0000901 Withdrawal (Dr) Deposit (Cr)", "KOTAK"),
        ("UNION BANK OF INDIA UBIN0531234 Tran Id Withdrawals Deposits", "UNION"),
        ("YES BANK LIMITED YESB0000456 Running Balance Reference No", "YES"),
        ("BANK OF INDIA BKID0001100 STARCONNECT Chq.No.", "BOI"),
        ("INDIAN BANK IDIB000M123 Txn Date Ref No", "INDIAN"),
        ("CENTRAL BANK OF INDIA CBIN0281234 Post Date Details", "CBI"),
        ("BANDHAN BANK BDBL0001234 Cheque/Ref No", "BANDHAN"),
        ("BARODA GUJARAT GRAMIN BANK IFSC: BARB0BGGB01 Tran Date Particulars", "BGGB"),
        ("THE BHUJ MERCANTILE CO-OP BANK LTD IFSC: HDFC0CBMCBJ Date Debit Credit", "BHUJ_MCB"),
    ]

    for sample_text, expected_code in cases:
        res = detector.detect_from_text(sample_text)
        assert res.bank_code == expected_code, f"Expected {expected_code}, got {res.bank_code}"
        assert res.confidence >= 0.45

    from parsers.registry import list_registered_banks

    listed = list_registered_banks()
    assert len(listed) == 17
    codes = {b["bank_code"] for b in listed}
    assert "RAJKOT_DCCB" in codes
    assert "GENERIC" not in codes


def test_unknown_bank_falls_back_to_generic() -> None:
    detector = BankDetector()
    res = detector.detect_from_text("ACME COOPERATIVE CREDIT UNION STATEMENT Date Description Debit Credit Balance")
    assert res.bank_code == "GENERIC"


def test_beneficiary_ifsc_and_generic_headers_never_misidentify_bank() -> None:
    """
    Verify unknown cooperative/regional bank statements containing generic columns
    (Tran Date, Particulars, Chq./Ref.No., Withdrawal(Dr), Deposit(Cr), Closing Balance)
    and NEFT/RTGS narrations mentioning HDFC/Axis IFSCs fall back to GENERIC rather than
    being mislabeled as HDFC, Axis, or PNB.
    """
    detector = BankDetector()
    sample = "\n".join(
        [
            "XYZ SAHAKARI CO-OPERATIVE BANK LTD",
            "Account No: 1234567890",
            "Tran Date | Particulars | Chq./Ref.No. | Withdrawal(Dr) | Deposit(Cr) | Closing Balance",
            "01-07-2026 | NEFT/UTIB0000204/AXIS BANK CLIENT | 101 | | 50,000.00 | 50,000.00",
            "02-07-2026 | RTGS/HDFC0000204/HDFC BANK VENDOR | 102 | 10,000.00 | | 40,000.00",
            "03-07-2026 | IMPS/PUNB0123400/SUPPLIER | 103 | 5,000.00 | | 35,000.00",
        ]
    )
    res = detector.detect_from_text(sample)
    assert res.bank_code == "GENERIC"
