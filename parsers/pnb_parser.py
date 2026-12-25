"""Punjab National Bank (PNB) statement parser."""

from __future__ import annotations

import re
from typing import List

from backend.models import Transaction
from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser


@register_parser("PNB")
class PNBParser(BaseBankParser):
    """Parser for Punjab National Bank statements (Date, Narration, Cheque/Reference No., Debit, Credit, Balance)."""

    BANK_CODE = "PNB"
    BANK_NAME = "Punjab National Bank (PNB)"

    def _postprocess_transactions(self, txns: List[Transaction]) -> List[Transaction]:
        cleaned = super()._postprocess_transactions(txns)
        for txn in cleaned:
            # PNB balances sometimes carry Cr/Dr suffix; keep sign/type consistent
            if txn.balance_type == "DR" and txn.balance is not None and txn.balance > 0:
                txn.balance = -txn.balance
            if not txn.reference_number and txn.narration:
                m = re.search(r"\b(?:UPI|IMPS|NEFT|RTGS|MB|IB)[/: -](\d{8,16}|[A-Z0-9]{10,22})\b", txn.narration, re.I)
                if m:
                    txn.reference_number = m.group(1)
        return cleaned
