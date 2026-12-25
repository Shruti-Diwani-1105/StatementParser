"""Modular bank-specific statement parsers."""

from parsers.registry import get_parser, list_registered_banks, register_parser

__all__ = ["get_parser", "list_registered_banks", "register_parser"]
