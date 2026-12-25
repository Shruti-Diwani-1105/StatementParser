"""Automatic Statement Structure and Column Boundary Detection Engine."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from backend.models import (
    ColumnBoundary,
    PageContent,
    PDFDocumentAnalysis,
    StructureDetectionResult,
    TextLine,
    TextWord,
)
from config.settings import load_bank_config

# Canonical header synonym map (lowercase normalized -> canonical field)
GLOBAL_HEADER_SYNONYMS: Dict[str, str] = {
    "date": "transaction_date",
    "date (value date)": "transaction_date",
    "gl. date": "transaction_date",
    "gl date": "transaction_date",
    "txn date": "transaction_date",
    "txn dt": "transaction_date",
    "tran date": "transaction_date",
    "trans date": "transaction_date",
    "transaction date": "transaction_date",
    "post date": "transaction_date",
    "posting date": "transaction_date",
    "booking date": "transaction_date",
    "entry date": "transaction_date",
    "date of transaction": "transaction_date",
    "txn. date": "transaction_date",
    "transaction dt": "transaction_date",
    "value dt": "value_date",
    "value date": "value_date",
    "val date": "value_date",
    "val. date": "value_date",
    "effect date": "value_date",
    "effective date": "value_date",
    "narration": "narration",
    "narrative": "narration",
    "description": "narration",
    "description / particulars": "narration",
    "particulars": "narration",
    "details": "narration",
    "transaction remarks": "narration",
    "transaction details": "narration",
    "transaction description": "narration",
    "tran particulars": "narration",
    "remarks": "narration",
    "details": "narration",
    "memo": "narration",
    "txn description": "narration",
    "chq./ref.no.": "reference_number",
    "chq/ref no": "reference_number",
    "chq / ref no.": "reference_number",
    "chq./ref. no.": "reference_number",
    "ref no./cheque no.": "reference_number",
    "ref/cheque no.": "reference_number",
    "cheque/reference no.": "reference_number",
    "cheque number": "reference_number",
    "cheque no": "reference_number",
    "cheque no.": "reference_number",
    "cheque details": "reference_number",
    "chq no": "reference_number",
    "chq.no.": "reference_number",
    "chq.no": "reference_number",
    "ref no": "reference_number",
    "ref. no.": "reference_number",
    "ref no.": "reference_number",
    "reference": "reference_number",
    "reference no": "reference_number",
    "ref/chq no": "reference_number",
    "chq/ref no": "reference_number",
    "cheque/ref no": "reference_number",
    "instrument no": "reference_number",
    "instrument no.": "reference_number",
    "instruments": "reference_number",
    "instrmnt number": "reference_number",
    "instrmnt no": "reference_number",
    "reference number": "reference_number",
    "utr": "utr_number",
    "utr no": "utr_number",
    "tran id": "transaction_id",
    "transaction id": "transaction_id",
    "tran type": "txn_type",
    "txn type": "txn_type",
    "dr/cr": "txn_type",
    "dr / cr": "txn_type",
    "cr/dr": "txn_type",
    "cr / dr": "txn_type",
    "debit/credit": "amount",
    "debit / credit": "amount",
    "type": "txn_type",
    "branch code": "branch_code",
    "br code": "branch_code",
    "init. br": "branch_code",
    "branch": "branch_code",
    "tr.br.": "branch_code",
    "tr. br.": "branch_code",
    "mode": "txn_mode",
    "tran mode": "txn_mode",
    "ccy": "currency",
    "curr": "currency",
    "currency": "currency",
    "withdrawal": "debit",
    "withdrawals": "debit",
    "withdrawal amt": "debit",
    "withdrawal amt.": "debit",
    "withdrawal amount": "debit",
    "withdrawal amount (inr)": "debit",
    "withdrawal (dr)": "debit",
    "withdrawal(dr)": "debit",
    "withdrawals(dr)": "debit",
    "debit": "debit",
    "debits": "debit",
    "debit(inr)": "debit",
    "debit (inr)": "debit",
    "debit amt": "debit",
    "debit amount": "debit",
    "transaction debit amount": "debit",
    "withdra wal (dr)": "debit",
    "withdra wal": "debit",
    "increased by": "debit",
    "dr amount": "debit",
    "dr amt": "debit",
    "paid out": "debit",
    "money out": "debit",
    "dr": "debit",
    "deposit": "credit",
    "deposits": "credit",
    "deposit amt": "credit",
    "deposit amt.": "credit",
    "deposit amount": "credit",
    "deposit amount (inr)": "credit",
    "deposit (cr)": "credit",
    "deposit(cr)": "credit",
    "deposits(cr)": "credit",
    "credit": "credit",
    "credits": "credit",
    "credit(inr)": "credit",
    "credit (inr)": "credit",
    "credit amt": "credit",
    "credit amount": "credit",
    "transaction credit amount": "credit",
    "decreased by": "credit",
    "cr amount": "credit",
    "cr amt": "credit",
    "paid in": "credit",
    "money in": "credit",
    "cr": "credit",
    "amount": "amount",
    "amount (inr)": "amount",
    "txn amount": "amount",
    "transaction amount": "amount",
    "closing balance": "balance",
    "closing bal": "balance",
    "balance": "balance",
    "bal.": "balance",
    "bal": "balance",
    "balance (inr)": "balance",
    "balance(inr)": "balance",
    "running balance": "balance",
    "ledger balance": "balance",
    "available balance": "balance",
    "total amount dr/cr": "balance",
    "total amount": "balance",
    "transaction posted date": "ignore_posted_date",
    "s no.": "serial_no",
    "sr no": "serial_no",
    "sl no": "serial_no",
}

DATE_TOKEN_RE = re.compile(
    r"^(?:\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{1,2}[-/.\s]*[A-Za-z]{3,9},?[-/.\s]*\d{2,4}|[A-Za-z]{3,9}\s*\d{1,2},?\s+\d{2,4}|\d{4}[-/.]\d{1,2}[-/.]\d{1,2})$",
    re.I,
)
AMOUNT_TOKEN_RE = re.compile(r"^-?(?:₹|INR|Rs\.?)?\s*\d{1,3}(?:,\d{2,3})*(?:\.\d{1,2})?(?:\s*(?:Cr|Dr))?$", re.I)


def _normalize_header_phrase(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text.strip().lower())
    return cleaned


def _split_glued_words(words: List[TextWord]) -> List[TextWord]:
    """Split CamelCase or punctuation-glued header words (e.g. 'CodeDebit', '(INR)Deposit') into TextWords."""
    out: List[TextWord] = []
    for w in words:
        normalized = re.sub(r"([a-z])([A-Z])", r"\1 \2", w.text)
        normalized = re.sub(r"(\))([A-Za-z])", r"\1 \2", normalized)
        split_tokens = normalized.split()
        if len(split_tokens) > 1 and len(w.text) > 5:
            total_len = max(1, len(w.text))
            span = w.x1 - w.x0
            cursor = w.x0
            for tok in split_tokens:
                w_frac = len(tok) / total_len
                nx1 = cursor + span * w_frac
                out.append(
                    TextWord(
                        text=tok,
                        x0=round(cursor, 2),
                        y0=w.y0,
                        x1=round(nx1, 2),
                        y1=w.y1,
                        page_num=w.page_num,
                        confidence=w.confidence,
                        source=w.source,
                    )
                )
                cursor = nx1
            continue
        out.append(w)
    return out


def _group_header_words(
    words: List[TextWord],
    synonyms: Optional[Dict[str, str]] = None,
    gap_threshold: float = 5.5,
) -> List[Tuple[str, float, float]]:
    """
    Cluster adjacent words on a header line into column label chunks using horizontal gaps
    and greedy phrase matching against known header synonyms so touching columns stay distinct.
    Returns list of (phrase, x0, x1).
    """
    if not words:
        return []

    clean_words = _split_glued_words(words)
    sorted_w = sorted(clean_words, key=lambda w: w.x0)

    if synonyms:
        # First pass: greedy multi-word synonym matching (up to 4 words) when words are close
        chunks: List[Tuple[str, float, float]] = []
        i = 0
        n = len(sorted_w)
        while i < n:
            matched_len = 0
            for span_len in (4, 3, 2, 1):
                if i + span_len > n:
                    continue
                sub = sorted_w[i : i + span_len]
                # Ensure words inside a multi-word header don't jump a huge horizontal gap
                has_big_gap = any(
                    (sub[k + 1].x0 - sub[k].x1) > max(12.0, (sub[k].y1 - sub[k].y0) * 1.6)
                    for k in range(span_len - 1)
                )
                if has_big_gap:
                    continue
                candidate = _normalize_header_phrase(" ".join(w.text for w in sub))
                cand_stripped = re.sub(r"[.:]+$", "", candidate).strip()
                cand_compact_slash = re.sub(r"\s*/\s*", "/", cand_stripped)
                if candidate in synonyms or cand_stripped in synonyms or cand_compact_slash in synonyms:
                    chunks.append(
                        (
                            " ".join(w.text for w in sub),
                            min(w.x0 for w in sub),
                            max(w.x1 for w in sub),
                        )
                    )
                    matched_len = span_len
                    break
            if matched_len:
                i += matched_len
            else:
                # Group unmatched adjacent words by tight gap
                grp = [sorted_w[i]]
                i += 1
                while i < n:
                    prev = grp[-1]
                    nxt = sorted_w[i]
                    font_h = max(6.0, prev.y1 - prev.y0)
                    if (nxt.x0 - prev.x1) <= max(gap_threshold, font_h * 0.65):
                        # Stop if nxt itself starts a known synonym
                        if _normalize_header_phrase(nxt.text) in synonyms:
                            break
                        grp.append(nxt)
                        i += 1
                    else:
                        break
                chunks.append(
                    (
                        " ".join(w.text for w in grp),
                        min(w.x0 for w in grp),
                        max(w.x1 for w in grp),
                    )
                )
        return chunks

    groups: List[List[TextWord]] = [[sorted_w[0]]]
    for w in sorted_w[1:]:
        prev = groups[-1][-1]
        gap = w.x0 - prev.x1
        font_h = max(6.0, prev.y1 - prev.y0)
        adaptive_gap = max(gap_threshold, font_h * 0.7)
        if gap <= adaptive_gap:
            groups[-1].append(w)
        else:
            groups.append([w])

    result: List[Tuple[str, float, float]] = []
    for grp in groups:
        phrase = " ".join(w.text for w in grp)
        result.append((phrase, min(w.x0 for w in grp), max(w.x1 for w in grp)))
    return result


class StructureDetector:
    """Detects transaction table headers, column boundaries, and field mappings."""

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.config = config or load_bank_config()

    def detect_structure_for_page(
        self, page: PageContent, bank_code: str = "GENERIC"
    ) -> Optional[StructureDetectionResult]:
        """Detect table structure and header_y on a single page (used for per-page calibration)."""
        bank_aliases = (
            self.config.get("banks", {}).get(bank_code, {}).get("header_aliases", {})
        )
        synonyms = {**GLOBAL_HEADER_SYNONYMS, **{k.lower(): v for k, v in bank_aliases.items()}}
        res = self._detect_header_on_page(page, synonyms)
        if res and len(res.columns) >= 4:
            return res
        return None

    def detect_structure(
        self, doc_analysis: PDFDocumentAnalysis, bank_code: str = "GENERIC"
    ) -> StructureDetectionResult:
        bank_aliases = (
            self.config.get("banks", {}).get(bank_code, {}).get("header_aliases", {})
        )
        synonyms = {**GLOBAL_HEADER_SYNONYMS, **{k.lower(): v for k, v in bank_aliases.items()}}

        # Try coordinate header detection across first 3 pages
        for page in doc_analysis.pages[:3]:
            header_res = self._detect_header_on_page(page, synonyms)
            if header_res and len(header_res.columns) >= 4:
                return header_res

        # Fallback: infer column zones from actual transaction-like rows
        for page in doc_analysis.pages[:3]:
            inferred = self._infer_structure_from_rows(page)
            if inferred and len(inferred.columns) >= 3:
                return inferred

        # Last-resort default column layout
        return StructureDetectionResult(
            columns=[],
            detected_fields=["transaction_date", "narration", "reference_number", "debit", "credit", "balance"],
            confidence=0.3,
            detection_method="heuristic",
            has_separate_dr_cr=True,
        )

    def _match_field(self, phrase: str, synonyms: Dict[str, str]) -> Optional[str]:
        norm = _normalize_header_phrase(phrase)
        if norm in synonyms:
            return synonyms[norm]

        # Strip trailing punctuation / parenthetical units like (inr)
        norm_stripped = re.sub(r"[.:]+$", "", norm).strip()
        if norm_stripped in synonyms:
            return synonyms[norm_stripped]

        # Fuzzy substring match for OCR-noisy headers
        if "narration" in norm or "narrative" in norm or "particular" in norm or "remark" in norm or "description" in norm or "details" in norm:
            return "narration"
        if ("value" in norm or "effect" in norm or norm.startswith("val")) and ("dt" in norm or "date" in norm):
            return "value_date"
        if "date" in norm or norm in ("dt", "txn dt"):
            return "transaction_date"
        if "chq" in norm or "cheque" in norm or "ref" in norm or "instrument" in norm or "sequence" in norm:
            return "reference_number"
        if "utr" in norm:
            return "utr_number"
        if "branch" in norm or "init. br" in norm:
            return "branch_code"
        if ("withdraw" in norm or "debit" in norm) and ("deposit" in norm or "credit" in norm):
            return "amount"
        if "withdraw" in norm or "debit" in norm or "paid out" in norm or norm in ("dr", "dr.", "dr amount", "dr amt"):
            return "debit"
        if "deposit" in norm or "credit" in norm or "paid in" in norm or norm in ("cr", "cr.", "cr amount", "cr amt"):
            return "credit"
        if re.sub(r"\s*/\s*", "/", norm) in ("dr/cr", "cr/dr", "tran type", "txn type", "type"):
            return "txn_type"
        if norm in ("ccy", "curr", "currency"):
            return "currency"
        if "balance" in norm or norm in ("bal", "bal.", "closing bal"):
            return "balance"
        if "amount" in norm:
            return "amount"
        return None

    def _detect_header_on_page(
        self, page: PageContent, synonyms: Dict[str, str]
    ) -> Optional[StructureDetectionResult]:
        if not page.lines:
            return None

        best_candidate: Optional[Tuple[int, float, List[ColumnBoundary], float]] = None

        for idx, line in enumerate(page.lines):
            # Also try merging with immediately following line if header wraps onto 2 lines
            chunks = _group_header_words(line.words, synonyms=synonyms)
            matched = self._map_chunks_to_columns(chunks, synonyms)

            # Check 2-line header combination (e.g. 'Transaction\nDate', 'Value\nDate', 'Credit\nAmt')
            if idx + 1 < len(page.lines):
                next_line = page.lines[idx + 1]
                next_starts_date = bool(
                    re.search(r"^\s*(?:\W{0,4}\s*)?\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}", next_line.text)
                )
                if not next_starts_date and (next_line.y0 - line.y1) <= 22.0 and len(next_line.words) <= 18:
                    merged_chunks = self._merge_two_line_header(line.words, next_line.words, synonyms)
                    merged_matched = self._map_chunks_to_columns(merged_chunks, synonyms)
                    merged_fields = {c.field_name for c in merged_matched}
                    orig_fields = {c.field_name for c in matched}
                    if len(merged_matched) > len(matched) or (
                        "transaction_date" in merged_fields and "transaction_date" not in orig_fields
                    ):
                        matched = merged_matched
                        y_bottom = next_line.y1
                    else:
                        y_bottom = line.y1
                else:
                    y_bottom = line.y1
            else:
                y_bottom = line.y1

            fields = {c.field_name for c in matched}
            has_date = "transaction_date" in fields
            has_money = bool(fields & {"debit", "credit", "balance", "amount"})
            if len(matched) >= 4 and (has_date or has_money):
                score = len(matched) + (1.5 if has_date else 0.0) + (1.5 if has_money else 0.0)
                if page.height > 0 and y_bottom > page.height * 0.85:
                    score -= 3.0
                score_int = int(round(score * 10))
                if best_candidate is None or score_int > best_candidate[0]:
                    best_candidate = (score_int, y_bottom, matched, line.confidence)

        if not best_candidate:
            return None

        _, header_y, raw_cols, line_conf = best_candidate
        boundaries = self._expand_column_boundaries(raw_cols, page.width)
        boundaries = self._refine_numeric_boundaries_from_rows(page, header_y, boundaries)
        detected_fields = [c.field_name for c in boundaries]
        has_sep = ("debit" in detected_fields) or ("credit" in detected_fields)

        return StructureDetectionResult(
            columns=boundaries,
            header_y=header_y,
            header_page=page.page_num,
            detected_fields=detected_fields,
            confidence=round(min(0.98, 0.55 + 0.07 * len(boundaries)) * (line_conf / 100.0), 2),
            detection_method="coordinate",
            has_separate_dr_cr=has_sep,
        )

    @staticmethod
    def _merge_two_line_header(
        words1: List[TextWord], words2: List[TextWord], synonyms: Optional[Dict[str, str]] = None
    ) -> List[Tuple[str, float, float]]:
        chunks1 = _group_header_words(words1, synonyms=synonyms)
        chunks2 = _group_header_words(words2, synonyms=synonyms)
        combined: List[Tuple[str, float, float]] = []
        used2 = set()

        for text1, x0_1, x1_1 in chunks1:
            c1 = (x0_1 + x1_1) / 2.0
            merged_text = text1
            nx0, nx1 = x0_1, x1_1
            for j, (text2, x0_2, x1_2) in enumerate(chunks2):
                if j in used2:
                    continue
                c2 = (x0_2 + x1_2) / 2.0
                if abs(c1 - c2) <= 35.0 or (max(x0_1, x0_2) < min(x1_1, x1_2)):
                    merged_text = f"{merged_text} {text2}"
                    nx0 = min(nx0, x0_2)
                    nx1 = max(nx1, x1_2)
                    used2.add(j)
            combined.append((merged_text, nx0, nx1))

        for j, item in enumerate(chunks2):
            if j not in used2:
                combined.append(item)
        combined.sort(key=lambda item: item[1])
        return combined

    def _map_chunks_to_columns(
        self, chunks: List[Tuple[str, float, float]], synonyms: Dict[str, str]
    ) -> List[ColumnBoundary]:
        cols: List[ColumnBoundary] = []
        seen_fields = set()
        for idx, (phrase, x0, x1) in enumerate(chunks):
            field = self._match_field(phrase, synonyms)
            if not field:
                continue
            # Avoid duplicating same field except when header splits debit/credit cleanly
            if field in seen_fields:
                continue
            seen_fields.add(field)
            cols.append(
                ColumnBoundary(
                    field_name=field,
                    header_text=phrase,
                    x0=x0,
                    x1=x1,
                    column_index=idx,
                    confidence=0.9,
                )
            )
        cols.sort(key=lambda c: c.x0)
        for i, col in enumerate(cols):
            col.column_index = i
        return cols

    @staticmethod
    def _expand_column_boundaries(cols: List[ColumnBoundary], page_width: float) -> List[ColumnBoundary]:
        """
        Convert tight header label bounding boxes into contiguous horizontal column zones
        using midpoints between adjacent columns. Numeric right-aligned columns (debit/credit/balance)
        extend slightly leftward from their right edge, while narration claims the widest middle span.
        """
        if not cols:
            return []
        expanded: List[ColumnBoundary] = []
        for i, col in enumerate(cols):
            if i == 0:
                left = 0.0
            else:
                prev = cols[i - 1]
                if prev.field_name == "narration":
                    # Narration is left-aligned and spans across the space up to just before the next column
                    if col.field_name in {"debit", "credit", "balance", "amount"}:
                        left = max(prev.x1 + 10.0, col.x0 - 20.0)
                    else:
                        left = max(prev.x1 + 8.0, col.x0 - 10.0)
                elif col.field_name in {"debit", "credit", "balance", "amount"} and prev.field_name in {"debit", "credit"}:
                    # Right-aligned numeric columns: align boundary just past previous column's right edge
                    left = max(prev.x1 + 2.0, (prev.x1 + col.x0) / 2.0)
                else:
                    left = (prev.x1 + col.x0) / 2.0

            if i == len(cols) - 1:
                right = max(page_width, col.x1 + 40.0)
            else:
                nxt = cols[i + 1]
                if col.field_name == "narration":
                    if nxt.field_name in {"debit", "credit", "balance", "amount"}:
                        right = max(col.x1 + 10.0, nxt.x0 - 20.0)
                    else:
                        right = max(col.x1 + 8.0, nxt.x0 - 10.0)
                elif nxt.field_name in {"debit", "credit", "balance", "amount"} and col.field_name in {"debit", "credit"}:
                    right = max(col.x1 + 2.0, (col.x1 + nxt.x0) / 2.0)
                else:
                    right = (col.x1 + nxt.x0) / 2.0

            expanded.append(
                ColumnBoundary(
                    field_name=col.field_name,
                    header_text=col.header_text,
                    x0=round(left, 2),
                    x1=round(max(left + 10.0, right), 2),
                    column_index=i,
                    confidence=col.confidence,
                )
            )
        return expanded

    @staticmethod
    def _refine_numeric_boundaries_from_rows(
        page: PageContent, header_y: float, boundaries: List[ColumnBoundary]
    ) -> List[ColumnBoundary]:
        """
        Refine debit/credit/balance column boundaries using actual monetary token positions
        in rows below the header so wide numbers never cross header midpoints.
        """
        idx_map = {c.field_name: i for i, c in enumerate(boundaries)}
        if "balance" not in idx_map or ("debit" not in idx_map and "credit" not in idx_map):
            return boundaries

        bal_idx = idx_map["balance"]
        money_start_idx = min(
            idx_map[k] for k in ("debit", "credit", "amount", "balance") if k in idx_map
        )
        zone_left = boundaries[money_start_idx].x0 - 25.0

        bal_x0s: List[float] = []
        non_bal_tokens: List[Tuple[float, float, float]] = []
        dash_tokens: List[Tuple[float, float, float]] = []

        for line in page.lines:
            if line.y0 <= header_y:
                continue
            row_money: List[TextWord] = [
                w
                for w in sorted(line.words, key=lambda item: item.x0)
                if w.x0 >= zone_left
                and "." in w.text
                and AMOUNT_TOKEN_RE.match(w.text)
            ]
            if len(row_money) >= 2:
                bal_w = row_money[-1]
                bal_x0s.append(bal_w.x0)
                for w in row_money[:-1]:
                    non_bal_tokens.append((w.x0, w.x1, w.center_x))
                for w in line.words:
                    if w.text in {"-", "--"} and zone_left <= w.x0 < bal_w.x0 - 4.0:
                        dash_tokens.append((w.x0, w.x1, w.center_x))

        # 1. Refine boundary between last non-balance monetary column and balance
        if bal_x0s and non_bal_tokens and bal_idx > 0:
            min_bal_x0 = min(bal_x0s)
            left_non_bal = [t for t in non_bal_tokens if t[1] < min_bal_x0 - 2.0]
            if left_non_bal:
                max_non_bal_x1 = max(t[1] for t in left_non_bal)
                split_x = round((max_non_bal_x1 + min_bal_x0) / 2.0, 2)
                prev_col = boundaries[bal_idx - 1]
                if split_x > prev_col.x0 + 10.0:
                    prev_col.x1 = split_x
                    boundaries[bal_idx].x0 = split_x

        # 2. Refine boundary between adjacent debit and credit columns when two data clusters exist
        if "debit" in idx_map and "credit" in idx_map:
            dr_idx = idx_map["debit"]
            cr_idx = idx_map["credit"]
            if abs(cr_idx - dr_idx) == 1 and len(non_bal_tokens) >= 2:
                left_idx = min(dr_idx, cr_idx)
                right_idx = max(dr_idx, cr_idx)
                span_left = boundaries[left_idx].x0
                span_right = boundaries[right_idx].x1

                span_tokens = sorted(
                    (
                        t for t in non_bal_tokens
                        if span_left - 5.0 <= t[2] <= span_right + 5.0
                    ),
                    key=lambda item: item[1],
                )
                span_dashes = [
                    d for d in dash_tokens
                    if span_left - 5.0 <= d[2] <= span_right + 5.0
                ]

                best_gap = 0.0
                best_split: Optional[float] = None
                for k in range(len(span_tokens) - 1):
                    left_max_x1 = max(t[1] for t in span_tokens[: k + 1])
                    right_min_x0 = min(t[0] for t in span_tokens[k + 1 :])
                    x1_gap = span_tokens[k + 1][1] - span_tokens[k][1]
                    # Only split between two genuine non-overlapping clusters (not wide vs narrow inside 1 column)
                    if x1_gap >= 18.0 and left_max_x1 + 4.0 <= right_min_x0:
                        # Include adjacent placeholder '-' dashes on their respective sides
                        left_dashes = [d[1] for d in span_dashes if d[1] <= right_min_x0 - 4.0]
                        right_dashes = [d[0] for d in span_dashes if d[0] >= left_max_x1 + 4.0]
                        adj_left_x1 = max([left_max_x1, *left_dashes]) if left_dashes else left_max_x1
                        adj_right_x0 = min([right_min_x0, *right_dashes]) if right_dashes else right_min_x0
                        if adj_left_x1 + 2.0 <= adj_right_x0:
                            cand = (adj_left_x1 + adj_right_x0) / 2.0
                            if span_left + 8.0 < cand < span_right - 8.0 and x1_gap > best_gap:
                                best_gap = x1_gap
                                best_split = cand

                # Fallback when a page only has numbers in one column and '-' placeholders in the other
                if best_split is None and span_tokens and span_dashes:
                    c_min_x0 = min(t[0] for t in span_tokens)
                    c_max_x1 = max(t[1] for t in span_tokens)
                    left_dashes = [d[1] for d in span_dashes if d[1] <= c_min_x0 - 4.0]
                    right_dashes = [d[0] for d in span_dashes if d[0] >= c_max_x1 + 4.0]
                    if left_dashes and not right_dashes:
                        cand = (max(left_dashes) + c_min_x0) / 2.0
                        if span_left + 8.0 < cand < span_right - 8.0:
                            best_split = cand
                    elif right_dashes and not left_dashes:
                        cand = (c_max_x1 + min(right_dashes)) / 2.0
                        if span_left + 8.0 < cand < span_right - 8.0:
                            best_split = cand

                if best_split is not None:
                    boundaries[left_idx].x1 = round(best_split, 2)
                    boundaries[right_idx].x0 = round(best_split, 2)

        return boundaries

    def _infer_structure_from_rows(self, page: PageContent) -> Optional[StructureDetectionResult]:
        """Fallback structure detection by inspecting date and right-aligned number x-coordinates."""
        date_x: List[Tuple[float, float]] = []
        amount_clusters: List[float] = []

        for line in page.lines:
            if not line.words:
                continue
            matched_date: Optional[Tuple[float, float]] = None
            for w_idx in range(min(4, len(line.words))):
                w = line.words[w_idx]
                if w.x0 > (page.width or 595.0) * 0.42:
                    break
                if DATE_TOKEN_RE.match(w.text):
                    matched_date = (w.x0, w.x1)
                    break
                # Check 2-3 word date phrases such as "March31, 2026", "May 11, 2025", or "11 May 2025"
                if w_idx + 1 < len(line.words):
                    phrase2 = f"{line.words[w_idx].text} {line.words[w_idx + 1].text}"
                    if DATE_TOKEN_RE.match(phrase2):
                        matched_date = (line.words[w_idx].x0, line.words[w_idx + 1].x1)
                        break
                if w_idx + 2 < len(line.words):
                    phrase3 = f"{line.words[w_idx].text} {line.words[w_idx + 1].text} {line.words[w_idx + 2].text}"
                    if DATE_TOKEN_RE.match(phrase3):
                        matched_date = (line.words[w_idx].x0, line.words[w_idx + 2].x1)
                        break
            if matched_date:
                date_x.append(matched_date)
                for w in line.words:
                    if w.x0 > matched_date[1] and AMOUNT_TOKEN_RE.match(w.text) and "." in w.text:
                        amount_clusters.append(w.x1)

        if len(date_x) < 2:
            return None

        avg_date_x0 = sum(x[0] for x in date_x) / len(date_x)
        avg_date_x1 = sum(x[1] for x in date_x) / len(date_x)
        page_w = max(page.width, 595.0)
        date_left = max(0.0, avg_date_x0 - 8.0) if avg_date_x0 > 55.0 else 0.0
        cols: List[ColumnBoundary] = []
        if date_left > 25.0:
            cols.append(ColumnBoundary("reference_number", "Ref", 0.0, date_left, len(cols), 0.6))
        cols.extend(
            [
                ColumnBoundary("transaction_date", "Date", date_left, avg_date_x1 + 14.0, len(cols), 0.7),
                ColumnBoundary("narration", "Narration", avg_date_x1 + 14.0, page_w * 0.62, len(cols) + 1, 0.65),
                ColumnBoundary("debit", "Debit", page_w * 0.62, page_w * 0.75, len(cols) + 2, 0.6),
                ColumnBoundary("credit", "Credit", page_w * 0.75, page_w * 0.87, len(cols) + 3, 0.6),
                ColumnBoundary("balance", "Balance", page_w * 0.87, page_w, len(cols) + 4, 0.65),
            ]
        )
        return StructureDetectionResult(
            columns=cols,
            header_y=None,
            header_page=page.page_num,
            detected_fields=[c.field_name for c in cols],
            confidence=0.55,
            detection_method="heuristic",
            has_separate_dr_cr=True,
        )
