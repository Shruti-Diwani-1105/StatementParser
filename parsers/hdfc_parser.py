"""HDFC Bank statement parser."""

from __future__ import annotations

import re
from typing import List

from backend.models import Transaction
from backend.narration_processor import sanitize_reference_string
from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser

HDFC_SUMMARY_RE = re.compile(
    r"^(?:STATEMENT\s+SUMMARY|Opening\s+Balance|Dr\s+Count|Cr\s+Count|Debits|Credits|Closing\s+Bal)",
    re.I,
)


@register_parser("HDFC")
class HDFCParser(BaseBankParser):
    """Parser for HDFC Bank statements (Date, Narration, Chq./Ref.No., Value Dt, Withdrawal, Deposit, Closing Balance)."""

    BANK_CODE = "HDFC"
    BANK_NAME = "HDFC Bank"

    def _is_repeated_header_line(self, line_text: str) -> bool:
        if super()._is_repeated_header_line(line_text):
            return True
        if HDFC_SUMMARY_RE.match(line_text.strip()):
            return True
        return False

    def _postprocess_transactions(self, txns: List[Transaction]) -> List[Transaction]:
        cleaned = super()._postprocess_transactions(txns)
        for txn in cleaned:
            # HDFC Chq./Ref.No. often uses 16-digit zero-padded reference numbers like 0000432198765432
            if txn.reference_number:
                txn.reference_number = sanitize_reference_string(txn.reference_number)
            # Extract HDFC UPI / NEFT / IMPS reference if Chq./Ref.No. was empty
            if not txn.reference_number and txn.narration:
                m = re.search(r"\b(?:UPI|NEFT|IMPS|RTGS)[-/](\d{9,18}|[A-Z0-9]{10,22})\b", txn.narration, re.I)
                if m:
                    txn.reference_number = m.group(1)
        return cleaned
