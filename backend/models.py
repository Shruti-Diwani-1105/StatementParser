"""Core standardized data models for StatementParser."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class TextWord:
    """Represents a single word with bounding box and confidence on a PDF page."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    page_num: int
    confidence: float = 100.0
    source: str = "digital"  # 'digital' | 'ocr'

    @property
    def center_x(self) -> float:
        return (self.x0 + self.x1) / 2.0

    @property
    def center_y(self) -> float:
        return (self.y0 + self.y1) / 2.0


@dataclass
class TextLine:
    """Represents a reconstructed horizontal line of words on a page."""

    text: str
    words: List[TextWord]
    y0: float
    y1: float
    page_num: int
    confidence: float = 100.0
    source: str = "digital"


@dataclass
class PageContent:
    """Extracted representation of a single PDF page."""

    page_num: int
    page_type: str  # 'digital' | 'scanned' | 'hybrid' | 'empty'
    width: float
    height: float
    raw_text: str
    words: List[TextWord] = field(default_factory=list)
    lines: List[TextLine] = field(default_factory=list)
    tables: List[List[List[str]]] = field(default_factory=list)
    table_strategy: str = "none"  # 'lines' | 'text' | 'none'
    ocr_confidence: float = 100.0
    text_quality_score: float = 1.0
    used_ocr: bool = False


@dataclass
class PDFDocumentAnalysis:
    """Document-level classification and extracted page contents."""

    file_path: str
    file_name: str
    file_size_bytes: int
    page_count: int
    pdf_type: str  # 'digital' | 'scanned' | 'hybrid'
    is_encrypted: bool = False
    error_message: Optional[str] = None
    pages: List[PageContent] = field(default_factory=list)
    average_ocr_confidence: float = 100.0

    @property
    def full_text(self) -> str:
        return "\n".join(p.raw_text for p in self.pages if p.raw_text)


@dataclass
class BankDetectionResult:
    """Result of automatic bank identification."""

    bank_code: str  # e.g. 'HDFC', 'SBI', 'GENERIC'
    bank_name: str
    confidence: float  # 0.0 to 1.0
    signals: List[str] = field(default_factory=list)
    ifsc_found: Optional[str] = None
    account_number_masked: Optional[str] = None
    statement_period: Optional[str] = None


@dataclass
class ColumnBoundary:
    """Detected horizontal column span in page coordinates."""

    field_name: str
    header_text: str
    x0: float
    x1: float
    column_index: int
    confidence: float = 1.0


@dataclass
class StructureDetectionResult:
    """Detected statement table structure and column mappings."""

    columns: List[ColumnBoundary] = field(default_factory=list)
    header_y: Optional[float] = None
    header_page: Optional[int] = None
    detected_fields: List[str] = field(default_factory=list)
    confidence: float = 0.0
    detection_method: str = "coordinate"  # 'coordinate' | 'table' | 'heuristic'
    has_separate_dr_cr: bool = True
    date_format_hint: Optional[str] = None


@dataclass
class Transaction:
    """Standardized internal representation of a single bank transaction."""

    id: str
    row_index: int
    page_num: int
    transaction_date: str = ""
    value_date: str = ""
    narration: str = ""
    reference_number: str = ""
    utr_number: str = ""
    transaction_id: str = ""
    cheque_number: str = ""
    branch_code: str = ""
    debit: Optional[float] = None
    credit: Optional[float] = None
    balance: Optional[float] = None
    balance_type: str = ""  # 'DR' | 'CR' | ''
    raw_lines: List[str] = field(default_factory=list)
    confidence: float = 1.0
    ocr_confidence: float = 100.0
    validation_status: str = "valid"  # 'valid' | 'review' | 'failed'
    validation_flags: List[str] = field(default_factory=list)
    extra_fields: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ValidationSummary:
    """Aggregated validation results across all extracted transactions."""

    total_count: int = 0
    valid_count: int = 0
    review_count: int = 0
    failed_count: int = 0
    total_debit: float = 0.0
    total_credit: float = 0.0
    balance_checks_passed: int = 0
    balance_checks_failed: int = 0
    issues: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class ConversionResult:
    """Complete result returned after processing a single PDF bank statement."""

    job_id: str
    file_path: str
    file_name: str
    file_size_bytes: int
    status: str  # 'success' | 'partial' | 'failed'
    error_message: Optional[str] = None
    pdf_type: str = "unknown"
    page_count: int = 0
    bank_code: str = "GENERIC"
    bank_name: str = "Unknown / Generic Bank"
    bank_confidence: float = 0.0
    extraction_confidence: float = 0.0
    detection_signals: List[str] = field(default_factory=list)
    statement_metadata: Dict[str, Any] = field(default_factory=dict)
    detected_columns: List[str] = field(default_factory=list)
    transactions: List[Dict[str, Any]] = field(default_factory=list)
    validation_summary: Dict[str, Any] = field(default_factory=dict)
    processing_time_sec: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
