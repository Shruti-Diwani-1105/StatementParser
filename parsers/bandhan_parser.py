"""Bandhan Bank statement parser."""

from __future__ import annotations

from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser


@register_parser("BANDHAN")
class BandhanBankParser(BaseBankParser):
    """Parser for Bandhan Bank statements (Transaction Date, Value Date, Description, Cheque/Ref No, Debit, Credit, Balance)."""

    BANK_CODE = "BANDHAN"
    BANK_NAME = "Bandhan Bank"
