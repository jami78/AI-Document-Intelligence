from __future__ import annotations

from typing import Any
from sqlalchemy.orm import Session

from .models import Document

COMPARE_FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency", "line_items"]


def reconcile_documents(db: Session, document_ids: list[str]) -> dict[str, Any]:
    documents = [db.get(Document, doc_id) for doc_id in document_ids]
    missing = [doc_id for doc_id, doc in zip(document_ids, documents) if doc is None]
    if missing:
        raise ValueError(f"Unknown document IDs: {', '.join(missing)}")
    records = []
    for doc in documents:
        if not doc.extracted_data:
            raise ValueError(f"Document {doc.id} has no extracted invoice data yet.")
        records.append(doc)

    invoice_numbers = [(d.extracted_data or {}).get("invoice_number") for d in records]
    normalized_numbers = {str(value).strip().casefold() for value in invoice_numbers if value}
    same_invoice_number = all(invoice_numbers) and len(normalized_numbers) == 1 and len(records) > 1

    comparisons = []
    for field in COMPARE_FIELDS:
        values = [{"document_id": d.id, "filename": d.original_filename, "value": (d.extracted_data or {}).get(field)} for d in records]
        present = [str(row["value"]).strip().casefold() for row in values if row["value"] is not None]
        distinct = set(present)
        comparisons.append({
            "field": field,
            "consistent": len(distinct) <= 1,
            "values": values,
            "note": None if len(distinct) <= 1 else "Values differ across the selected documents.",
        })

    types = {d.file_type for d in records}
    return {
        "document_ids": document_ids,
        "same_invoice_number": same_invoice_number,
        "cross_format_check": "pdf_spreadsheet" if "pdf" in types and "spreadsheet" in types else "pdf_pdf" if sum(1 for d in records if d.file_type == "pdf") > 1 else "general",
        "all_compared_fields_consistent": all(row["consistent"] for row in comparisons),
        "comparisons": comparisons,
        "recommendation": "No differences found in compared fields." if all(row["consistent"] for row in comparisons) else "Manual review required: inspect the mismatched fields against the source documents.",
    }
