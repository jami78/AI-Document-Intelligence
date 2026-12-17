from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .models import Document, DocumentRevision, ProcessingEvent


def add_event(db: Session, document: Document, event: str, details: str = "") -> None:
    db.add(ProcessingEvent(document_id=document.id, event=event, details=details))


def get_document(db: Session, document_id: str) -> Document | None:
    return db.get(Document, document_id)


def list_documents(db: Session, query: str | None = None, status: str | None = None, limit: int = 100, offset: int = 0):
    stmt = select(Document)
    if query:
        pattern = f"%{query.strip()}%"
        stmt = stmt.where(or_(
            Document.original_filename.ilike(pattern),
            Document.extracted_text.ilike(pattern),
            Document.extracted_data["invoice_number"].as_string().ilike(pattern),
            Document.extracted_data["supplier_name"].as_string().ilike(pattern),
        ))
    if status:
        stmt = stmt.where(Document.status == status)
    return db.scalars(stmt.order_by(Document.created_at.desc()).limit(limit).offset(offset)).all()


def count_documents(db: Session, query: str | None = None, status: str | None = None) -> int:
    from sqlalchemy import func
    stmt = select(func.count()).select_from(Document)
    if query:
        pattern = f"%{query.strip()}%"
        stmt = stmt.where(or_(
            Document.original_filename.ilike(pattern),
            Document.extracted_text.ilike(pattern),
            Document.extracted_data["invoice_number"].as_string().ilike(pattern),
            Document.extracted_data["supplier_name"].as_string().ilike(pattern),
        ))
    if status:
        stmt = stmt.where(Document.status == status)
    return db.scalar(stmt) or 0


def find_duplicate_matches(db: Session, document: Document, supplier: str | None, invoice_number: str | None) -> list[str]:
    matches = []
    if document.sha256:
        rows = db.scalars(select(Document).where(Document.sha256 == document.sha256, Document.id != document.id)).all()
        matches.extend(row.id for row in rows)
    if supplier and invoice_number:
        rows = db.scalars(select(Document).where(Document.id != document.id, Document.extracted_data.is_not(None))).all()
        supplier_key, invoice_key = supplier.casefold().strip(), invoice_number.casefold().strip()
        for row in rows:
            data = row.extracted_data or {}
            if (data.get("supplier_name") or "").casefold().strip() == supplier_key and \
               (data.get("invoice_number") or "").casefold().strip() == invoice_key:
                matches.append(row.id)
    return sorted(set(matches))


def save_revision(db: Session, document: Document, old_data: dict, new_data: dict, changed_by: str) -> None:
    db.add(DocumentRevision(
        document_id=document.id,
        old_data=old_data,
        new_data=new_data,
        changed_by=changed_by,
    ))
