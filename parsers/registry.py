"""Extensible registry mapping bank codes to parser implementations."""

from __future__ import annotations

from typing import Dict, List, Type

from parsers.base_parser import BaseBankParser

_PARSER_REGISTRY: Dict[str, Type[BaseBankParser]] = {}


def register_parser(bank_code: str):
    """Decorator to register a bank parser class under its uppercase bank_code."""

    def decorator(cls: Type[BaseBankParser]) -> Type[BaseBankParser]:
        _PARSER_REGISTRY[bank_code.upper()] = cls
        return cls

    return decorator


def _ensure_builtin_parsers_loaded() -> None:
    if _PARSER_REGISTRY:
        return
    # Import all built-in parser modules so decorators register them
    from parsers import (  # noqa: F401
        au_parser,
        axis_parser,
        bandhan_parser,
        bob_parser,
        boi_parser,
        cbi_parser,
        generic_parser,
        hdfc_parser,
        icici_parser,
        indian_parser,
        kotak_parser,
        pnb_parser,
        sbi_parser,
        union_parser,
        yes_parser,
    )

    # Dynamically register any additional banks declared in config/bank_config.json
    try:
        from config.settings import load_bank_config

        banks_cfg = load_bank_config().get("banks", {})
        for code, meta in banks_cfg.items():
            upper_code = code.upper()
            if upper_code not in _PARSER_REGISTRY:
                cls = type(
                    f"{upper_code.title()}ConfigParser",
                    (BaseBankParser,),
                    {
                        "BANK_CODE": upper_code,
                        "BANK_NAME": str(meta.get("display_name") or upper_code),
                    },
                )
                _PARSER_REGISTRY[upper_code] = cls
    except Exception:
        pass


def get_parser(bank_code: str) -> BaseBankParser:
    """Return an instantiated parser for the requested bank code (defaults to GenericParser)."""
    _ensure_builtin_parsers_loaded()
    code = (bank_code or "GENERIC").upper()
    cls = _PARSER_REGISTRY.get(code) or _PARSER_REGISTRY.get("GENERIC") or BaseBankParser
    return cls()


def list_registered_banks() -> List[Dict[str, str]]:
    """Return list of all registered supported bank codes and display names (excluding internal Generic fallback)."""
    _ensure_builtin_parsers_loaded()
    return [
        {"bank_code": code, "bank_name": cls.BANK_NAME}
        for code, cls in sorted(_PARSER_REGISTRY.items())
        if code != "GENERIC"
    ]
