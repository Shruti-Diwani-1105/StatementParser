"""Multiline Narration Processor & Transaction Identifier Extractor."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

# Lines matching these patterns belong to page headers/footers/summaries, NOT transaction narrations
NON_NARRATION_PATTERNS: List[re.Pattern[str]] = [
    re.compile(r"^\s*page\s+\d+(?:\s+of\s+\d+)?\s*$", re.I),
    re.compile(r"^\s*(?:statement|account)\s+summary\b\s*$", re.I),
    re.compile(r"^\s*(?:opening|closing)\s+balance\b\s*[:\-]?\s*(?:(?:INR|Rs\.?|₹)\s*)?(?:[\d,.]+\s*(?:Cr|Dr)?\.?)?\s*$", re.I),
    re.compile(r"^\s*(?:total|grand\s+total)\b\s*[:\-]?\s*(?:(?:INR|Rs\.?|₹)\s*)?(?:[\d,.]+.*)?$", re.I),
    re.compile(r"^\s*(?:carried\s+forward|brought\s+forward|c/f|b/f)\b", re.I),
    re.compile(r"^\s*\*+\s*end\s+of\s+statement\s*\*+\s*$", re.I),
    re.compile(r"this\s+is\s+(?:a\s+)?computer[- ]generated\s+statement", re.I),
    re.compile(r"generated\s+on\s*[:\-]?\s*\d{1,2}[-/]\d{1,2}[-/]\d{2,4}", re.I),
    re.compile(r"statement\s+is\s+generated\s+on\b", re.I),
    re.compile(r"does\s+not\s+require\s+(?:any\s+)?signature", re.I),
    re.compile(r"we\s+advise\s+you\s+to\s+take\s+up\s+with\s+your\s+base\s+branch", re.I),
    re.compile(r"in\s+case\s+you\s+find\s+any\s+discrepancy", re.I),
    re.compile(r"containing\s+transactions\s+carried\s+out\s+in\s+normal", re.I),
    re.compile(r"maintained\s+in\s+the\s+bank\s+containing", re.I),
    re.compile(r"contents?\s+of\s+this\s+statement\b", re.I),
    re.compile(r"registered\s+office\b", re.I),
    re.compile(r"https?://\S+", re.I),
    re.compile(r"customer\s+account\s+ledger\s+report", re.I),
    re.compile(r"pages?\s+printed\.\s*end\s+of\s+report", re.I),
    re.compile(r"^grand\s+total\s*:", re.I),
    re.compile(r"^totals?\s*/\s*balance\s*:", re.I),
    re.compile(r"^total\s+debit\s*&\s*total\s+credit\b", re.I),
    re.compile(r"^page\s+total\s+(?:credit|debit)\s*:", re.I),
    re.compile(r"^statement\s*\(continued\)$", re.I),
    re.compile(r"^continue\s+on\s+next\s+page$", re.I),
    re.compile(r"\*{4,}.*end\s+of\s+report", re.I),
    re.compile(r"^\s*[-_=]{5,}\s*$"),
]

# Patterns to extract embedded reference / UTR / cheque numbers cleanly as strings
REF_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("utr", re.compile(r"\bUTR\s*(?:NO\.?|NUMBER|#|:|-)?\s*([A-Z0-9]{10,25})\b", re.I)),
    ("ref", re.compile(r"\bREF(?:ERENCE)?\s*(?:NO\.?|NUMBER|#|:|-)?\s*([A-Z0-9/-]{6,25})\b", re.I)),
    ("chq", re.compile(r"\b(?:CHQ|CHEQUE)\s*(?:NO\.?|NUMBER|#|:|-)?\s*(\d{5,12})\b", re.I)),
    ("upi_ref", re.compile(r"\bUPI[/\-](?:DR|CR|P2A|P2M)?[/\-]?(\d{9,16})\b", re.I)),
    ("upi_generic", re.compile(r"\bUPI/[A-Z]+/(\d{9,16})\b", re.I)),
    ("imps", re.compile(r"\bIMPS[/\-](?:P2A|P2P)?[/\-]?(\d{9,16})\b", re.I)),
    ("neft", re.compile(r"\bNEFT[/\-]([A-Z0-9]{10,22})\b", re.I)),
    ("rtgs", re.compile(r"\bRTGS[/\-]([A-Z0-9]{10,22})\b", re.I)),
]

# Date regexes indicating a new transaction row start
_MONTH_NAME_PAT = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|"
    r"Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
LEADING_DATE_RE = re.compile(
    rf"^\s*("
    rf"\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{2,4}}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?[-/.\s]+{_MONTH_NAME_PAT},?[-/.\s]+\d{{2,4}}"
    rf"|{_MONTH_NAME_PAT}\s*\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{2,4}}"
    rf"|\d{{4}}[-/.]\d{{1,2}}[-/.]\d{{1,2}}"
    rf")\b",
    re.I,
)

# Standalone numeric amount pattern to ensure stray amounts aren't swallowed into narration
STANDALONE_AMOUNT_RE = re.compile(
    r"^\s*(?:₹|INR|Rs\.?)?\s*-?\d{1,3}(?:,\d{2,3})*\.\d{2}\s*(?:Cr|Dr)?\s*$", re.I
)


def is_noise_or_footer_line(line: str) -> bool:
    """Return True if the line is a page footer, summary banner, or separator rather than narration."""
    stripped = line.strip()
    if not stripped:
        return True
    return any(pat.search(stripped) for pat in NON_NARRATION_PATTERNS)


def starts_with_transaction_date(line: str) -> bool:
    """Return True if the line begins with a valid transaction date token."""
    return bool(LEADING_DATE_RE.match(line))


def clean_single_line_narration(lines: List[str]) -> str:
    """
    Combine multiline narration fragments into a clean single-line string:
    - Preserves punctuation, UPI IDs, UTRs, cheque numbers, and reference numbers.
    - Collapses repeated whitespace and line breaks into single spaces.
    - Strips leading/trailing whitespace and drops footer noise or standalone monetary values.
    """
    kept_parts: List[str] = []
    for raw in lines:
        if not raw:
            continue
        # Handle embedded newlines inside a single cell/string
        for subline in str(raw).splitlines():
            part = subline.strip()
            if not part:
                continue
            if is_noise_or_footer_line(part):
                continue
            if STANDALONE_AMOUNT_RE.match(part):
                continue
            kept_parts.append(part)

    if not kept_parts:
        return ""

    # Join parts carefully: if a previous part ended with '-' or '/' without space (e.g. wrapped token),
    # check whether keeping direct join or space join is safer. Usually a single space preserves readability
    # without gluing separate words together, except hyphenated line-wraps like "UPI/PAYMENT/" + "12345"
    merged_tokens: List[str] = []
    for part in kept_parts:
        if merged_tokens:
            prev = merged_tokens[-1]
            last_tok = prev.split()[-1] if prev.split() else ""
            # Direct join when previous line ended with '/' or '-' (wrapped UPI/VPA/IDs)
            if (
                prev.endswith(("/", "-"))
                and " " not in part
                and re.match(r"^[A-Za-z0-9@._-]+$", part)
                and len(last_tok) > 4
            ):
                merged_tokens[-1] = prev + part
                continue
            # Direct join for lowercase mid-token wraps at the end of a slash/at-delimited ID (e.g. '.../Paym' + 'ent')
            if (
                ("/" in last_tok or "@" in last_tok)
                and " " not in part
                and re.fullmatch(r"[a-z0-9@._-]{1,16}", part)
            ):
                merged_tokens[-1] = prev + part
                continue
        merged_tokens.append(part)

    joined = " ".join(merged_tokens)
    # Collapse repeated spaces/tabs into a single space while preserving punctuation & identifiers
    normalized = re.sub(r"\s+", " ", joined).strip()
    return normalized


def extract_identifiers_from_narration(narration: str) -> Dict[str, str]:
    """
    Extract reference_number, utr_number, and cheque_number from a narration string
    while preserving exact printed string formatting (no numeric conversion).
    """
    found: Dict[str, str] = {}
    if not narration:
        return found

    for kind, pattern in REF_PATTERNS:
        match = pattern.search(narration)
        if not match:
            continue
        val = match.group(1).strip().strip(".,;:")
        if not val:
            continue
        if kind == "utr" and "utr_number" not in found:
            found["utr_number"] = val
            found.setdefault("reference_number", val)
        elif kind == "chq" and "cheque_number" not in found:
            found["cheque_number"] = val
            found.setdefault("reference_number", val)
        elif "reference_number" not in found:
            found["reference_number"] = val

    return found


def sanitize_reference_string(ref: Optional[str]) -> str:
    """
    Ensure reference numbers stay exact strings (never scientific notation or '0.0' or '-').
    """
    if ref is None:
        return ""
    s = str(ref).strip()
    if s in {"-", "--", "N/A", "NA", "nil", "None", "nan"}:
        return ""
    if "\n" in s or "\r" in s:
        parts = [p.strip() for p in s.splitlines() if p.strip()]
        if len(parts) > 1 and all(re.fullmatch(r"[A-Za-z0-9/_-]+", p) for p in parts):
            s = "".join(parts)
        else:
            s = " ".join(parts)
    # Strip trailing ".0" only if it came from accidental pandas float formatting
    if re.fullmatch(r"\d+\.0", s):
        s = s[:-2]
    return s
