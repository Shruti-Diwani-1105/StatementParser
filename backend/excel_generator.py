"""Professional Excel (.xlsx) generation engine supporting bank-specific and universal templates."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from config.settings import load_bank_config


class ExcelGenerator:
    """Generates formatted, accounting-ready Excel workbooks from extracted transactions."""

    HEADER_FILL = PatternFill(start_color="1E3A5F", end_color="1E3A5F", fill_type="solid")
    HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    TITLE_FONT = Font(name="Calibri", size=14, bold=True, color="1E3A5F")
    META_FONT = Font(name="Calibri", size=10, color="475569")
    BODY_FONT = Font(name="Calibri", size=10, color="0F172A")
    TOTAL_FONT = Font(name="Calibri", size=10, bold=True, color="0F172A")
    ZEBRA_FILL = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    REVIEW_FILL = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    FAILED_FILL = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
    TOTAL_FILL = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")

    THIN_SIDE = Side(border_style="thin", color="CBD5E1")
    CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)
    TOTAL_BORDER = Border(
        left=THIN_SIDE,
        right=THIN_SIDE,
        top=Side(border_style="medium", color="64748B"),
        bottom=Side(border_style="double", color="1E3A5F"),
    )

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.config = config or load_bank_config()

    def get_template_columns(
        self,
        bank_code: str = "GENERIC",
        template_mode: str = "bank_specific",
        excluded_columns: Optional[List[str]] = None,
        detected_columns: Optional[List[str]] = None,
        transactions: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict[str, str]]:
        """Resolve column definitions for either bank-specific or universal template."""
        excluded = set(excluded_columns or [])
        if template_mode == "universal":
            cols = list(self.config.get("universal_columns", []))
        else:
            bank_cfg = self.config.get("banks", {}).get(bank_code.upper())
            if bank_cfg and bank_cfg.get("excel_template"):
                cols = list(bank_cfg["excel_template"])
            else:
                cols = list(self.config.get("universal_columns", []))

        # Include any column explicitly detected in the PDF header that carries data and wasn't excluded
        if detected_columns and transactions:
            present_keys = {c["key"] for c in cols}
            univ_map = {c["key"]: c for c in self.config.get("universal_columns", [])}
            for d_key in detected_columns:
                if d_key in present_keys or d_key in excluded or d_key not in univ_map:
                    continue
                if any(t.get(d_key) not in (None, "") for t in transactions):
                    # Insert extra metadata columns before debit/credit/balance
                    insert_at = next(
                        (i for i, c in enumerate(cols) if c["key"] in {"debit", "credit", "balance"}),
                        len(cols),
                    )
                    cols.insert(insert_at, univ_map[d_key])
                    present_keys.add(d_key)

        return [c for c in cols if c["key"] not in excluded]

    def generate(
        self,
        transactions: List[Dict[str, Any]],
        output_path: str | Path,
        bank_code: str = "GENERIC",
        bank_name: str = "Unknown / Generic Bank",
        template_mode: str = "bank_specific",
        excluded_columns: Optional[List[str]] = None,
        statement_metadata: Optional[Dict[str, Any]] = None,
        include_summary_sheet: bool = True,
        highlight_flagged: bool = True,
        detected_columns: Optional[List[str]] = None,
    ) -> Path:
        """
        Write transactions into a formatted .xlsx workbook and return the saved file Path.
        """
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)

        columns = self.get_template_columns(
            bank_code=bank_code,
            template_mode=template_mode,
            excluded_columns=excluded_columns,
            detected_columns=detected_columns,
            transactions=transactions,
        )
        if not columns:
            raise ValueError("Cannot export Excel workbook with zero selected columns.")

        wb = Workbook()
        ws = wb.active
        ws.title = "Transactions"
        ws.views.sheetView[0].showGridLines = True

        meta = statement_metadata or {}
        header_row_idx = 1
        self._write_header_row(ws, header_row_idx, columns)

        data_start_row = header_row_idx + 1
        current_row = data_start_row

        for idx, txn in enumerate(transactions):
            self._write_transaction_row(
                ws=ws,
                row_idx=current_row,
                txn=txn,
                columns=columns,
                is_even=(idx % 2 == 1),
                highlight_flagged=highlight_flagged,
            )
            current_row += 1

        data_end_row = max(data_start_row, current_row - 1)
        if transactions:
            self._write_totals_row(ws, current_row, data_start_row, data_end_row, columns)

        # Freeze header row and enable Excel AutoFilter across headers + data
        ws.freeze_panes = f"A{data_start_row}"
        last_col_letter = get_column_letter(len(columns))
        ws.auto_filter.ref = f"A{header_row_idx}:{last_col_letter}{data_end_row}"

        self._auto_size_columns(ws, columns, start_row=header_row_idx, end_row=current_row)

        if include_summary_sheet:
            self._write_summary_sheet(wb, transactions, bank_name, meta)

        wb.save(str(dest))
        return dest

    def generate_multi_statement_workbook(
        self,
        statements: List[Dict[str, Any]],
        output_path: str | Path,
        template_mode: str = "universal",
        excluded_columns: Optional[List[str]] = None,
    ) -> Path:
        """Export multiple processed bank statements into a single multi-sheet Excel workbook."""
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        wb = Workbook()
        # Remove default sheet after creating named sheets
        default_ws = wb.active

        used_titles: set[str] = set()
        for idx, stmt in enumerate(statements):
            raw_title = (stmt.get("file_name") or f"Statement_{idx + 1}").rsplit(".", 1)[0]
            safe_title = "".join(ch for ch in raw_title if ch not in r'[]:*?/\\')[:28] or f"Sheet_{idx + 1}"
            base_title = safe_title
            suffix = 1
            while safe_title in used_titles:
                safe_title = f"{base_title[:24]}_{suffix}"
                suffix += 1
            used_titles.add(safe_title)

            ws = wb.create_sheet(title=safe_title)
            bank_code = stmt.get("bank_code", "GENERIC")
            bank_name = stmt.get("bank_name", "Unknown / Generic Bank")
            columns = self.get_template_columns(bank_code, template_mode, excluded_columns)
            txns = stmt.get("transactions", [])
            meta = stmt.get("statement_metadata", {})

            header_row_idx = 1
            self._write_header_row(ws, header_row_idx, columns)
            data_start = header_row_idx + 1
            curr = data_start
            for r_i, txn in enumerate(txns):
                self._write_transaction_row(ws, curr, txn, columns, is_even=(r_i % 2 == 1), highlight_flagged=True)
                curr += 1
            data_end = max(data_start, curr - 1)
            if txns:
                self._write_totals_row(ws, curr, data_start, data_end, columns)
            ws.freeze_panes = f"A{data_start}"
            ws.auto_filter.ref = f"A{header_row_idx}:{get_column_letter(len(columns))}{data_end}"
            self._auto_size_columns(ws, columns, header_row_idx, curr)

        wb.remove(default_ws)
        wb.save(str(dest))
        return dest

    def _write_metadata_banner(
        self, ws: Any, bank_name: str, meta: Dict[str, Any], col_count: int
    ) -> int:
        ws.cell(row=1, column=1, value=f"Bank Statement — {bank_name}").font = self.TITLE_FONT
        details = []
        if meta.get("account_number_masked"):
            details.append(f"Account: {meta['account_number_masked']}")
        if meta.get("ifsc"):
            details.append(f"IFSC: {meta['ifsc']}")
        if meta.get("statement_period"):
            details.append(f"Period: {meta['statement_period']}")
        details.append(f"Generated: {datetime.now().strftime('%d-%m-%Y %H:%M')}")

        ws.cell(row=2, column=1, value="  |  ".join(details)).font = self.META_FONT
        ws.row_dimensions[1].height = 22
        ws.row_dimensions[2].height = 18
        if col_count > 1:
            ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=col_count)
            ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=col_count)
        return 4

    def _write_header_row(self, ws: Any, row_idx: int, columns: List[Dict[str, str]]) -> None:
        ws.row_dimensions[row_idx].height = 26
        for col_idx, col_def in enumerate(columns, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=col_def["label"])
            cell.font = self.HEADER_FONT
            cell.fill = self.HEADER_FILL
            cell.border = self.CELL_BORDER
            # Left-align all headers so the AutoFilter dropdown arrow on the right never covers Debit/Credit/Balance text
            cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)

    def _write_transaction_row(
        self,
        ws: Any,
        row_idx: int,
        txn: Dict[str, Any],
        columns: List[Dict[str, str]],
        is_even: bool,
        highlight_flagged: bool,
    ) -> None:
        status = txn.get("validation_status", "valid")
        row_fill = None
        if highlight_flagged and status == "failed":
            row_fill = self.FAILED_FILL
        elif highlight_flagged and status == "review":
            row_fill = self.REVIEW_FILL
        elif is_even:
            row_fill = self.ZEBRA_FILL

        for col_idx, col_def in enumerate(columns, start=1):
            key = col_def["key"]
            ctype = col_def["type"]
            raw_val = txn.get(key)

            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = self.BODY_FONT
            cell.border = self.CELL_BORDER
            if row_fill is not None:
                cell.fill = row_fill

            if ctype == "currency":
                if raw_val is not None and raw_val != "":
                    try:
                        cell.value = round(float(raw_val), 2)
                        cell.number_format = "0.00"
                    except (ValueError, TypeError):
                        cell.value = str(raw_val)
                        cell.number_format = "General"
                else:
                    cell.value = None
                    cell.number_format = "0.00"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif ctype == "date":
                cell.value = str(raw_val or "")
                cell.number_format = "General"
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                # Store reference numbers, branch codes, and narrations as single-line strings under General format
                single_line_val = "" if raw_val is None else re.sub(r"[\r\n\s]+", " ", str(raw_val)).strip()
                cell.value = single_line_val
                cell.number_format = "General"
                cell.alignment = Alignment(
                    horizontal="left",
                    vertical="center",
                    wrap_text=False,
                )

    def _write_totals_row(
        self,
        ws: Any,
        row_idx: int,
        start_row: int,
        end_row: int,
        columns: List[Dict[str, str]],
    ) -> None:
        ws.row_dimensions[row_idx].height = 22
        for col_idx, col_def in enumerate(columns, start=1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = self.TOTAL_FONT
            cell.fill = self.TOTAL_FILL
            cell.border = self.TOTAL_BORDER

            col_letter = get_column_letter(col_idx)
            if col_idx == 1:
                cell.value = "TOTAL"
                cell.alignment = Alignment(horizontal="left", vertical="center")
            elif col_def["key"] in {"debit", "credit"}:
                cell.value = f"=SUM({col_letter}{start_row}:{col_letter}{end_row})"
                cell.number_format = "0.00"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.value = ""

    @staticmethod
    def _auto_size_columns(
        ws: Any, columns: List[Dict[str, str]], start_row: int, end_row: int
    ) -> None:
        for col_idx, col_def in enumerate(columns, start=1):
            key = col_def["key"]
            # Reserve extra width on header row for the Excel/WPS AutoFilter dropdown button
            max_len = len(col_def["label"]) + 7
            for r in range(start_row + 1, end_row + 1):
                val = ws.cell(row=r, column=col_idx).value
                if val is not None and not str(val).startswith("="):
                    if isinstance(val, (int, float)):
                        display_len = len(f"{val:,.2f}")
                    else:
                        display_len = len(str(val))
                    max_len = max(max_len, display_len + 4)

            if key == "narration":
                width = min(85, max(28, max_len))
            elif key in {"transaction_date", "value_date"}:
                width = max(15, min(20, max_len))
            elif key in {"debit", "credit", "balance"}:
                width = max(18, min(24, max_len))
            elif key == "reference_number":
                width = max(20, min(30, max_len))
            else:
                width = max(15, min(28, max_len))

            ws.column_dimensions[get_column_letter(col_idx)].width = width

    def _write_summary_sheet(
        self,
        wb: Workbook,
        transactions: List[Dict[str, Any]],
        bank_name: str,
        meta: Dict[str, Any],
    ) -> None:
        ws = wb.create_sheet(title="Summary")
        total_debit = sum(float(t["debit"]) for t in transactions if t.get("debit") is not None)
        total_credit = sum(float(t["credit"]) for t in transactions if t.get("credit") is not None)
        valid_n = sum(1 for t in transactions if t.get("validation_status") == "valid")
        review_n = sum(1 for t in transactions if t.get("validation_status") == "review")
        failed_n = sum(1 for t in transactions if t.get("validation_status") == "failed")

        rows = [
            ("StatementParser — Summary", ""),
            ("Detected Bank", bank_name),
            ("Account (Masked)", meta.get("account_number_masked") or "N/A"),
            ("IFSC", meta.get("ifsc") or "N/A"),
            ("Statement Period", meta.get("statement_period") or "N/A"),
            ("Total Transactions", len(transactions)),
            ("Valid Transactions", valid_n),
            ("Transactions Requiring Review", review_n),
            ("Failed Transactions", failed_n),
            ("Total Debit", round(total_debit, 2)),
            ("Total Credit", round(total_credit, 2)),
            ("Net Cashflow", round(total_credit - total_debit, 2)),
        ]

        for r_idx, (label, val) in enumerate(rows, start=1):
            c1 = ws.cell(row=r_idx, column=1, value=label)
            c2 = ws.cell(row=r_idx, column=2, value=val)
            if r_idx == 1:
                c1.font = self.TITLE_FONT
            else:
                c1.font = Font(name="Calibri", size=10, bold=True, color="334155")
                c2.font = self.BODY_FONT
                c1.border = self.CELL_BORDER
                c2.border = self.CELL_BORDER
                if isinstance(val, float):
                    c2.number_format = "0.00"
                    c2.alignment = Alignment(horizontal="right")
                else:
                    c2.number_format = "General"

        ws.column_dimensions["A"].width = 32
        ws.column_dimensions["B"].width = 34
