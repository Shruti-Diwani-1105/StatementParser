"""Central Bank of India statement parser."""

from __future__ import annotations

from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser


@register_parser("CBI")
class CBIParser(BaseBankParser):
    """Parser for Central Bank of India statements (Post Date, Value Date, Details, Chq.No, Debit, Credit, Balance)."""

    BANK_CODE = "CBI"
    BANK_NAME = "Central Bank of India"
