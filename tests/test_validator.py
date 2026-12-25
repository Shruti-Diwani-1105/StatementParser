"""Tests for Transaction Validation Engine."""

from backend.models import Transaction
from backend.transaction_validator import TransactionValidator


def test_validator_flags_balance_mismatch_and_keeps_rows() -> None:
    txns = [
        Transaction(
            id="t1",
            row_index=1,
            page_num=1,
            transaction_date="01-12-2026",
            narration="OPENING DEPOSIT",
            reference_number="1001",
            credit=5000.0,
            balance=5000.0,
        ),
        Transaction(
            id="t2",
            row_index=2,
            page_num=1,
            transaction_date="02-12-2026",
            narration="UPI PAYMENT",
            reference_number="1002",
            debit=500.0,
            balance=4500.0,
        ),
        Transaction(
            id="t3",
            row_index=3,
            page_num=1,
            transaction_date="03-12-2026",
            narration="CORRUPT BALANCE ROW",
            reference_number="1003",
            debit=100.0,
            balance=9999.0,  # Intentional mismatch
        ),
    ]

    validated, summary = TransactionValidator().validate(txns)
    # Never delete suspicious transactions
    assert len(validated) == 3
    assert summary.valid_count == 2
    assert summary.review_count == 1
    assert validated[2]["validation_status"] == "review"
    assert any("Balance mismatch" in f for f in validated[2]["validation_flags"])
