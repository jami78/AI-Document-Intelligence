from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class InvoiceLineItem(BaseModel):
    description: str | None = None
    quantity: float | None = None
    unit_price: float | None = None
    amount: float | None = None


class InvoiceData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    invoice_number: str | None = None
    invoice_date: str | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: float | None = None
    tax: float | None = None
    total: float | None = None
    currency: str | None = None
    line_items: list[InvoiceLineItem] = Field(default_factory=list)


class ValidationIssue(BaseModel):
    code: str
    field: str | None = None
    severity: Literal["error", "warning"] = "error"
    message: str


class LLMReviewFinding(BaseModel):
    field: str
    message: str
    evidence: str | None = None


class LLMReviewReport(BaseModel):
    document_type: Literal["invoice", "receipt", "credit_note", "purchase_order", "statement", "other", "uncertain"] = "uncertain"
    looks_like_invoice: bool = False
    summary: str = ""
    findings: list[LLMReviewFinding] = Field(default_factory=list)


class ProcessingEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    event: str
    details: str
    created_at: datetime


class DocumentOut(BaseModel):
    id: str
    original_filename: str
    file_type: str
    mime_type: str
    file_size: int
    sha256: str
    status: str
    stage: str
    progress: int
    page_count: int
    extracted_data: InvoiceData | None = None
    validation_errors: list[ValidationIssue] = Field(default_factory=list)
    processing_error: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CorrectionRequest(BaseModel):
    invoice_number: str | None = None
    invoice_date: str | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: float | None = None
    tax: float | None = None
    total: float | None = None
    currency: str | None = None
    line_items: list[InvoiceLineItem] | None = None
    changed_by: str = Field(default="user", max_length=120)


class ReconcileRequest(BaseModel):
    document_ids: list[str] = Field(min_length=2, max_length=20)


class SearchResponse(BaseModel):
    items: list[DocumentOut]
    total: int
    mode: str


class HealthResponse(BaseModel):
    status: str
    database: str
    queue_mode: str
