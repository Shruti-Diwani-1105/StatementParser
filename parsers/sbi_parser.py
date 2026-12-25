"""State Bank of India (SBI) statement parser."""

from __future__ import annotations

import re
from typing import List

from backend.models import Transaction
from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser


@register_parser("SBI")
class SBIParser(BaseBankParser):
    """Parser for State Bank of India statements (Txn Date, Value Date, Description, Ref/Cheque No., Branch Code, Debit, Credit, Balance)."""

    BANK_CODE = "SBI"
    BANK_NAME = "State Bank of India (SBI)"

    def _postprocess_transactions(self, txns: List[Transaction]) -> List[Transaction]:
        cleaned = super()._postprocess_transactions(txns)
        for txn in cleaned:
            # SBI descriptions often include trailing or inline 5-digit branch code if column merged
            if not txn.branch_code and txn.narration:
                m = re.search(r"\bBranch\s*Code\s*[:\-]?\s*(\d{4,6})\b", txn.narration, re.I)
                if m:
                    txn.branch_code = m.group(1)
            # Extract SBI TRANSFER / UPI / INB references
            if not txn.reference_number and txn.narration:
                m = re.search(r"\b(?:TRANSFER|UPI/DR|UPI/CR|INB|IMPS|NEFT)[/-](\d{8,16}|[A-Z0-9]{10,20})\b", txn.narration, re.I)
                if m:
                    txn.reference_number = m.group(1)
        return cleaned
