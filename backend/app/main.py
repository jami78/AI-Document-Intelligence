from __future__ import annotations

import hashlib
from contextlib import asynccontextmanager
import mimetypes
import uuid
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from . import crud
from .config import CELERY_ENABLED, CORS_ORIGINS, MAX_UPLOAD_MB, OPENAI_API_KEY, STORAGE_DIR
from .database import SessionLocal, get_db, init_db
from .embeddings import cosine_similarity, embed_text
from .models import Document
from .processing import SUPPORTED_EXTENSIONS, file_type_for, llm_review_invoice
from .reconcile import reconcile_documents
from .schema import CorrectionRequest, DocumentOut, HealthResponse, InvoiceData, ReconcileRequest, SearchResponse
from .services import process_document, revalidate_document


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Document Intelligence API",
    version="1.0.0",
    description="Invoice extraction, validation, search, and cross-document reconciliation. Local demo API; add authentication before public deployment.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["*"],
)


def _schedule(document_id: str, background_tasks: BackgroundTasks):
    if CELERY_ENABLED:
        try:
            from .tasks import process_document_task
            process_document_task.delay(document_id)
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"Cannot enqueue document job: {exc}") from exc
    else:
        background_tasks.add_task(process_document, document_id, SessionLocal)


async def _save_upload(file: UploadFile) -> tuple[Path, str, int]:
    original_name = Path(file.filename or "upload").name
    suffix = Path(original_name).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise HTTPException(status_code=415, detail=f"Unsupported file type: {suffix or '[no extension]'}")
    stored_path = STORAGE_DIR / f"{uuid.uuid4().hex}{suffix}"
    digest = hashlib.sha256()
    size = 0
    max_bytes = MAX_UPLOAD_MB * 1024 * 1024
    try:
        with stored_path.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(status_code=413, detail=f"File exceeds {MAX_UPLOAD_MB} MB limit.")
                digest.update(chunk)
                out.write(chunk)
    except Exception:
        stored_path.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    if size == 0:
        stored_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Empty files cannot be processed.")
    return stored_path, digest.hexdigest(), size


@app.get("/health", response_model=HealthResponse)
def health():
    return HealthResponse(status="ok", database="configured", queue_mode="celery" if CELERY_ENABLED else "fastapi_background_tasks_demo")


@app.post("/documents", response_model=list[DocumentOut], status_code=202)
async def upload_documents(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    if not files:
        raise HTTPException(status_code=400, detail="At least one file is required.")
    created = []
    for file in files:
        stored_path, digest, size = await _save_upload(file)
        try:
            kind = file_type_for(stored_path)
        except ValueError as exc:
            stored_path.unlink(missing_ok=True)
            raise HTTPException(status_code=415, detail=str(exc)) from exc
        document = Document(
            original_filename=Path(file.filename or "upload").name[:255],
            stored_path=str(stored_path),
            file_type=kind,
            mime_type=file.content_type or mimetypes.guess_type(file.filename or "")[0] or "application/octet-stream",
            sha256=digest,
            file_size=size,
            status="queued",
            stage="queued",
            progress=0,
        )
        db.add(document)
        db.flush()
        crud.add_event(db, document, "uploaded", f"File accepted ({size} bytes).")
        created.append(document)
    db.commit()
    for document in created:
        _schedule(document.id, background_tasks)
    return created


@app.get("/documents", response_model=list[DocumentOut])
def get_documents(
    q: str | None = Query(default=None, max_length=200),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return crud.list_documents(db, query=q, status=status, limit=limit, offset=offset)


@app.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(document_id: str, db: Session = Depends(get_db)):
    document = crud.get_document(db, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")
    return document


@app.get("/documents/{document_id}/text")
def get_document_text(document_id: str, db: Session = Depends(get_db)):
    document = crud.get_document(db, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")
    return {"document_id": document_id, "text": document.extracted_text}


@app.get("/documents/{document_id}/history")
def get_document_history(document_id: str, db: Session = Depends(get_db)):
    document = crud.get_document(db, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")
    return {
        "events": [{"event": e.event, "details": e.details, "created_at": e.created_at} for e in document.events],
        "revisions": [{"changed_by": r.changed_by, "old_data": r.old_data, "new_data": r.new_data, "created_at": r.created_at} for r in document.revisions],
    }


@app.patch("/documents/{document_id}", response_model=DocumentOut)
def correct_document(document_id: str, correction: CorrectionRequest, db: Session = Depends(get_db)):
    document = crud.get_document(db, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")
    if not document.extracted_data:
        raise HTTPException(status_code=409, detail="Document has no extracted data to correct yet.")
    old_data = document.extracted_data or {}
    patch = correction.model_dump(exclude_unset=True)
    changed_by = patch.pop("changed_by", "user")
    new_data = {**old_data, **patch}
    try:
        invoice = InvoiceData.model_validate(new_data)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    crud.save_revision(db, document, old_data, invoice.model_dump(mode="json"), changed_by)
    document.extracted_data = invoice.model_dump(mode="json")
    document.validation_errors = revalidate_document(db, document, invoice)
    document.status = "needs_review" if document.validation_errors else "completed"
    document.stage = "manually_corrected"
    crud.add_event(db, document, "manual_correction", f"Corrected by {changed_by}.")
    db.commit()
    db.refresh(document)
    return document


@app.post("/documents/{document_id}/reprocess", response_model=DocumentOut, status_code=202)
def reprocess_document(document_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    document = crud.get_document(db, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")
    document.status = "queued"
    document.stage = "queued_for_reprocessing"
    document.progress = 0
    document.processing_error = None
    document.extracted_data = None
    document.validation_errors = []
    document.embedding = None
    crud.add_event(db, document, "reprocess_requested", "Document queued for another processing attempt.")
    db.commit()
    _schedule(document.id, background_tasks)
    return document


@app.post("/documents/{document_id}/llm-review")
def review_document_with_llm(document_id: str, db: Session = Depends(get_db)):
    """Ask the configured LLM to independently audit extracted data against source text."""
    if not OPENAI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="LLM review is unavailable. Set OPENAI_API_KEY in backend/.env and restart FastAPI.",
        )
    document = crud.get_document(db, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")
    if not document.extracted_text or not document.extracted_data:
        raise HTTPException(status_code=409, detail="The document must finish extraction before LLM review.")

    try:
        invoice = InvoiceData.model_validate(document.extracted_data)
        report = llm_review_invoice(document.extracted_text, invoice)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"LLM review failed: {type(exc).__name__}: {str(exc)[:400]}") from exc

    # Replace prior LLM findings without disturbing deterministic validation results.
    existing = [
        item for item in (document.validation_errors or [])
        if not str(item.get("code", "")).startswith("llm_review")
        and item.get("code") != "llm_not_invoice"
    ]
    llm_issues = []
    for finding in report.findings:
        evidence = f' Source evidence: “{finding.evidence}”' if finding.evidence else ""
        llm_issues.append({
            "code": "llm_review_finding",
            "field": finding.field,
            # LLM observations remain warnings; deterministic rules retain hard-error status.
            "severity": "warning",
            "message": f"LLM review: {finding.message}{evidence}",
        })
    if not report.looks_like_invoice:
        llm_issues.append({
            "code": "llm_not_invoice",
            "field": "document_type",
            "severity": "warning",
            "message": f"LLM classified this document as '{report.document_type}', not a clear invoice. Invoice-specific validation may not apply.",
        })

    document.validation_errors = existing + llm_issues
    document.status = "needs_review" if document.validation_errors else "completed"
    document.stage = "llm_reviewed"
    import json as _json
    crud.add_event(db, document, "llm_review_completed", _json.dumps(report.model_dump(mode="json"), ensure_ascii=False))
    db.commit()
    return {
        **report.model_dump(mode="json"),
        "validation_errors": document.validation_errors,
        "note": "Advisory LLM review only. It does not overwrite extracted values; verify findings against the original document.",
    }


@app.get("/search", response_model=SearchResponse)
def search_documents(
    q: str = Query(min_length=1, max_length=500),
    mode: str = Query(default="keyword", pattern="^(keyword|semantic)$"),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    if mode == "keyword":
        items = crud.list_documents(db, query=q, limit=limit)
        total = crud.count_documents(db, query=q)
        return SearchResponse(items=items, total=total, mode=mode)
    try:
        query_vector = embed_text(q)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Embedding provider failed: {type(exc).__name__}") from exc
    if query_vector is None:
        raise HTTPException(status_code=503, detail="Semantic search requires OPENAI_API_KEY. Use keyword search or configure embeddings.")
    from sqlalchemy import select
    candidates = db.scalars(select(Document).where(Document.embedding.is_not(None))).all()
    ranked = sorted(candidates, key=lambda d: cosine_similarity(query_vector, d.embedding or []), reverse=True)[:limit]
    return SearchResponse(items=ranked, total=len(candidates), mode=mode)


@app.post("/reconcile")
def reconcile(request: ReconcileRequest, db: Session = Depends(get_db)):
    try:
        return reconcile_documents(db, request.document_ids)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
