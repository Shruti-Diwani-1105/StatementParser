"""Indian Bank statement parser."""

from __future__ import annotations

from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser


@register_parser("INDIAN")
class IndianBankParser(BaseBankParser):
    """Parser for Indian Bank statements (Txn Date, Value Date, Description, Ref No, Debit, Credit, Balance)."""

    BANK_CODE = "INDIAN"
    BANK_NAME = "Indian Bank"
