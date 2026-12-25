"""Generic fallback parser for unrecognized or custom bank statement layouts."""

from __future__ import annotations

from parsers.base_parser import BaseBankParser
from parsers.registry import register_parser


@register_parser("GENERIC")
class GenericParser(BaseBankParser):
    """Adaptive parser combining coordinate, table, and regex extraction for unknown bank statements."""

    BANK_CODE = "GENERIC"
    BANK_NAME = "Unknown / Generic Bank"
