"""Union Bank of India statement parser."""

from __future__ import annotations

import re
from typing import List

from backend.models import Transaction
from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser


@register_parser("UNION")
class UnionBankParser(BaseBankParser):
    """Parser for Union Bank of India statements (Date, Particulars, Chq.No, Tran Id, Withdrawals, Deposits, Balance)."""

    BANK_CODE = "UNION"
    BANK_NAME = "Union Bank of India"

    def _postprocess_transactions(self, txns: List[Transaction]) -> List[Transaction]:
        cleaned = super()._postprocess_transactions(txns)
        for txn in cleaned:
            if not txn.reference_number and txn.transaction_id:
                txn.reference_number = txn.transaction_id
        return cleaned
