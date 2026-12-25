"""AU Small Finance Bank statement parser."""

from __future__ import annotations

import re
from typing import List

from backend.models import Transaction
from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser


@register_parser("AU")
class AUParser(BaseBankParser):
    """Parser for AU Small Finance Bank statements (Date, Description, Chq./Ref. No., Value Date, Debit(INR), Credit(INR), Balance(INR))."""

    BANK_CODE = "AU"
    BANK_NAME = "AU Small Finance Bank"

    def _postprocess_transactions(self, txns: List[Transaction]) -> List[Transaction]:
        cleaned = super()._postprocess_transactions(txns)
        for txn in cleaned:
            if not txn.reference_number and txn.narration:
                m = re.search(r"\b(?:UPI|IMPS|NEFT|RTGS)[/: -](\d{9,18}|[A-Z0-9]{10,22})\b", txn.narration, re.I)
                if m:
                    txn.reference_number = m.group(1)
        return cleaned
