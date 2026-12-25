"""Bank of India statement parser."""

from __future__ import annotations

from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser


@register_parser("BOI")
class BOIParser(BaseBankParser):
    """Parser for Bank of India statements (Txn Date, Particulars, Chq.No., Debit, Credit, Balance)."""

    BANK_CODE = "BOI"
    BANK_NAME = "Bank of India"
