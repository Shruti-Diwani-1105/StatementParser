"""Yes Bank statement parser."""

from __future__ import annotations

from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser


@register_parser("YES")
class YesBankParser(BaseBankParser):
    """Parser for Yes Bank statements (Txn Date, Value Date, Description, Reference No, Withdrawals, Deposits, Running Balance)."""

    BANK_CODE = "YES"
    BANK_NAME = "Yes Bank"
