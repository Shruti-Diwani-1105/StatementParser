"""Automatic Bank Detection Engine using multi-signal scoring."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from backend.models import BankDetectionResult, PDFDocumentAnalysis
from config.settings import load_bank_config

IFSC_REGEX = re.compile(r"\b([A-Z]{4}0[A-Z0-9]{6})\b")
ACCOUNT_REGEX = re.compile(
    r"(?:Account\s*(?:No|Number|#)|A/c\s*(?:No|Number)?)\s*[:\-]?\s*([X*\d]{6,20})",
    re.IGNORECASE,
)
PERIOD_REGEX = re.compile(
    r"(?:Statement\s*(?:Period|From)|Period|From)\s*[:\-]?\s*"
    r"(\d{1,2}[-/][A-Za-z0-9]{2,3}[-/]\d{2,4}\s*(?:to|-)\s*\d{1,2}[-/][A-Za-z0-9]{2,3}[-/]\d{2,4})",
    re.IGNORECASE,
)


TRANSFER_NARR_RE = re.compile(
    r"(?:\b(?:NEFT|RTGS|IMPS|UPI|ACH|NACH|ECS|CLG|MB|ATM)\b|^\s*(?:\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|[A-Za-z]{3,9}\s*\d{1,2},?\s+\d{4}))",
    re.IGNORECASE,
)


def mask_account_number(raw_acct: str) -> str:
    cleaned = re.sub(r"\s+", "", raw_acct)
    if len(cleaned) <= 4:
        return "XXXX"
    return ("X" * (len(cleaned) - 4)) + cleaned[-4:]


class BankDetector:
    """Identifies the issuing bank from statement text, IFSC codes, headers, and layout rules."""

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.config = config or load_bank_config()
        self.banks: Dict[str, Any] = self.config.get("banks", {})

    @staticmethod
    def _extract_non_txn_header_text(raw_text: str) -> str:
        """
        Keep only statement header / metadata / footer lines (excluding transaction transfer lines)
        so beneficiary IFSCs and bank names inside NEFT/RTGS/UPI narrations never hijack bank detection.
        """
        if not raw_text:
            return ""
        kept: List[str] = []
        seen_txn_table = False
        for line in raw_text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            looks_like_txn = bool(TRANSFER_NARR_RE.search(stripped))
            if not seen_txn_table:
                if re.match(
                    r"^\s*(?:\W{0,4}\s*)?(?:\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{1,2}[-\s][A-Za-z]{3,9}[-\s]\d{2,4}|[A-Za-z]{3,9}\s*\d{1,2},?\s+\d{4})",
                    stripped,
                ):
                    seen_txn_table = True
                    continue
                if not looks_like_txn:
                    kept.append(stripped)
            else:
                # Include bottom footer / page-banner / registered office lines (never transfer narration lines)
                low = stripped.lower()
                is_transfer_cont = bool(
                    re.match(r"^(?:TO|BY|TRANSFER|NEFT|RTGS|IMPS|UPI)\b", stripped, re.IGNORECASE)
                    or "transfer to " in low
                    or "transfer from " in low
                )
                is_footer_banner = bool(
                    "http://" in low
                    or "https://" in low
                    or re.search(r"\bpage\s+\d+\b", low)
                    or any(
                        k in low
                        for k in (
                            "registered office",
                            "corporate office",
                            "customer account ledger",
                            "statement of account",
                            "bank of baroda",
                            "bankofbaroda",
                            "ifsc",
                        )
                    )
                )
                if not looks_like_txn and not is_transfer_cont and is_footer_banner:
                    kept.append(stripped)
        return "\n".join(kept)

    def detect_from_analysis(self, doc_analysis: PDFDocumentAnalysis) -> BankDetectionResult:
        # Use non-transaction header/footer text from Page 1 (before transaction rows begin)
        page1_text = doc_analysis.pages[0].raw_text if doc_analysis.pages else ""
        header_only = self._extract_non_txn_header_text(page1_text) or page1_text[:1200]
        full_text = doc_analysis.full_text
        return self.detect_from_text(full_text, header_text=header_only)

    def detect_from_text(self, full_text: str, header_text: str = "") -> BankDetectionResult:
        if not full_text.strip():
            return BankDetectionResult(
                bank_code="GENERIC",
                bank_name=self.banks.get("GENERIC", {}).get("display_name", "Unknown / Generic Bank"),
                confidence=0.0,
                signals=["No text available for detection"],
            )

        upper_full = full_text.upper()
        raw_header = header_text if header_text else self._extract_non_txn_header_text(full_text[:2500]) or full_text[:1200]
        clean_header = self._extract_non_txn_header_text(raw_header) or raw_header
        upper_header = clean_header.upper()

        # Extract statement-level metadata (without storing sensitive full account numbers)
        # Prefer IFSC from non-transaction header lines so beneficiary IFSCs inside narrations never hijack bank detection
        header_ifsc_match = IFSC_REGEX.search(upper_header)
        ifsc_match = header_ifsc_match or IFSC_REGEX.search(upper_full)
        ifsc_found = ifsc_match.group(1) if ifsc_match else None
        header_ifsc = header_ifsc_match.group(1) if header_ifsc_match else None

        acct_match = ACCOUNT_REGEX.search(full_text)
        acct_masked = mask_account_number(acct_match.group(1)) if acct_match else None

        period_match = PERIOD_REGEX.search(full_text)
        statement_period = period_match.group(1).strip() if period_match else None

        # Precompute longest matching IFSC prefix among all banks (e.g. BARB0BGGB > BARB)
        ifsc_matches_len: Dict[str, int] = {}
        if header_ifsc:
            for bcode, bmeta in self.banks.items():
                if bcode == "GENERIC":
                    continue
                pref = (bmeta.get("ifsc_prefix") or "").upper()
                if pref and header_ifsc.startswith(pref):
                    ifsc_matches_len[bcode] = len(pref)
        max_ifsc_pref_len = max(ifsc_matches_len.values(), default=0)

        # If header explicitly names a distinct co-operative/mercantile/gramin/sahakari bank,
        # do not let a sponsor-bank IFSC prefix (e.g. UTIB0SMMCB1 on Mandvi Mercantile) hijack detection.
        header_other_bank_match = re.search(
            r"\b[A-Z][A-Z\s&.\-]{2,50}?(?:CO-?\s*OP(?:\.|ERATIVE)?|MERCANTILE|SAHAKARI|GRAMIN|NAGRIK)(?:\s+BANK(?:\s+LTD\.?)?)?\b",
            upper_header,
        )
        header_other_bank_name = header_other_bank_match.group(0) if header_other_bank_match else ""

        scores: Dict[str, float] = {}
        matched_signals: Dict[str, List[str]] = {}

        for bank_code, meta in self.banks.items():
            if bank_code == "GENERIC":
                continue

            score = 0.0
            signals: List[str] = []

            # Skip sponsor-bank IFSC match when header names a different co-op/mercantile/gramin bank
            bank_matches_header_other = bool(
                header_other_bank_name
                and any(kw.upper() in header_other_bank_name for kw in meta.get("keywords", []) if len(kw.strip()) > 4)
            )
            allow_ifsc_match = (not header_other_bank_name) or bank_matches_header_other

            # 1. IFSC prefix match in header metadata (longest specific prefix wins)
            ifsc_prefix = (meta.get("ifsc_prefix") or "").upper()
            if allow_ifsc_match and ifsc_matches_len.get(bank_code, 0) == max_ifsc_pref_len and max_ifsc_pref_len > 0:
                score += 0.50 if max_ifsc_pref_len >= 6 else 0.45
                signals.append(f"Header IFSC match ({ifsc_prefix})")
            elif allow_ifsc_match and ifsc_prefix and len(ifsc_prefix) >= 4 and re.search(rf"\b{re.escape(ifsc_prefix)}0[A-Z0-9]{{6}}\b", upper_header):
                score += 0.40
                signals.append(f"Header IFSC pattern ({ifsc_prefix}...)")

            # 2. Bank name / brand keyword matching (word-bounded for short acronyms)
            for kw in meta.get("keywords", []):
                kw_upper = kw.upper().strip()
                if not kw_upper:
                    continue
                if len(kw_upper) <= 5:
                    pat_kw = re.compile(rf"\b{re.escape(kw_upper)}\b")
                    in_header = bool(pat_kw.search(upper_header))
                    in_full = bool(pat_kw.search(upper_full))
                else:
                    in_header = kw_upper in upper_header
                    in_full = kw_upper in upper_full

                if in_header:
                    score += 0.30
                    signals.append(f"Header keyword: {kw}")
                elif in_full:
                    score += 0.08
                    signals.append(f"Body keyword: {kw}")

            # 3. Bank-specific regex patterns (IFSC regexes restricted to header metadata only)
            for pat in meta.get("regex_patterns", []):
                try:
                    is_ifsc_pat = ("0[" in pat or "0\\d" in pat)
                    if is_ifsc_pat and not allow_ifsc_match:
                        continue
                    if re.search(pat, clean_header, re.IGNORECASE):
                        score += 0.22
                        signals.append(f"Header pattern: {pat}")
                    elif not is_ifsc_pat and re.search(pat, full_text, re.IGNORECASE):
                        score += 0.08
                        signals.append(f"Body pattern: {pat}")
                except re.error:
                    continue

            # 4. Header column alias hits (supporting tie-breaking only, cannot detect bank alone)
            header_aliases = meta.get("header_aliases", {})
            alias_hits = sum(1 for alias in header_aliases if alias.upper() in upper_full)
            if alias_hits >= 3:
                bonus = min(0.20, alias_hits * 0.04)
                score += bonus
                signals.append(f"Matched {alias_hits} column headers")

            if score > 0:
                scores[bank_code] = min(0.99, score)
                matched_signals[bank_code] = signals

        if not scores:
            return BankDetectionResult(
                bank_code="GENERIC",
                bank_name=self.banks.get("GENERIC", {}).get("display_name", "Unknown / Generic Bank"),
                confidence=0.25,
                signals=["No bank-specific signature matched; using Generic Parser"],
                ifsc_found=ifsc_found,
                account_number_masked=acct_masked,
                statement_period=statement_period,
            )

        best_code, best_score = max(scores.items(), key=lambda kv: kv[1])

        # Require at least one bank-specific signal (not just generic table column headers)
        best_signals = matched_signals.get(best_code, [])
        has_specific_signal = any(not s.startswith("Matched ") for s in best_signals)
        if not has_specific_signal:
            return BankDetectionResult(
                bank_code="GENERIC",
                bank_name=self.banks.get("GENERIC", {}).get("display_name", "Unknown / Generic Bank"),
                confidence=round(min(0.25, best_score), 2),
                signals=["Only generic column headers matched; falling back to Generic Parser"],
                ifsc_found=ifsc_found,
                account_number_masked=acct_masked,
                statement_period=statement_period,
            )

        # Check ambiguity: if top two are very close, reduce confidence (never increase it)
        sorted_scores = sorted(scores.values(), reverse=True)
        if len(sorted_scores) > 1 and (sorted_scores[0] - sorted_scores[1]) < 0.12:
            best_score = max(0.20, best_score - 0.15)

        if best_score < 0.30:
            return BankDetectionResult(
                bank_code="GENERIC",
                bank_name=self.banks.get("GENERIC", {}).get("display_name", "Unknown / Generic Bank"),
                confidence=round(best_score, 2),
                signals=["Low confidence bank match; falling back to Generic Parser"],
                ifsc_found=ifsc_found,
                account_number_masked=acct_masked,
                statement_period=statement_period,
            )

        display_name = self.banks.get(best_code, {}).get("display_name", best_code)
        return BankDetectionResult(
            bank_code=best_code,
            bank_name=display_name,
            confidence=round(min(0.99, best_score), 2),
            signals=matched_signals.get(best_code, [])[:6],
            ifsc_found=ifsc_found,
            account_number_masked=acct_masked,
            statement_period=statement_period,
        )
