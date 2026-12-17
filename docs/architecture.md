# Architecture

```mermaid
flowchart TD
    U[Streamlit UI] -->|multipart upload, status, corrections, search| API[FastAPI]
    API --> DB[(PostgreSQL / SQLite)]
    API -->|enqueue job| R[(Redis)]
    R --> W[Celery worker]
    API -->|local demo mode| BG[FastAPI BackgroundTasks]
    W --> P[File processing pipeline]
    BG --> P
    P --> PDF[PyMuPDF page reader]
    P --> OCR[Tesseract OCR]
    P --> XLS[openpyxl / pandas / xlrd]
    PDF --> TXT[Extracted text]
    OCR --> TXT
    XLS --> TXT
    TXT --> EXT[LLM JSON extraction / rules baseline]
    EXT --> VAL[Validation and duplicate checks]
    VAL --> DB
    DB -->|source text + extracted JSON| REVIEW[Optional LLM verification]
    REVIEW -->|advisory findings + evidence| DB
    EXT --> EMB[Optional OpenAI embeddings]
    EMB --> DB
    U -->|reconcile selected records| API
    API --> REC[Cross-document reconciliation]
    REC --> U
```

## Processing lifecycle

1. The API validates the extension and upload size, streams the upload to private storage, calculates SHA-256, creates a `queued` document record, and schedules a job.
2. The worker opens PDFs page-by-page. Pages with enough embedded text use PyMuPDF output; sparse pages are rendered at a configurable DPI and passed through Tesseract. Image files are OCRed frame-by-frame. XLSX uses read-only openpyxl iteration; XLS and CSV use pandas.
3. Text is passed to the configured LLM extractor when credentials are present. Otherwise, a deterministic rules baseline extracts explicitly labeled values. Provider errors fall back to rules and are recorded as an event. Missing values remain null.
4. Pydantic normalizes the invoice structure. Validation checks required fields, money arithmetic, line item extensions, line item subtotal, duplicate file hashes, and same-supplier/same-invoice-number records.
5. The database stores extracted text, JSON result, issues, current state, processing events, optional embedding, and manual correction revisions.
6. Optional LLM verification compares stored source text with the extracted JSON, classifies the document type, and records evidence-backed advisory findings without changing extracted values.
7. Keyword search uses SQL filtering. Semantic search uses an optional embedding API and in-process cosine scoring in this starter. 8. Reconciliation compares invoice identity, dates, parties, financial totals, currency, and line-item JSON across selected records without silently modifying them.

## Queue modes

- **Local demo:** FastAPI BackgroundTasks. Simple and has no Redis dependency, but work is not durable across API process restarts.
- **Compose / deployment:** Redis + Celery worker. The API returns after enqueueing. Workers use late acknowledgments and one-message prefetch. Failed documents can be requeued through the API.

## Scaling path

Run multiple workers with measured concurrency, keep the database as the source of truth, move uploads to private object storage, add a process-safe job lease/idempotency mechanism, put embeddings in pgvector, and split multi-invoice bundles into parent document / child invoice records. OCR throughput is CPU-bound; benchmark DPI, page complexity, and worker memory before increasing concurrency.
