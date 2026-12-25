"""Transaction Extraction Coordinator connecting structure detection and bank parsers."""

from __future__ import annotations

from typing import List, Tuple

from backend.models import PDFDocumentAnalysis, StructureDetectionResult, Transaction
from backend.structure_detector import StructureDetector
from parsers.registry import get_parser


class TransactionExtractor:
    """Orchestrates statement structure detection and bank-specific transaction extraction."""

    def __init__(self, structure_detector: StructureDetector | None = None) -> None:
        self.structure_detector = structure_detector or StructureDetector()

    def extract(
        self,
        doc_analysis: PDFDocumentAnalysis,
        bank_code: str,
    ) -> Tuple[List[Transaction], StructureDetectionResult, float]:
        """
        Detect statement structure, invoke the appropriate bank parser, and compute
        overall extraction confidence in [0.0, 1.0].
        """
        structure = self.structure_detector.detect_structure(doc_analysis, bank_code=bank_code)
        parser = get_parser(bank_code)
        transactions = parser.parse(doc_analysis, structure)

        # If a bank-specific parser yielded 0 transactions, retry with GenericParser
        if not transactions and bank_code.upper() != "GENERIC":
            generic_parser = get_parser("GENERIC")
            transactions = generic_parser.parse(doc_analysis, structure)

        extraction_confidence = self._compute_extraction_confidence(
            transactions, structure, doc_analysis.average_ocr_confidence
        )
        return transactions, structure, extraction_confidence

    @staticmethod
    def _compute_extraction_confidence(
        transactions: List[Transaction],
        structure: StructureDetectionResult,
        avg_ocr_conf: float,
    ) -> float:
        if not transactions:
            return 0.0

        valid_date_ratio = sum(1 for t in transactions if t.transaction_date) / len(transactions)
        amount_ratio = (
            sum(1 for t in transactions if t.debit is not None or t.credit is not None)
            / len(transactions)
        )
        narr_ratio = sum(1 for t in transactions if len(t.narration) >= 3) / len(transactions)

        ocr_factor = max(0.3, min(1.0, avg_ocr_conf / 100.0))
        struct_factor = max(0.4, structure.confidence)

        raw_score = (
            0.35 * valid_date_ratio
            + 0.30 * amount_ratio
            + 0.15 * narr_ratio
            + 0.20 * struct_factor
        ) * ocr_factor

        return round(min(0.99, max(0.05, raw_score)), 2)
