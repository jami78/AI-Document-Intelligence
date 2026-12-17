import fitz
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Document
from app.services import process_document
from app.reconcile import reconcile_documents


def make_pdf(path, invoice_number="INV-42", total="220.00"):
    text = f"""Invoice Number: {invoice_number}
Invoice Date: 2026-11-20
Supplier: Acme Supplies Ltd
Customer: Northwind Traders
Currency: USD
Subtotal: 200.00
Tax: 20.00
Grand Total: {total}
"""
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_textbox(fitz.Rect(40, 40, 550, 750), text, fontsize=12)
    pdf.save(path)
    pdf.close()


def test_background_service_updates_record_and_reconcile(tmp_path, db_factory):
    pdf_path = tmp_path / "invoice.pdf"
    make_pdf(pdf_path)
    db = db_factory()
    doc = Document(
        original_filename="invoice.pdf", stored_path=str(pdf_path), file_type="pdf", mime_type="application/pdf",
        sha256="abc", file_size=100, status="queued", stage="queued", progress=0,
    )
    db.add(doc)
    db.commit()
    document_id = doc.id
    db.close()

    process_document(document_id, db_factory)
    db = db_factory()
    processed = db.get(Document, document_id)
    assert processed.status in {"completed", "needs_review"}
    assert processed.extracted_data["invoice_number"] == "INV-42"
    assert processed.progress == 100

    other = Document(
        original_filename="copy.pdf", stored_path=str(pdf_path), file_type="pdf", mime_type="application/pdf",
        sha256="def", file_size=100, status="completed", stage="completed", progress=100,
        extracted_data={**processed.extracted_data, "total": 225.0}, validation_errors=[],
    )
    db.add(other)
    db.commit()
    result = reconcile_documents(db, [processed.id, other.id])
    total = next(row for row in result["comparisons"] if row["field"] == "total")
    assert result["cross_format_check"] == "pdf_pdf"
    assert total["consistent"] is False
    db.close()


def test_corrupt_document_is_marked_failed(tmp_path, db_factory):
    corrupt = tmp_path / "broken.pdf"
    corrupt.write_bytes(b"not a pdf file")
    db = db_factory()
    doc = Document(
        original_filename="broken.pdf", stored_path=str(corrupt), file_type="pdf", mime_type="application/pdf",
        sha256="broken", file_size=13, status="queued", stage="queued", progress=0,
    )
    db.add(doc)
    db.commit()
    document_id = doc.id
    db.close()

    process_document(document_id, db_factory)
    db = db_factory()
    failed = db.get(Document, document_id)
    assert failed.status == "failed"
    assert "processing_failed" in [event.event for event in failed.events]
    db.close()


def test_pdf_to_spreadsheet_reconciliation_is_labeled(tmp_path, db_factory):
    db = db_factory()
    invoice = {
        "invoice_number": "INV-CROSS-1", "invoice_date": "2026-11-20", "supplier_name": "Acme",
        "customer_name": "Northwind", "subtotal": 200, "tax": 20, "total": 220, "currency": "USD",
        "line_items": [{"description": "Work", "quantity": 2, "unit_price": 100, "amount": 200}],
    }
    pdf_doc = Document(
        original_filename="invoice.pdf", stored_path="/tmp/invoice.pdf", file_type="pdf", mime_type="application/pdf",
        sha256="p", file_size=1, status="completed", stage="completed", progress=100, extracted_data=invoice, validation_errors=[],
    )
    sheet_doc = Document(
        original_filename="invoice.xlsx", stored_path="/tmp/invoice.xlsx", file_type="spreadsheet", mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        sha256="x", file_size=1, status="completed", stage="completed", progress=100, extracted_data=invoice, validation_errors=[],
    )
    db.add_all([pdf_doc, sheet_doc])
    db.commit()
    result = reconcile_documents(db, [pdf_doc.id, sheet_doc.id])
    assert result["cross_format_check"] == "pdf_spreadsheet"
    assert result["same_invoice_number"] is True
    assert all(row["consistent"] for row in result["comparisons"])
    db.close()
