"""ICICI Bank statement parser."""

from __future__ import annotations

import re
from typing import List

from backend.models import Transaction
from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser


@register_parser("ICICI")
class ICICIParser(BaseBankParser):
    """Parser for ICICI Bank statements (S No., Value Date, Transaction Date, Cheque Number, Transaction Remarks, Withdrawal, Deposit, Balance)."""

    BANK_CODE = "ICICI"
    BANK_NAME = "ICICI Bank"

    def _postprocess_transactions(self, txns: List[Transaction]) -> List[Transaction]:
        cleaned = super()._postprocess_transactions(txns)
        for txn in cleaned:
            # ICICI remarks frequently embed BIL/INFT/MMT/UPI reference IDs
            if not txn.reference_number and txn.narration:
                m = re.search(r"\b(?:BIL|INFT|MMT|UPI|NEFT|RTGS)/([A-Z0-9]{8,20})\b", txn.narration, re.I)
                if m:
                    txn.reference_number = m.group(1)
        return cleaned
