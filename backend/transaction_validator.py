"""Transaction Validation Engine checking dates, amounts, duplicates, OCR confidence, and running balances."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from backend.models import Transaction, ValidationSummary
from parsers.base_parser import DATE_FORMATS

SCI_NOTATION_RE = re.compile(r"^\d+(?:\.\d+)?[eE][+-]?\d+$")


def _parse_valid_date(date_str: str) -> Optional[datetime]:
    if not date_str:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(date_str.strip(), fmt)
        except ValueError:
            continue
    return None


class TransactionValidator:
    """
    Validates extracted transactions without deleting suspicious rows.
    Flags rows as 'valid', 'review', or 'failed' with human-readable reasons.
    """

    def __init__(self, balance_tolerance: float = 0.05, min_ocr_confidence: float = 70.0) -> None:
        self.balance_tolerance = balance_tolerance
        self.min_ocr_confidence = min_ocr_confidence

    def validate(self, transactions: List[Transaction] | List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], ValidationSummary]:
        txn_dicts: List[Dict[str, Any]] = [
            t.to_dict() if hasattr(t, "to_dict") else dict(t) for t in transactions
        ]

        if not txn_dicts:
            return [], ValidationSummary()

        # Detect whether statement order is chronological (ascending) or reverse-chronological (descending)
        is_descending = self._detect_descending_order(txn_dicts)

        seen_signatures: Dict[Tuple[Any, ...], int] = {}
        issues: List[Dict[str, Any]] = []
        valid_count = 0
        review_count = 0
        failed_count = 0
        total_debit = 0.0
        total_credit = 0.0
        bal_passed = 0
        bal_failed = 0

        for idx, txn in enumerate(txn_dicts):
            flags: List[str] = []
            critical_fail = False

            t_date = (txn.get("transaction_date") or "").strip()
            narr = (txn.get("narration") or "").strip()
            ref = (txn.get("reference_number") or "").strip()
            debit = txn.get("debit")
            credit = txn.get("credit")
            balance = txn.get("balance")
            ocr_conf = float(txn.get("ocr_confidence", 100.0))

            # 1. Date validation
            if not t_date:
                flags.append("Missing transaction date")
                critical_fail = True
            elif _parse_valid_date(t_date) is None:
                flags.append(f"Invalid or unrecognized date format: '{t_date}'")

            # 2. Narration validation
            if not narr:
                flags.append("Missing transaction narration/description")

            # 3. Amount validation
            if debit is None and credit is None:
                flags.append("Both Debit and Credit amounts are missing")
                critical_fail = True
            elif debit is not None and credit is not None and debit > 0 and credit > 0:
                flags.append("Both Debit and Credit have positive amounts")

            if debit is not None:
                try:
                    d_val = float(debit)
                    if d_val < 0:
                        flags.append("Negative debit amount detected")
                    total_debit += max(0.0, d_val)
                except (ValueError, TypeError):
                    flags.append("Invalid numeric debit amount")
                    critical_fail = True

            if credit is not None:
                try:
                    c_val = float(credit)
                    if c_val < 0:
                        flags.append("Negative credit amount detected")
                    total_credit += max(0.0, c_val)
                except (ValueError, TypeError):
                    flags.append("Invalid numeric credit amount")
                    critical_fail = True

            # 4. Reference number check
            if ref and SCI_NOTATION_RE.match(ref):
                flags.append("Suspicious scientific notation in reference number")

            # 5. OCR confidence check
            if ocr_conf < self.min_ocr_confidence:
                flags.append(f"Low OCR confidence ({ocr_conf:.1f}%)")

            # 6. Duplicate detection
            sig = (t_date, narr.lower()[:60], debit, credit, balance)
            if sig in seen_signatures:
                flags.append(f"Possible duplicate of row {seen_signatures[sig] + 1}")
            else:
                seen_signatures[sig] = idx

            # 7. Running balance equation check: Prev - Debit + Credit == Curr (DR balances treated as negative)
            def _signed(bal_val: float, bal_type: str) -> float:
                return -abs(bal_val) if (bal_type or "").strip().upper() == "DR" else float(bal_val)

            if not is_descending and idx > 0:
                prev_bal = txn_dicts[idx - 1].get("balance")
                prev_type = (txn_dicts[idx - 1].get("balance_type") or "").strip().upper()
                cur_type = (txn.get("balance_type") or "").strip().upper()
                if prev_bal is not None and balance is not None and (debit is not None or credit is not None):
                    d_amt = float(debit or 0.0)
                    c_amt = float(credit or 0.0)
                    s_prev = _signed(float(prev_bal), prev_type)
                    s_curr = _signed(float(balance), cur_type)
                    s_expected = round(s_prev - d_amt + c_amt, 2)
                    diff = abs(s_expected - s_curr)
                    if diff <= self.balance_tolerance:
                        bal_passed += 1
                    else:
                        bal_failed += 1
                        disp_exp = abs(s_expected) if cur_type == "DR" else s_expected
                        flags.append(
                            f"Balance mismatch: expected {disp_exp:,.2f}, got {float(balance):,.2f}"
                        )
            elif is_descending and idx < len(txn_dicts) - 1:
                older_bal = txn_dicts[idx + 1].get("balance")
                older_type = (txn_dicts[idx + 1].get("balance_type") or "").strip().upper()
                cur_type = (txn.get("balance_type") or "").strip().upper()
                if older_bal is not None and balance is not None and (debit is not None or credit is not None):
                    d_amt = float(debit or 0.0)
                    c_amt = float(credit or 0.0)
                    s_older = _signed(float(older_bal), older_type)
                    s_curr = _signed(float(balance), cur_type)
                    s_expected = round(s_older - d_amt + c_amt, 2)
                    diff = abs(s_expected - s_curr)
                    if diff <= self.balance_tolerance:
                        bal_passed += 1
                    else:
                        bal_failed += 1
                        disp_exp = abs(s_expected) if cur_type == "DR" else s_expected
                        flags.append(
                            f"Balance mismatch: expected {disp_exp:,.2f}, got {float(balance):,.2f}"
                        )

            if critical_fail:
                status = "failed"
                failed_count += 1
            elif flags:
                status = "review"
                review_count += 1
            else:
                status = "valid"
                valid_count += 1

            txn["validation_status"] = status
            txn["validation_flags"] = flags
            if flags:
                issues.append(
                    {
                        "row_index": idx + 1,
                        "transaction_date": t_date,
                        "status": status,
                        "flags": flags,
                    }
                )

        summary = ValidationSummary(
            total_count=len(txn_dicts),
            valid_count=valid_count,
            review_count=review_count,
            failed_count=failed_count,
            total_debit=round(total_debit, 2),
            total_credit=round(total_credit, 2),
            balance_checks_passed=bal_passed,
            balance_checks_failed=bal_failed,
            issues=issues,
        )
        return txn_dicts, summary

    def _detect_descending_order(self, txn_dicts: List[Dict[str, Any]]) -> bool:
        if len(txn_dicts) < 3:
            return False
        asc_matches = 0
        desc_matches = 0
        for i in range(len(txn_dicts) - 1):
            b_curr = txn_dicts[i].get("balance")
            b_next = txn_dicts[i + 1].get("balance")
            if b_curr is None or b_next is None:
                continue
            d_next = float(txn_dicts[i + 1].get("debit") or 0.0)
            c_next = float(txn_dicts[i + 1].get("credit") or 0.0)
            if abs((float(b_curr) - d_next + c_next) - float(b_next)) <= self.balance_tolerance:
                asc_matches += 1
            d_curr = float(txn_dicts[i].get("debit") or 0.0)
            c_curr = float(txn_dicts[i].get("credit") or 0.0)
            if abs((float(b_next) - d_curr + c_curr) - float(b_curr)) <= self.balance_tolerance:
                desc_matches += 1
        return desc_matches > asc_matches
