"""Bank of Baroda statement parser."""

from __future__ import annotations

import re
from typing import List

from backend.models import Transaction
from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser


@register_parser("BOB")
class BOBParser(BaseBankParser):
    """Parser for Bank of Baroda statements (Tran Date, Value Date, Narration, Chq.No., Withdrawal, Deposit, Balance)."""

    BANK_CODE = "BOB"
    BANK_NAME = "Bank of Baroda"

    def _postprocess_transactions(self, txns: List[Transaction]) -> List[Transaction]:
        cleaned = super()._postprocess_transactions(txns)
        for txn in cleaned:
            if not txn.reference_number and txn.narration:
                m = re.search(r"\b(?:UPI|IMPS|NEFT|RTGS|BARB)[/: -](\d{8,16}|[A-Z0-9]{10,22})\b", txn.narration, re.I)
                if m:
                    txn.reference_number = m.group(1)
        return cleaned
