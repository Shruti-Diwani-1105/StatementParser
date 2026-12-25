"""Axis Bank statement parser."""

from __future__ import annotations

import re
from typing import List

from backend.models import Transaction
from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser

AXIS_SKIP_RE = re.compile(r"^(?:OPENING\s+BALANCE|TRANSACTION\s+TOTAL|CLOSING\s+BALANCE)\b", re.I)


@register_parser("AXIS")
class AxisParser(BaseBankParser):
    """Parser for Axis Bank statements (Tran Date, Chq No, Particulars, Debit, Credit, Balance, Init. Br)."""

    BANK_CODE = "AXIS"
    BANK_NAME = "Axis Bank"

    def _is_repeated_header_line(self, line_text: str) -> bool:
        if super()._is_repeated_header_line(line_text):
            return True
        return bool(AXIS_SKIP_RE.match(line_text.strip()))

    def _postprocess_transactions(self, txns: List[Transaction]) -> List[Transaction]:
        cleaned = super()._postprocess_transactions(txns)
        for txn in cleaned:
            if not txn.reference_number and txn.narration:
                m = re.search(r"\b(?:UPI|IMPS|NEFT|RTGS)/P2[AM]/(\d{9,16})\b", txn.narration, re.I)
                if m:
                    txn.reference_number = m.group(1)
        return cleaned
