from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from .crud import add_event, find_duplicate_matches
from .embeddings import embed_text
from .models import Document
from .processing import extract_document_content, extract_invoice
from .schema import InvoiceData
from .validation import requires_manual_review, validate_invoice


def process_document(document_id: str, session_factory) -> None:
    """Run one document job. Safe to call from Celery or FastAPI BackgroundTasks."""
    db: Session = session_factory()
    document = None
    try:
        document = db.get(Document, document_id)
        if document is None:
            return
        document.status = "processing"
        document.stage = "reading_document"
        document.progress = 2
        document.processing_error = None
        add_event(db, document, "processing_started", "Worker accepted document.")
        db.commit()

        def page_progress(done: int, total: int):
            # Avoid a DB write on every page for very long PDFs.
            if done == total or done % 10 == 0:
                document.progress = min(60, 5 + int(55 * done / max(total, 1)))
                document.stage = f"reading_page_{done}_of_{total}"
                db.commit()

        text, page_count = extract_document_content(document.stored_path, page_progress)
        if not text.strip():
            raise ValueError("No readable text was extracted. The document may be blank, damaged, or require a different OCR language.")
        document.extracted_text = text
        document.page_count = page_count
        document.progress = 65
        document.stage = "extracting_invoice_fields"
        db.commit()

        invoice, extraction_mode = extract_invoice(text)
        duplicate_ids = find_duplicate_matches(db, document, invoice.supplier_name, invoice.invoice_number)
        issues = validate_invoice(invoice, duplicate_ids)
        document.extracted_data = invoice.model_dump(mode="json")
        document.validation_errors = [issue.model_dump(mode="json") for issue in issues]
        document.progress = 90
        document.stage = "validating_and_indexing"
        add_event(db, document, "extraction_completed", f"Extraction provider: {extraction_mode}.")

        try:
            document.embedding = embed_text("\n".join([
                text[:6000], invoice.invoice_number or "", invoice.supplier_name or "", invoice.customer_name or "",
            ]))
            if document.embedding:
                add_event(db, document, "semantic_index_created", "OpenAI embedding stored.")
        except Exception as exc:
            document.embedding = None
            add_event(db, document, "semantic_index_skipped", f"Embedding unavailable: {type(exc).__name__}.")

        document.status = "needs_review" if requires_manual_review(issues) else "completed"
        document.stage = "completed"
        document.progress = 100
        add_event(db, document, "processing_completed", f"Status: {document.status}; validation issues: {len(issues)}.")
        db.commit()
    except Exception as exc:
        db.rollback()
        if document is not None:
            document = db.get(Document, document_id)
            if document:
                document.status = "failed"
                document.stage = "failed"
                document.processing_error = f"{type(exc).__name__}: {str(exc)[:1000]}"
                document.progress = 100
                add_event(db, document, "processing_failed", document.processing_error)
                db.commit()
    finally:
        db.close()


def revalidate_document(db: Session, document: Document, invoice: InvoiceData) -> list[dict]:
    duplicates = find_duplicate_matches(db, document, invoice.supplier_name, invoice.invoice_number)
    issues = validate_invoice(invoice, duplicates)
    return [issue.model_dump(mode="json") for issue in issues]
