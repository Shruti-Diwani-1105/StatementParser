"""Base bank statement parser providing shared coordinate, table, and regex extraction."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from backend.models import (
    ColumnBoundary,
    PageContent,
    PDFDocumentAnalysis,
    StructureDetectionResult,
    TextLine,
    TextWord,
    Transaction,
)
from backend.narration_processor import (
    clean_single_line_narration,
    extract_identifiers_from_narration,
    is_noise_or_footer_line,
    sanitize_reference_string,
    starts_with_transaction_date,
)

DATE_FORMATS = [
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d.%m.%Y",
    "%d-%m-%y",
    "%d/%m/%y",
    "%d.%m.%y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%d/%b/%Y",
    "%d/%b/%y",
    "%d.%b.%Y",
    "%d.%b.%y",
    "%d %b %Y",
    "%d %b %y",
    "%d %b, %Y",
    "%d %b, %y",
    "%d-%B-%Y",
    "%d-%B-%y",
    "%d/%B/%Y",
    "%d %B %Y",
    "%d %B, %Y",
    "%b %d, %Y",
    "%b %d, %y",
    "%b %d %Y",
    "%b %d %y",
    "%B %d, %Y",
    "%B %d, %y",
    "%B %d %Y",
    "%d%b%Y",
    "%d%b%y",
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y.%m.%d",
]

_MONTH_NAME_PAT = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|"
    r"Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)

DATE_MATCH_RE = re.compile(
    rf"^(?:"
    rf"\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{2,4}}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?[-/.\s]*{_MONTH_NAME_PAT},?[-/.\s]*\d{{2,4}}"
    rf"|{_MONTH_NAME_PAT}\s*\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{2,4}}"
    rf"|\d{{4}}[-/.]\d{{1,2}}[-/.]\d{{1,2}}"
    rf")$",
    re.I,
)
INLINE_DATE_RE = re.compile(
    rf"\b("
    rf"\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{2,4}}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?[-/.\s]*{_MONTH_NAME_PAT},?[-/.\s]*\d{{2,4}}"
    rf"|{_MONTH_NAME_PAT}\s*\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{2,4}}"
    rf"|\d{{4}}[-/.]\d{{1,2}}[-/.]\d{{1,2}}"
    rf")(?=\b|T\d{{2}}:)",
    re.I,
)
NUMERIC_AMOUNT_RE = re.compile(
    r"^[+-]?(?:₹|INR|Rs\.?)?\s*\(?(\d{1,3}(?:,\d{2,3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)\)?(?:\s*(?:Cr|Dr)\.?)?$",
    re.I,
)
TRAILING_AMOUNTS_RE = re.compile(
    r"((?:-|[+-]?(?:₹|INR|Rs\.?)?\s*\d{1,3}(?:,\d{2,3})*(?:\.\d{1,2})?(?:\s*(?:Cr|Dr))?)"
    r"(?:\s+(?:-|[+-]?(?:₹|INR|Rs\.?)?\s*\d{1,3}(?:,\d{2,3})*(?:\.\d{1,2})?(?:\s*(?:Cr|Dr))?)){0,2})\s*$",
    re.I,
)


def parse_amount(raw: Optional[str]) -> Tuple[Optional[float], str]:
    """
    Parse monetary amount string into (float_value, 'CR'|'DR'|'').
    Returns (None, '') for dashes, empty cells, or non-numeric strings.
    """
    if raw is None:
        return None, ""
    text = str(raw).strip()
    if not text or text in {"-", "--", "---", "nil", "NIL", "NA", "N/A"}:
        return None, ""

    # Clean OCR space glitches around decimals like "500 .00" or "500. 00"
    text = re.sub(r"(\d)\s*\.\s*(\d{2})\b", r"\1.\2", text)

    bal_type = ""
    upper = text.upper().rstrip(".")
    if upper.endswith("CR") or upper.endswith("(CR)"):
        bal_type = "CR"
        text = re.sub(r"\(?\s*CR\s*\)?\.?$", "", text, flags=re.I).strip()
    elif upper.endswith("DR") or upper.endswith("(DR)"):
        bal_type = "DR"
        text = re.sub(r"\(?\s*DR\s*\)?\.?$", "", text, flags=re.I).strip()
    else:
        m_prefix = re.match(r"^(CR|DR)\.?\s+(.+)$", text, flags=re.I)
        if m_prefix:
            bal_type = m_prefix.group(1).upper()
            text = m_prefix.group(2).strip()

    negative = text.startswith("-") or (text.startswith("(") and text.endswith(")"))
    cleaned = re.sub(r"[₹$,()\s]|INR|Rs\.?", "", text, flags=re.I)
    cleaned = cleaned.lstrip("+").strip()
    if not cleaned or cleaned == "-":
        return None, bal_type

    # Repair OCR digit confusions inside numeric amount strings (e.g. '1,2@,351.00' -> '120351.00')
    if any(ch.isdigit() for ch in cleaned) and ("." in cleaned or "," in text):
        cleaned = cleaned.translate(str.maketrans({"@": "0", "O": "0", "o": "0", "Q": "0", "l": "1", "I": "1"}))

    try:
        val = float(cleaned)
        if negative and val > 0:
            val = -val
        return round(val, 2), bal_type
    except ValueError:
        return None, bal_type


def fix_ocr_date_tokens(text: str) -> str:
    """Repair common OCR digit/symbol confusions and Unicode dashes inside date tokens."""
    if not text:
        return ""
    text = (
        text.replace("\u00a0", " ")
        .replace("\u2010", "-")
        .replace("\u2011", "-")
        .replace("\u2012", "-")
        .replace("\u2013", "-")
        .replace("\u2212", "-")
    )
    trans = str.maketrans({"@": "0", "O": "0", "o": "0", "Q": "0", "D": "0", "l": "1", "I": "1"})

    def _repl(match: re.Match[str]) -> str:
        fixed = match.group(0).translate(trans)
        # Trim stray 5th trailing digit on 4-digit years caused by OCR noise (e.g. '17-02-20263' -> '17-02-2026')
        fixed = re.sub(r"([-/.])(20\d{2})\d\b", r"\1\2", fixed)
        return fixed

    return re.sub(
        r"(?<![A-Za-z0-9])[@OQDolI\d]{1,2}[-/.][@OQDolI\d]{1,2}[-/.][@OQDolI\d]{2,5}\b",
        _repl,
        text,
    )


def normalize_date_str(raw: Optional[str]) -> str:
    """Normalize diverse bank date formats into DD-MM-YYYY while preserving unparseable non-empty text."""
    if not raw:
        return ""
    text = re.sub(r"\s+", " ", fix_ocr_date_tokens(str(raw).strip()))
    # Normalize 'March31, 2026' -> 'March 31, 2026', 'Sept' -> 'Sep', ordinal suffixes, and comma spacing
    text = re.sub(rf"\b({_MONTH_NAME_PAT})(\d{{1,2}})\b", r"\1 \2", text, flags=re.I)
    text = re.sub(r"\bSept\b", "Sep", text, flags=re.I)
    text = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", text, flags=re.I)
    text = re.sub(r",\s*", ", ", text).strip()
    text = re.sub(r"([-/])\s+", r"\1", text)
    for fmt in DATE_FORMATS:
        try:
            dt = datetime.strptime(text, fmt)
            return dt.strftime("%d-%m-%Y")
        except ValueError:
            continue
    return text


def is_date_token(text: str) -> bool:
    return bool(DATE_MATCH_RE.match(text.strip()))


class BaseBankParser:
    """Base parser inherited by all bank-specific and generic statement parsers."""

    BANK_CODE: str = "GENERIC"
    BANK_NAME: str = "Unknown / Generic Bank"

    # Subclasses can override header keywords or regex hints
    HEADER_SKIP_TOKENS = {
        "date",
        "txn date",
        "tran date",
        "value dt",
        "value date",
        "narration",
        "particulars",
        "description",
        "withdrawal",
        "deposit",
        "debit",
        "credit",
        "balance",
        "closing balance",
        "running balance",
        "chq./ref.no.",
        "transaction remarks",
        "paid out",
        "paid in",
        "dr amount",
        "cr amount",
        "booking date",
        "narrative",
    }

    def parse(
        self,
        doc_analysis: PDFDocumentAnalysis,
        structure: StructureDetectionResult,
    ) -> List[Transaction]:
        """
        Extract, normalize, and merge multiline transactions across all pages.
        Evaluates coordinate-based, pdfplumber table-based, line-regex, and unstructured
        block/prose strategies, selecting the cleanest yield.
        """
        coord_txns = self._extract_via_coordinates(doc_analysis, structure)
        table_txns = self._extract_via_tables(doc_analysis, structure)
        regex_txns = self._extract_via_line_regex(doc_analysis)
        unstructured_txns = self._extract_via_unstructured_blocks(doc_analysis)

        has_bordered_tables = any(
            p.table_strategy == "lines" and p.tables for p in doc_analysis.pages
        )
        has_packed_cells = bool(
            table_txns and any(t.extra_fields.pop("_packed_table_cell", False) for t in table_txns)
        )
        has_row_level_borders = has_bordered_tables and not has_packed_cells
        has_explicit_dr_cr_cols = (
            ("debit" in structure.detected_fields and "credit" in structure.detected_fields)
            or ("amount" in structure.detected_fields and "txn_type" in structure.detected_fields)
        )
        coord_prefers_cols = (
            structure.detection_method == "coordinate" and has_explicit_dr_cr_cols
        )
        for txns, has_sep_cols in (
            (coord_txns, has_explicit_dr_cr_cols),
            (table_txns, has_explicit_dr_cr_cols),
            (regex_txns, False),
            (unstructured_txns, True),
        ):
            if txns:
                for t in txns:
                    if "_separate_dr_cr" not in t.extra_fields:
                        t.extra_fields["_separate_dr_cr"] = has_sep_cols

        candidates = [c for c in (coord_txns, table_txns, regex_txns, unstructured_txns) if c]
        if not candidates:
            return []

        def _ranked_score(batch: List[Transaction]) -> float:
            s = self._score_extraction_batch(batch)
            if batch is table_txns and has_row_level_borders:
                s += 1.5 * len(batch)
            elif batch is coord_txns and coord_prefers_cols and not has_row_level_borders:
                s += 1.0 * len(batch)
            return s

        # Pick best candidate by transaction quality, structure fidelity & count
        best = max(candidates, key=_ranked_score)
        return self._postprocess_transactions(best)

    def _score_extraction_batch(self, txns: List[Transaction]) -> float:
        if not txns:
            return 0.0
        score = float(len(txns))
        valid_dates = sum(1 for t in txns if t.transaction_date)
        valid_amounts = sum(1 for t in txns if (t.debit is not None or t.credit is not None))
        valid_balances = sum(1 for t in txns if t.balance is not None)
        non_empty_narr = sum(1 for t in txns if len(t.narration) >= 3)
        score += 1.5 * valid_dates + 2.0 * valid_amounts + 1.5 * valid_balances + 0.5 * non_empty_narr
        return score

    @staticmethod
    def _parse_cell_amount(raw: Optional[str]) -> Tuple[Optional[float], str]:
        """Parse an individual table/coordinate column cell, stripping leaked adjacent dash tokens."""
        if raw is None:
            return None, ""
        cleaned = re.sub(r"^(?:[-–—]+\s+)+|(?:\s+[-–—]+)+$", "", str(raw).strip()).strip()
        return parse_amount(cleaned)

    @staticmethod
    def _is_balance_only_summary_txn(txn: Transaction, narr_parts: Optional[List[str]] = None) -> bool:
        if txn.debit is not None or txn.credit is not None:
            return False
        candidates = [txn.narration or ""]
        if narr_parts:
            candidates.append(" ".join(p for p in narr_parts if p))
        if txn.raw_lines:
            candidates.append(" ".join(txn.raw_lines))
        summary_tokens = (
            "opening balance",
            "closing balance",
            "balance b/f",
            "balance c/f",
            "brought forward",
            "carried forward",
        )
        for cand in candidates:
            norm = re.sub(r"[^a-z/\s]", " ", cand.lower())
            norm = re.sub(r"\s+", " ", norm).strip()
            if norm in summary_tokens or norm in {"b/f", "c/f"}:
                return True
            if any(tok in norm for tok in summary_tokens) and not (txn.narration or "").strip():
                return True
        return False

    def _finalize_and_append_txn(
        self,
        txns: List[Transaction],
        active_txn: Optional[Transaction],
        narr_parts: List[str],
    ) -> None:
        if active_txn is None:
            return
        active_txn.narration = clean_single_line_narration(narr_parts)
        if not self._is_balance_only_summary_txn(active_txn, narr_parts):
            txns.append(active_txn)

    # ------------------------------------------------------------------
    # Strategy 1: Coordinate-guided column extraction (Digital & OCR)
    # ------------------------------------------------------------------
    def _extract_via_coordinates(
        self, doc_analysis: PDFDocumentAnalysis, structure: StructureDetectionResult
    ) -> List[Transaction]:
        if not structure.columns:
            return []

        from backend.structure_detector import StructureDetector

        detector = StructureDetector()
        active_columns = structure.columns
        txns: List[Transaction] = []
        active_txn: Optional[Transaction] = None
        active_narr_lines: List[str] = []
        row_counter = 0

        for page in doc_analysis.pages:
            if not page.lines:
                continue

            # Calibrate header & column boundaries per page so multi-page scanned shifts stay aligned
            page_struct = detector.detect_structure_for_page(page, self.BANK_CODE)
            if page_struct and page_struct.columns:
                active_columns = page_struct.columns
                page_header_y = page_struct.header_y
            elif structure.header_page == page.page_num:
                active_columns = structure.columns
                page_header_y = structure.header_y
            else:
                page_header_y = None

            skip_next_year_tokens: set[int] = set()
            for line_idx, line in enumerate(page.lines):
                line_text = line.text.strip()
                if not line_text:
                    continue

                # Skip page title / metadata rows above the table header on every page that has a header
                if page_header_y is not None and line.y1 <= page_header_y + 2.0:
                    continue

                if self._is_repeated_header_line(line_text):
                    continue

                bucketed = self._assign_line_words_to_columns(line.words, active_columns)
                if line_idx in skip_next_year_tokens:
                    # Don't let the wrapped year token from the previous row's date column pollute anything
                    bucketed.pop("transaction_date", None)
                txn_date_raw = fix_ocr_date_tokens(bucketed.get("transaction_date", "").strip())

                # Some tables have an S.No. column before transaction date; verify date token
                date_match = INLINE_DATE_RE.search(txn_date_raw) if txn_date_raw else None
                is_new_row = bool(date_match)

                # Rescue wrapped 2-line dates inside narrow Date column (e.g. '01-Apr\n2026' or 'May 11,\n2025')
                if not is_new_row and txn_date_raw and line_idx + 1 < len(page.lines):
                    nxt_line = page.lines[line_idx + 1]
                    if (nxt_line.y0 - line.y1) <= 14.0:
                        nxt_bucketed = self._assign_line_words_to_columns(nxt_line.words, active_columns)
                        nxt_dt = nxt_bucketed.get("transaction_date", "").strip()
                        if re.fullmatch(r"\d{2,4}", nxt_dt):
                            joined_dt = (
                                f"{txn_date_raw}{nxt_dt}"
                                if txn_date_raw.endswith(("-", "/"))
                                else f"{txn_date_raw} {nxt_dt}"
                            )
                            dm_wrapped = INLINE_DATE_RE.search(joined_dt)
                            if dm_wrapped:
                                is_new_row = True
                                date_match = dm_wrapped
                                skip_next_year_tokens.add(line_idx + 1)

                # Guard against lines that start with a single-word or multi-word date on the left
                if not is_new_row and line.words:
                    left_words = [w for w in line.words if w.x0 <= (page.width * 0.40)]
                    left_prefix = fix_ocr_date_tokens(" ".join(w.text for w in left_words[:5]))
                    dm_multi = INLINE_DATE_RE.match(left_prefix)
                    if not dm_multi and len(left_words) >= 2 and re.fullmatch(r"\d{1,4}[.)]?", left_words[0].text):
                        dm_multi = INLINE_DATE_RE.match(fix_ocr_date_tokens(" ".join(w.text for w in left_words[1:6])))
                    if dm_multi:
                        is_new_row = True
                        date_match = dm_multi
                    else:
                        for w_idx in range(min(2, len(line.words))):
                            fixed_tok = fix_ocr_date_tokens(line.words[w_idx].text)
                            if is_date_token(fixed_tok) and line.words[w_idx].x0 <= (page.width * 0.35):
                                is_new_row = True
                                date_match = INLINE_DATE_RE.search(fixed_tok)
                                break

                # If date shifted into value_date leaving transaction_date empty with 2 dates in value_date
                shifted_val_date = ""
                if not is_new_row and bucketed.get("value_date"):
                    v_fixed = fix_ocr_date_tokens(bucketed["value_date"])
                    v_matches = INLINE_DATE_RE.findall(v_fixed)
                    if len(v_matches) >= 2:
                        is_new_row = True
                        date_match = INLINE_DATE_RE.search(v_matches[0])
                        shifted_val_date = v_matches[1]

                if not is_new_row and is_noise_or_footer_line(line_text):
                    # Flush any active transaction before footer/summary
                    if active_txn is not None:
                        self._finalize_and_append_txn(txns, active_txn, active_narr_lines)
                        active_txn = None
                        active_narr_lines = []
                    continue

                # Parenthesized value date on line 2 (e.g. SBI '01-May-26' / '(01-May-2026)') is a continuation, not a new row
                if is_new_row and active_txn is not None and date_match:
                    raw_tdate_cell = bucketed.get("transaction_date", "").strip()
                    if raw_tdate_cell.startswith("(") and raw_tdate_cell.endswith(")"):
                        d_chk, _ = self._parse_cell_amount(bucketed.get("debit"))
                        c_chk, _ = self._parse_cell_amount(bucketed.get("credit"))
                        b_chk, _ = self._parse_cell_amount(bucketed.get("balance"))
                        if d_chk is None and c_chk is None and b_chk is None and not bucketed.get("amount"):
                            if not active_txn.value_date:
                                active_txn.value_date = normalize_date_str(date_match.group(1))
                            is_new_row = False
                            date_match = None

                if is_new_row and date_match:
                    # Finalize previous transaction
                    self._finalize_and_append_txn(txns, active_txn, active_narr_lines)

                    row_counter += 1
                    norm_date = normalize_date_str(date_match.group(1))
                    if shifted_val_date:
                        norm_val_date = normalize_date_str(shifted_val_date)
                    else:
                        val_date_raw = fix_ocr_date_tokens(bucketed.get("value_date", "").strip())
                        val_date_m = INLINE_DATE_RE.search(val_date_raw) if val_date_raw else None
                        norm_val_date = normalize_date_str(val_date_m.group(1)) if val_date_m else ""

                    debit_val, _ = self._parse_cell_amount(bucketed.get("debit"))
                    credit_val, _ = self._parse_cell_amount(bucketed.get("credit"))
                    balance_raw = bucketed.get("balance", "").strip()
                    balance_val, bal_type = self._parse_cell_amount(balance_raw)

                    # Rescue adjacent monetary tokens when OCR x-shift merges Credit+Balance or Currency+Debit
                    if balance_val is None and balance_raw:
                        bal_tokens = balance_raw.split()
                        if len(bal_tokens) >= 2:
                            b_last, b_last_t = parse_amount(bal_tokens[-1])
                            a_prev, _ = parse_amount(bal_tokens[-2])
                            if b_last is not None:
                                balance_val, bal_type = b_last, b_last_t
                                if a_prev is not None and credit_val is None and debit_val is None:
                                    credit_val = abs(a_prev)

                    if debit_val is None and credit_val is None and bucketed.get("currency"):
                        for c_tok in bucketed["currency"].split():
                            if "." in c_tok:
                                c_amt, _ = parse_amount(c_tok)
                                if c_amt is not None:
                                    debit_val = abs(c_amt)
                                    break

                    if debit_val is None and credit_val is None and balance_val is None and not bucketed.get("amount"):
                        low_line = line_text.lower()
                        if (
                            "http://" in low_line
                            or "https://" in low_line
                            or re.search(r"\bpage\s+\d+\b", low_line)
                            or "end of report" in low_line
                            or "contact-u" in low_line
                            or ("bank of baroda" in low_line and "page" in low_line)
                        ):
                            row_counter -= 1
                            continue
                    if debit_val is None and credit_val is None and bucketed.get("amount"):
                        amt_val, amt_type = parse_amount(bucketed.get("amount"))
                        if amt_val is not None:
                            type_hint = (bucketed.get("txn_type") or "").strip().upper()
                            if amt_type == "CR" or type_hint in {"CR", "C", "CREDIT", "DEP", "DEPOSIT"}:
                                credit_val = abs(amt_val)
                            elif amt_type == "DR" or type_hint in {"DR", "D", "DEBIT", "WDL", "WITHDRAWAL"}:
                                debit_val = abs(amt_val)
                            elif amt_val < 0:
                                debit_val = abs(amt_val)
                            else:
                                debit_val = abs(amt_val)

                    ref_str = sanitize_reference_string(bucketed.get("reference_number"))
                    branch_str = sanitize_reference_string(bucketed.get("branch_code"))
                    utr_str = sanitize_reference_string(bucketed.get("utr_number"))
                    txn_id_str = sanitize_reference_string(bucketed.get("transaction_id"))
                    narr_part = bucketed.get("narration", "").strip()

                    # If narration's opening word spilled left into reference_number (plain alpha word with no digits),
                    # restore it to narration rather than corrupting reference_number
                    if ref_str and not any(ch.isdigit() for ch in ref_str):
                        narr_part = f"{ref_str} {narr_part}".strip()
                        ref_str = ""

                    active_narr_lines = [narr_part] if narr_part else []
                    active_txn = Transaction(
                        id=str(uuid.uuid4())[:8],
                        row_index=row_counter,
                        page_num=page.page_num,
                        transaction_date=norm_date,
                        value_date=norm_val_date,
                        narration="",
                        reference_number=ref_str,
                        utr_number=utr_str,
                        transaction_id=txn_id_str,
                        cheque_number=ref_str if ref_str.isdigit() and len(ref_str) <= 8 else "",
                        branch_code=branch_str,
                        debit=debit_val,
                        credit=credit_val,
                        balance=balance_val,
                        balance_type=bal_type,
                        raw_lines=[line_text],
                        confidence=round(line.confidence / 100.0, 2),
                        ocr_confidence=line.confidence,
                    )
                elif active_txn is not None:
                    # Continuation line! Keep narration text without swallowing stray amounts or currency codes
                    active_txn.raw_lines.append(line_text)
                    narr_pieces: List[str] = []
                    if bucketed.get("narration"):
                        narr_pieces.append(bucketed["narration"].strip())
                    # Include alphabetic narration spillover into reference_number or currency columns on continuation lines
                    ref_cont = sanitize_reference_string(bucketed.get("reference_number"))
                    if ref_cont and any(ch.isalpha() for ch in ref_cont) and not ref_cont.isalnum():
                        narr_pieces.append(ref_cont)
                        ref_cont = ""
                    curr_cont = (bucketed.get("currency") or "").strip()
                    if curr_cont and curr_cont.upper() not in {"INR", "USD", "EUR", "GBP", "AED"} and not NUMERIC_AMOUNT_RE.match(curr_cont):
                        narr_pieces.append(curr_cont)

                    narr_cont = " ".join(narr_pieces).strip()

                    # If narration column was empty on continuation line (e.g. slight left shift),
                    # collect non-monetary tokens that aren't pure numbers at the right margin
                    if not narr_cont and line_idx not in skip_next_year_tokens:
                        non_money_words = [
                            w.text
                            for w in line.words
                            if not NUMERIC_AMOUNT_RE.match(w.text)
                            and w.text.upper() not in {"INR", "USD", "EUR", "GBP", "AED"}
                            and w.x0 < (active_columns[-1].x0 if len(active_columns) > 2 else 9999)
                        ]
                        narr_cont = " ".join(non_money_words).strip()

                    if narr_cont:
                        active_narr_lines.append(narr_cont)
                    if ref_cont and not active_txn.reference_number:
                        active_txn.reference_number = ref_cont

                    # Occasionally amounts appear on the last line of a multiline row! Fill only if still missing
                    if active_txn.debit is None and bucketed.get("debit"):
                        d_val, _ = self._parse_cell_amount(bucketed.get("debit"))
                        if d_val is not None:
                            active_txn.debit = d_val
                    if active_txn.credit is None and bucketed.get("credit"):
                        c_val, _ = self._parse_cell_amount(bucketed.get("credit"))
                        if c_val is not None:
                            active_txn.credit = c_val
                    if active_txn.debit is None and active_txn.credit is None and bucketed.get("amount"):
                        a_val, a_type = parse_amount(bucketed.get("amount"))
                        if a_val is not None:
                            t_hint = (bucketed.get("txn_type") or "").strip().upper()
                            if a_type == "CR" or t_hint in {"CR", "C", "CREDIT", "DEP", "DEPOSIT"}:
                                active_txn.credit = abs(a_val)
                            else:
                                active_txn.debit = abs(a_val)
                    if active_txn.balance is None and bucketed.get("balance"):
                        b_val, b_type = parse_amount(bucketed.get("balance"))
                        if b_val is not None:
                            active_txn.balance = b_val
                            active_txn.balance_type = b_type

        self._finalize_and_append_txn(txns, active_txn, active_narr_lines)

        return txns

    @staticmethod
    def _assign_line_words_to_columns(
        words: List[TextWord], columns: List[ColumnBoundary]
    ) -> Dict[str, str]:
        buckets: Dict[str, List[str]] = {c.field_name: [] for c in columns}
        for w in sorted(words, key=lambda item: item.x0):
            cx = w.center_x
            assigned_field: Optional[str] = None
            for col in columns:
                if col.x0 <= cx <= col.x1:
                    assigned_field = col.field_name
                    break
            if assigned_field is None:
                # Nearest column by horizontal distance
                nearest = min(columns, key=lambda col: min(abs(cx - col.x0), abs(cx - col.x1)))
                assigned_field = nearest.field_name
            buckets[assigned_field].append(w.text)
        return {k: " ".join(v).strip() for k, v in buckets.items() if v}

    # ------------------------------------------------------------------
    # Strategy 2: pdfplumber table extraction
    # ------------------------------------------------------------------
    def _extract_via_tables(
        self, doc_analysis: PDFDocumentAnalysis, structure: StructureDetectionResult
    ) -> List[Transaction]:
        txns: List[Transaction] = []
        row_counter = 0
        last_col_map: Optional[Dict[int, str]] = None

        for page in doc_analysis.pages:
            if not page.tables:
                continue
            for table in page.tables:
                if not table:
                    continue
                col_map: Dict[int, str] = {}
                start_row = 1
                max_hdr_scan = min(len(table), 20)
                for hdr_idx in range(max_hdr_scan):
                    hdr_row = table[hdr_idx]
                    cand_map = self._map_table_header(hdr_row)
                    if cand_map:
                        col_map = cand_map
                        start_row = hdr_idx + 1
                        break
                    # Handle 2-row merged table headers inside bordered cells
                    if hdr_idx + 1 < max_hdr_scan:
                        nxt_row = table[hdr_idx + 1]
                        nxt_has_amt = any(
                            NUMERIC_AMOUNT_RE.match((c or "").strip()) and "." in (c or "")
                            for c in nxt_row
                        )
                        if not nxt_has_amt:
                            width = max(len(hdr_row), len(nxt_row))
                            merged_hdr = [
                                f"{(hdr_row[c] if c < len(hdr_row) else '').strip()} {(nxt_row[c] if c < len(nxt_row) else '').strip()}".strip()
                                for c in range(width)
                            ]
                            cand_merged = self._map_table_header(merged_hdr)
                            if cand_merged:
                                col_map = cand_merged
                                start_row = hdr_idx + 2
                                break

                if not col_map and last_col_map:
                    first_row_txt = " ".join(c.strip().lower() for c in table[0] if c)
                    is_non_txn_table = (
                        len(table[0]) != len(last_col_map)
                        or any(k in first_row_txt for k in ("insurance", "nominee", "debit card", "account related"))
                    )
                    if is_non_txn_table:
                        last_col_map = {}
                    else:
                        col_map = last_col_map
                        start_row = 0
                elif col_map:
                    last_col_map = col_map

                if not col_map or "transaction_date" not in col_map.values():
                    continue

                table_has_sep_dr_cr = (
                    ("debit" in col_map.values() and "credit" in col_map.values())
                    or ("amount" in col_map.values() and "txn_type" in col_map.values())
                )
                active_txn: Optional[Transaction] = None
                active_narr_parts: List[str] = []

                for row in table[start_row:]:
                    if not any(cell.strip() for cell in row):
                        continue
                    if self._is_repeated_header_line(" ".join(cell.strip() for cell in row if cell.strip())):
                        continue
                    row_dict: Dict[str, str] = {}
                    for idx, cell in enumerate(row):
                        field = col_map.get(idx)
                        if field:
                            row_dict[field] = cell.strip()

                    raw_date_raw = row_dict.get("transaction_date", "")
                    packed_cell = len(INLINE_DATE_RE.findall(re.sub(r"\([^)]*\)", "", raw_date_raw))) >= 2
                    raw_date_cell = re.sub(r"([-/])\s*\n\s*", r"\1", raw_date_raw)
                    raw_date_cell = re.sub(r"\s*\n\s*([-/])", r"\1", raw_date_cell)
                    raw_date_cell = re.sub(r"(\d)\s*\n\s*(\d)", r"\1\2", raw_date_cell)
                    date_cell = fix_ocr_date_tokens(re.sub(r"\s+", " ", raw_date_cell).strip())
                    date_m = INLINE_DATE_RE.search(date_cell)
                    if date_m:
                        self._finalize_and_append_txn(txns, active_txn, active_narr_parts)

                        row_counter += 1
                        debit_val, _ = self._parse_cell_amount(row_dict.get("debit"))
                        credit_val, _ = self._parse_cell_amount(row_dict.get("credit"))
                        if debit_val is None and credit_val is None and row_dict.get("amount"):
                            amt_val, amt_type = self._parse_cell_amount(row_dict.get("amount"))
                            if amt_val is not None:
                                type_hint = (row_dict.get("txn_type") or "").strip().upper()
                                if amt_type == "CR" or type_hint in {"CR", "C", "CREDIT", "DEP", "DEPOSIT"}:
                                    credit_val = abs(amt_val)
                                else:
                                    debit_val = abs(amt_val)
                        bal_val, bal_type = self._parse_cell_amount(row_dict.get("balance"))
                        ref_str = sanitize_reference_string(row_dict.get("reference_number"))
                        raw_val_cell = re.sub(r"([-/])\s*\n\s*", r"\1", row_dict.get("value_date", ""))
                        raw_val_cell = re.sub(r"\s*\n\s*([-/])", r"\1", raw_val_cell)
                        raw_val_cell = re.sub(r"(\d)\s*\n\s*(\d)", r"\1\2", raw_val_cell)
                        val_cell = fix_ocr_date_tokens(re.sub(r"\s+", " ", raw_val_cell).strip())
                        val_m = INLINE_DATE_RE.search(val_cell)
                        if not val_m:
                            all_dates = INLINE_DATE_RE.findall(date_cell)
                            if len(all_dates) >= 2:
                                norm_val_date = normalize_date_str(all_dates[1])
                            else:
                                norm_val_date = ""
                        else:
                            norm_val_date = normalize_date_str(val_m.group(1))

                        narr_cell = row_dict.get("narration", "")
                        active_narr_parts = [narr_cell] if narr_cell else []

                        active_txn = Transaction(
                            id=str(uuid.uuid4())[:8],
                            row_index=row_counter,
                            page_num=page.page_num,
                            transaction_date=normalize_date_str(date_m.group(1)),
                            value_date=norm_val_date,
                            narration="",
                            reference_number=ref_str,
                            utr_number=sanitize_reference_string(row_dict.get("utr_number")),
                            transaction_id=sanitize_reference_string(row_dict.get("transaction_id")),
                            cheque_number=ref_str if ref_str.isdigit() and len(ref_str) <= 8 else "",
                            branch_code=sanitize_reference_string(row_dict.get("branch_code")),
                            debit=debit_val,
                            credit=credit_val,
                            balance=bal_val,
                            balance_type=bal_type,
                            raw_lines=[" | ".join(row)],
                            confidence=0.95,
                            ocr_confidence=page.ocr_confidence,
                            extra_fields={
                                "_separate_dr_cr": table_has_sep_dr_cr,
                                **({"_packed_table_cell": True} if packed_cell else {}),
                            },
                        )
                    elif active_txn is not None:
                        narr_cont = row_dict.get("narration", "")
                        if narr_cont and not is_noise_or_footer_line(narr_cont):
                            active_narr_parts.append(narr_cont)
                            active_txn.raw_lines.append(" | ".join(row))

                self._finalize_and_append_txn(txns, active_txn, active_narr_parts)

        return txns

    @staticmethod
    def _map_table_header(header_row: List[str]) -> Dict[int, str]:
        from backend.structure_detector import GLOBAL_HEADER_SYNONYMS

        if any(INLINE_DATE_RE.search(c or "") for c in header_row):
            return {}

        mapping: Dict[int, str] = {}
        for idx, cell in enumerate(header_row):
            norm = re.sub(r"\s+", " ", cell.strip().lower())
            if norm in GLOBAL_HEADER_SYNONYMS:
                mapping[idx] = GLOBAL_HEADER_SYNONYMS[norm]
                continue
            if "date" in norm and ("val" in norm or "effect" in norm) and not norm.startswith("date ("):
                mapping[idx] = "value_date"
            elif "date" in norm:
                mapping[idx] = "transaction_date"
            elif norm in ("mode", "tran mode"):
                mapping[idx] = "txn_mode"
            elif any(k in norm for k in ("chq", "cheque", "ref", "instrument", "sequence")):
                mapping[idx] = "reference_number"
            elif any(k in norm for k in ("narration", "particular", "remark", "description", "detail")):
                mapping[idx] = "narration"
            if ("withdraw" in norm or "debit" in norm) and ("deposit" in norm or "credit" in norm):
                mapping[idx] = "amount"
            elif any(k in norm for k in ("withdraw", "withdra wal", "debit", "increased by")):
                mapping[idx] = "debit"
            elif any(k in norm for k in ("deposit", "credit", "decreased by")):
                mapping[idx] = "credit"
            elif re.sub(r"\s*/\s*", "/", norm) in ("dr/cr", "cr/dr", "tran type", "txn type", "type"):
                mapping[idx] = "txn_type"
            elif "balance" in norm:
                mapping[idx] = "balance"
            elif "amount" in norm:
                mapping[idx] = "amount"
            elif "branch" in norm or "init. br" in norm:
                mapping[idx] = "branch_code"
        if len(mapping) < 3 or "transaction_date" not in mapping.values():
            return {}
        return mapping

    # ------------------------------------------------------------------
    # Strategy 3: Line-by-line regex extraction (OCR & layout fallback)
    # ------------------------------------------------------------------
    @staticmethod
    def _strip_line_prefix_for_date(line: str) -> str:
        """Strip optional serial numbers, checkbox OCR artifacts, bullets, pipes, and 'Date:' prefixes."""
        cleaned = re.sub(r"^\s*(?:(?:S\.?\s*No\.?|Sr\.?)?\s*\d{1,4}\s*[.)|]\s*|[|•*□■▪▫]+\s*)+", "", line, flags=re.I)
        # Strip short checkbox OCR noise like '[] ', '[x] ', '|_| ', 'ea ' when directly followed by a date
        cleaned = re.sub(
            r"^\s*(?:[\[\](){}|_\\/~*•xX]{1,4}\s+|[A-Za-z]{1,2}\s+)(?=[@OQDolI\d]{1,2}[-/.][@OQDolI\d]{1,2}[-/.])",
            "",
            cleaned,
        )
        cleaned = re.sub(r"^\s*(?:Txn\s+|Transaction\s+|Post\s+)?Date\s*[:\-]\s*", "", cleaned, flags=re.I)
        # Strip bare space-separated serial numbers when immediately followed by a recognizable date
        m_bare_sno = re.match(r"^\s*\d{1,4}\s+(.+)$", cleaned)
        if m_bare_sno and INLINE_DATE_RE.match(m_bare_sno.group(1)):
            cleaned = m_bare_sno.group(1)
        # Normalize spaced OCR dates like "01 - 12 - 2026" -> "01-12-2026"
        cleaned = re.sub(r"\b(\d{1,2})\s*([-/.])\s*(\d{1,2})\s*\2\s*(\d{2,4})\b", r"\1\2\3\2\4", cleaned)
        cleaned = fix_ocr_date_tokens(cleaned)
        return cleaned

    def _extract_via_line_regex(self, doc_analysis: PDFDocumentAnalysis) -> List[Transaction]:
        txns: List[Transaction] = []
        active_txn: Optional[Transaction] = None
        active_narr_lines: List[str] = []
        row_counter = 0

        for page in doc_analysis.pages:
            for line in page.lines:
                txt = line.text.strip()
                if not txt or self._is_repeated_header_line(txt):
                    continue
                if is_noise_or_footer_line(txt):
                    if active_txn is not None:
                        self._finalize_and_append_txn(txns, active_txn, active_narr_lines)
                        active_txn = None
                        active_narr_lines = []
                    continue

                normalized_txt = self._strip_line_prefix_for_date(txt)
                lead_ref = ""
                is_regex_row = starts_with_transaction_date(normalized_txt) or bool(INLINE_DATE_RE.match(normalized_txt))
                if not is_regex_row:
                    # Handle formats where a leading reference/Txn-ID precedes the transaction date
                    m_lead_ref = re.match(r"^\s*([A-Za-z0-9./-]{1,18})\s+(.+)$", normalized_txt)
                    if m_lead_ref and INLINE_DATE_RE.match(m_lead_ref.group(2)):
                        lead_ref = sanitize_reference_string(m_lead_ref.group(1))
                        normalized_txt = m_lead_ref.group(2)
                        is_regex_row = True

                if is_regex_row:
                    if active_txn is not None:
                        self._finalize_and_append_txn(txns, active_txn, active_narr_lines)

                    row_counter += 1
                    parsed = self._parse_transaction_line_text(
                        normalized_txt, page.page_num, row_counter, line.confidence
                    )
                    if lead_ref and not parsed.reference_number and not lead_ref.isdigit():
                        parsed.reference_number = lead_ref
                    active_txn = parsed
                    active_narr_lines = [parsed.narration] if parsed.narration else []
                elif active_txn is not None:
                    active_txn.raw_lines.append(txt)
                    active_narr_lines.append(txt)

        self._finalize_and_append_txn(txns, active_txn, active_narr_lines)

        return txns

    # ------------------------------------------------------------------
    # Strategy 4: Unstructured card / key-value / pipe-delimited / prose blocks
    # ------------------------------------------------------------------
    def _extract_via_unstructured_blocks(self, doc_analysis: PDFDocumentAnalysis) -> List[Transaction]:
        """
        Handle unstructured PDFs where transactions appear as:
        - Key-value vertical blocks ('Date:', 'Narration:', 'Debit:', 'Credit:', 'Balance:')
        - Pipe/semicolon-separated or labeled inline text ('01-12-2026 | Paid Rs. 500.00 | Bal 4500.00')
        """
        txns: List[Transaction] = []
        active: Optional[Dict[str, Any]] = None
        row_counter = 0

        kv_date_re = re.compile(
            r"^\s*(?:Txn\s*|Transaction\s*|Value\s*)?Date\s*[:\-]\s*(.+)$", re.I
        )
        kv_val_date_re = re.compile(r"^\s*Value\s*(?:Date|Dt)\s*[:\-]\s*(.+)$", re.I)
        kv_narr_re = re.compile(
            r"^\s*(?:Narration|Description|Particulars|Remarks|Details)\s*[:\-]\s*(.*)$", re.I
        )
        kv_ref_re = re.compile(
            r"^\s*(?:Ref(?:erence)?\s*(?:No\.?|Number)?|Chq\.?\s*(?:No\.?)?|UTR)\s*[:\-]\s*(.*)$", re.I
        )
        kv_debit_re = re.compile(
            r"^\s*(?:Debit|Withdrawal(?:\s*Amt\.?)?|Paid\s*Out|Dr)\s*[:\-]\s*(.+)$", re.I
        )
        kv_credit_re = re.compile(
            r"^\s*(?:Credit|Deposit(?:\s*Amt\.?)?|Paid\s*In|Cr)\s*[:\-]\s*(.+)$", re.I
        )
        kv_bal_re = re.compile(
            r"^\s*(?:Closing\s*|Available\s*|Running\s*)?Balance\s*[:\-]\s*(.+)$", re.I
        )
        inline_amt_label_re = re.compile(
            r"(?:(?P<label>Debit|Withdrawal|Paid\s*Out|Dr|Credit|Deposit|Paid\s*In|Cr|Closing\s*Balance|Balance|Bal)\s*[:\-]?\s*)"
            r"(?P<amt>(?:₹|INR|Rs\.?)?\s*-?\d{1,3}(?:,\d{2,3})*(?:\.\d{1,2})?(?:\s*(?:Cr|Dr))?)",
            re.I,
        )

        def _flush_active() -> None:
            nonlocal active
            if not active or not active.get("transaction_date"):
                active = None
                return
            if active.get("debit") is None and active.get("credit") is None and active.get("balance") is None:
                active = None
                return
            txns.append(
                Transaction(
                    id=str(uuid.uuid4())[:8],
                    row_index=len(txns) + 1,
                    page_num=active["page_num"],
                    transaction_date=active["transaction_date"],
                    value_date=active.get("value_date", ""),
                    narration=clean_single_line_narration(active.get("narr_lines", [])),
                    reference_number=sanitize_reference_string(active.get("reference_number")),
                    debit=active.get("debit"),
                    credit=active.get("credit"),
                    balance=active.get("balance"),
                    balance_type=active.get("balance_type", ""),
                    raw_lines=active.get("raw_lines", []),
                    confidence=round(active.get("confidence", 85.0) / 100.0, 2),
                    ocr_confidence=active.get("confidence", 85.0),
                )
            )
            active = None

        for page in doc_analysis.pages:
            for line in page.lines:
                raw = line.text.strip()
                if not raw or self._is_repeated_header_line(raw):
                    continue
                if is_noise_or_footer_line(raw) and not kv_bal_re.match(raw):
                    continue

                norm = self._strip_line_prefix_for_date(raw)

                # Check key-value Date: or inline date start
                m_kv_vdate = kv_val_date_re.match(raw)
                if m_kv_vdate and active is not None:
                    dm = INLINE_DATE_RE.search(m_kv_vdate.group(1))
                    if dm:
                        active["value_date"] = normalize_date_str(dm.group(1))
                        active["raw_lines"].append(raw)
                    continue

                m_kv_date = kv_date_re.match(raw)
                if m_kv_date:
                    dm = INLINE_DATE_RE.search(self._strip_line_prefix_for_date(m_kv_date.group(1)))
                    if dm:
                        _flush_active()
                        row_counter += 1
                        active = {
                            "page_num": page.page_num,
                            "transaction_date": normalize_date_str(dm.group(1)),
                            "narr_lines": [],
                            "raw_lines": [raw],
                            "confidence": line.confidence,
                            "in_narration": False,
                        }
                        # Handle if rest of line after Date also has pipe-delimited values
                        tail = m_kv_date.group(1)[dm.end() :].strip(" |-:")
                        if tail:
                            self._parse_unstructured_inline_tail(tail, active, inline_amt_label_re)
                        continue

                if active is not None:
                    if m := kv_narr_re.match(raw):
                        active["in_narration"] = True
                        if m.group(1).strip():
                            active["narr_lines"].append(m.group(1).strip())
                        active["raw_lines"].append(raw)
                        continue
                    if m := kv_ref_re.match(raw):
                        active["in_narration"] = False
                        active["reference_number"] = m.group(1).strip()
                        active["raw_lines"].append(raw)
                        continue
                    if m := kv_debit_re.match(raw):
                        active["in_narration"] = False
                        val, _ = parse_amount(m.group(1))
                        if val is not None:
                            active["debit"] = abs(val)
                        active["raw_lines"].append(raw)
                        continue
                    if m := kv_credit_re.match(raw):
                        active["in_narration"] = False
                        val, _ = parse_amount(m.group(1))
                        if val is not None:
                            active["credit"] = abs(val)
                        active["raw_lines"].append(raw)
                        continue
                    if m := kv_bal_re.match(raw):
                        active["in_narration"] = False
                        val, btype = parse_amount(m.group(1))
                        if val is not None:
                            active["balance"] = val
                            active["balance_type"] = btype
                        active["raw_lines"].append(raw)
                        continue

                # Check unstructured single/multi-line with inline date + labeled or pipe amounts
                dm = INLINE_DATE_RE.match(norm)
                if dm:
                    _flush_active()
                    row_counter += 1
                    active = {
                        "page_num": page.page_num,
                        "transaction_date": normalize_date_str(dm.group(1)),
                        "narr_lines": [],
                        "raw_lines": [raw],
                        "confidence": line.confidence,
                        "in_narration": True,
                    }
                    tail = norm[dm.end() :].strip(" |-:")
                    if tail:
                        self._parse_unstructured_inline_tail(tail, active, inline_amt_label_re)
                elif active is not None:
                    # Continuation line of unstructured narration (or labeled tail on next line)
                    if inline_amt_label_re.search(raw):
                        self._parse_unstructured_inline_tail(raw, active, inline_amt_label_re)
                    else:
                        active["narr_lines"].append(raw)
                    active["raw_lines"].append(raw)

        _flush_active()
        return txns

    @staticmethod
    def _parse_unstructured_inline_tail(
        tail: str, active: Dict[str, Any], inline_amt_label_re: re.Pattern[str]
    ) -> None:
        """Extract labeled/pipe amounts from unstructured line tail while retaining narration text."""
        remainder = tail
        matches = list(inline_amt_label_re.finditer(tail))
        if matches:
            for m in matches:
                lbl = m.group("label").lower()
                val, btype = parse_amount(m.group("amt"))
                if val is None:
                    continue
                if any(k in lbl for k in ("bal",)):
                    active["balance"] = val
                    active["balance_type"] = btype
                elif any(k in lbl for k in ("credit", "deposit", "paid in", "cr")):
                    active["credit"] = abs(val)
                elif any(k in lbl for k in ("debit", "withdrawal", "paid out", "dr")):
                    active["debit"] = abs(val)
            # Remove matched labeled amount spans so they don't pollute narration
            remainder = inline_amt_label_re.sub(" ", tail)

        parts = [p.strip() for p in re.split(r"\s*\|\s*", remainder) if p.strip()]
        kept_narr: List[str] = []
        for p in parts:
            # Skip standalone dashes or pure decimal amount tokens already extracted
            if p in {"-", "--"}:
                continue
            if NUMERIC_AMOUNT_RE.match(p) and ("." in p or any(s in p.upper() for s in ("₹", "INR", "RS", "CR", "DR"))):
                val, btype = parse_amount(p)
                if val is not None and active.get("balance") is None and active.get("debit") is not None:
                    active["balance"] = val
                    active["balance_type"] = btype
                elif val is not None and active.get("debit") is None and active.get("credit") is None:
                    if btype == "CR":
                        active["credit"] = abs(val)
                    else:
                        active["debit"] = abs(val)
                continue
            kept_narr.append(p)
        if kept_narr:
            active["narr_lines"].append(" ".join(kept_narr))

    def _parse_transaction_line_text(
        self, txt: str, page_num: int, row_idx: int, line_conf: float
    ) -> Transaction:
        date_m = INLINE_DATE_RE.match(txt)
        txn_date = normalize_date_str(date_m.group(1)) if date_m else ""
        rest = txt[date_m.end() :].strip() if date_m else txt

        # Check optional second date (Value Date)
        val_date = ""
        val_m = INLINE_DATE_RE.match(rest)
        if val_m:
            val_date = normalize_date_str(val_m.group(1))
            rest = rest[val_m.end() :].strip()

        # Extract trailing monetary tokens (1 to 3 tokens: e.g. [debit/credit, balance] or [debit, credit, balance])
        debit_val: Optional[float] = None
        credit_val: Optional[float] = None
        balance_val: Optional[float] = None
        bal_type = ""

        # Split tokens from right side that look like decimal monetary amounts or dashes
        tokens = rest.split()
        money_tokens: List[str] = []
        def _is_decimal_amount_token(tok: str) -> bool:
            if tok in {"-", "--"}:
                return True
            if not NUMERIC_AMOUNT_RE.match(tok):
                return False
            # Require a decimal point, currency symbol, or Cr/Dr tag so bare ref numbers aren't misread as amounts
            return "." in tok or any(sym in tok.upper() for sym in ("₹", "INR", "RS", "CR", "DR"))

        while tokens and (
            _is_decimal_amount_token(tokens[-1])
            or (
                len(tokens) >= 2
                and tokens[-1].upper().rstrip(".") in {"CR", "DR"}
                and _is_decimal_amount_token(tokens[-2])
            )
        ):
            if len(tokens) >= 2 and tokens[-1].upper().rstrip(".") in {"CR", "DR"} and _is_decimal_amount_token(tokens[-2]):
                tok = f"{tokens[-2]} {tokens[-1]}"
                tokens = tokens[:-2]
                money_tokens.insert(0, tok)
            else:
                money_tokens.insert(0, tokens.pop())
            if len(money_tokens) >= 3:
                break

        # Strip trailing currency code (e.g. 'INR', 'USD') left between narration and Debit/Credit
        if tokens and tokens[-1].upper() in {"INR", "USD", "EUR", "GBP", "AED"}:
            tokens.pop()

        if len(money_tokens) == 3:
            debit_val, _ = parse_amount(money_tokens[0])
            credit_val, _ = parse_amount(money_tokens[1])
            balance_val, bal_type = parse_amount(money_tokens[2])
        elif len(money_tokens) == 2:
            amt, amt_type = parse_amount(money_tokens[0])
            balance_val, bal_type = parse_amount(money_tokens[1])
            if amt is not None:
                if amt_type == "CR":
                    credit_val = amt
                elif amt_type == "DR":
                    debit_val = amt
                else:
                    # Will be refined during balance-delta postprocessing
                    debit_val = amt
        elif len(money_tokens) == 1:
            balance_val, bal_type = parse_amount(money_tokens[0])

        narr_text = " ".join(tokens).strip()
        return Transaction(
            id=str(uuid.uuid4())[:8],
            row_index=row_idx,
            page_num=page_num,
            transaction_date=txn_date,
            value_date=val_date,
            narration=narr_text,
            debit=debit_val,
            credit=credit_val,
            balance=balance_val,
            balance_type=bal_type,
            raw_lines=[txt],
            confidence=round(line_conf / 100.0, 2),
            ocr_confidence=line_conf,
        )

    def _is_repeated_header_line(self, line_text: str) -> bool:
        lower = line_text.lower()
        hits = sum(1 for tok in self.HEADER_SKIP_TOKENS if tok in lower)
        return hits >= 3

    def _postprocess_transactions(self, txns: List[Transaction]) -> List[Transaction]:
        """
        Enrich transactions with extracted UTR/Ref/Cheque IDs and resolve ambiguous
        single-amount Dr/Cr rows using ascending or descending balance progression.
        """
        # First pass: clean narration and populate reference numbers
        for idx, txn in enumerate(txns):
            txn.row_index = idx + 1
            txn.narration = clean_single_line_narration([txn.narration])
            ids = extract_identifiers_from_narration(txn.narration)

            if not txn.reference_number and txn.utr_number:
                txn.reference_number = txn.utr_number
            if not txn.reference_number and txn.transaction_id:
                txn.reference_number = txn.transaction_id
            if not txn.reference_number and ids.get("reference_number"):
                txn.reference_number = ids["reference_number"]
            if not txn.utr_number and ids.get("utr_number"):
                txn.utr_number = ids["utr_number"]
            if not txn.cheque_number and ids.get("cheque_number"):
                txn.cheque_number = ids["cheque_number"]

            txn.reference_number = sanitize_reference_string(txn.reference_number)

        # Detect ascending vs descending balance progression across consecutive rows
        asc_hits = 0
        desc_hits = 0
        for i in range(len(txns) - 1):
            b0 = txns[i].balance
            b1 = txns[i + 1].balance
            if b0 is None or b1 is None:
                continue
            d1 = txns[i + 1].debit or 0.0
            c1 = txns[i + 1].credit or 0.0
            if abs((b0 - d1 + c1) - b1) <= 0.05:
                asc_hits += 1
            d0 = txns[i].debit or 0.0
            c0 = txns[i].credit or 0.0
            if abs((b1 - d0 + c0) - b0) <= 0.05:
                desc_hits += 1
        is_descending = desc_hits > asc_hits

        # Second pass: resolve ambiguous single-amount Dr/Cr ONLY when not extracted from separate Dr/Cr columns
        # (So OD/CC accounts with separate Debit/Credit columns never get flipped by DR balance math!)
        for idx, txn in enumerate(txns):
            if txn.extra_fields.pop("_separate_dr_cr", False):
                continue
            if is_descending:
                if idx >= len(txns) - 1 or txn.balance is None or txns[idx + 1].balance is None:
                    continue
                older_bal = txns[idx + 1].balance
                curr_bal = txn.balance
                if txn.debit is not None and txn.credit is None:
                    amt = abs(txn.debit)
                    if abs((older_bal + amt) - curr_bal) <= 0.05 and abs((older_bal - amt) - curr_bal) > 0.05:
                        txn.credit = amt
                        txn.debit = None
                elif txn.credit is not None and txn.debit is None:
                    amt = abs(txn.credit)
                    if abs((older_bal - amt) - curr_bal) <= 0.05 and abs((older_bal + amt) - curr_bal) > 0.05:
                        txn.debit = amt
                        txn.credit = None
            else:
                if idx == 0 or txn.balance is None or txns[idx - 1].balance is None:
                    continue
                prev_bal = txns[idx - 1].balance
                curr_bal = txn.balance
                if txn.debit is not None and txn.credit is None:
                    amt = abs(txn.debit)
                    if abs((prev_bal + amt) - curr_bal) <= 0.05 and abs((prev_bal - amt) - curr_bal) > 0.05:
                        txn.credit = amt
                        txn.debit = None
                elif txn.credit is not None and txn.debit is None:
                    amt = abs(txn.credit)
                    if abs((prev_bal - amt) - curr_bal) <= 0.05 and abs((prev_bal + amt) - curr_bal) > 0.05:
                        txn.debit = amt
                        txn.credit = None

        return txns
