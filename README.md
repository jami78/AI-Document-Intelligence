# AI-Powered Document Intelligence

A deliberately small, auditable invoice-intelligence starter project. It accepts PDFs, common image formats, Excel workbooks, and CSV files; extracts text; creates one structured invoice record per uploaded file; validates arithmetic and duplicates; stores processing history; and exposes upload, review, search, and reconciliation APIs with a Streamlit frontend.

## What is included

- **Backend:** FastAPI, Pydantic v2, SQLAlchemy, SQLite for local development, PostgreSQL in Docker Compose.
- **Background processing:** FastAPI background tasks in the simplest local mode; Celery + Redis in Docker Compose for durable queued work and retry/reprocessing workflows.
- **Document readers:** PyMuPDF for digital PDFs; page-wise Tesseract OCR for scanned/mixed PDFs; Pillow/Tesseract for JPG/PNG/TIFF (including multi-frame TIFF); openpyxl for XLSX; pandas + xlrd for XLS; pandas for CSV.
- **Extraction:** Optional OpenAI-compatible structured extraction (`OPENAI_API_KEY`); conservative regex/rules baseline when no key is configured or the LLM provider fails. The method is recorded in processing history. Missing values remain `null`.
- **Validation:** required fields, negative amounts, subtotal + tax vs total, line-item extension and subtotal checks, and potential duplicate invoice detection.
- **Search:** keyword search by filename, extracted text, invoice number, or supplier. Optional semantic search uses OpenAI embeddings and a JSON vector column for this small starter; production deployments should use pgvector or a dedicated vector database.
- **Reconciliation:** compare invoice number, date, supplier, customer, subtotal, tax, total, and currency across selected PDFs and spreadsheets.
- **Frontend:** simple Streamlit review dashboard with multi-file upload, automatic processing-status refresh, search, corrections, validation messages, reprocessing, and cross-document comparison.
- **Tests and evaluation:** automated backend tests plus a reproducible synthetic labeled dataset and measurement script.

## Quick start (local development)

Prerequisites: Python 3.11+ and Tesseract OCR installed on the machine running the FastAPI backend. The Streamlit UI is Python-based; Node.js is not required.

### 0. Install Tesseract OCR (required for scanned PDFs and images)

`pytesseract` is only the Python wrapper. The separate Tesseract OCR program must be installed on the same machine/container that runs FastAPI.

**Windows (recommended for local development):**

1. Download and install the 64-bit Windows installer linked by the [Tesseract installation guide](https://tesseract-ocr.github.io/tessdoc/Installation.html) (UB Mannheim builds).
2. Keep the default installation folder: `C:\Program Files\Tesseract-OCR`.
3. Open a new PowerShell window and verify:

   ```powershell
   tesseract --version
   ```

4. If PowerShell says the command is not recognized, add `C:\Program Files\Tesseract-OCR` to the Windows `Path` environment variable, then close and reopen PowerShell / VS Code. Alternatively, set the executable path explicitly in `backend/.env`:

   ```dotenv
   TESSERACT_CMD=C:/Program Files/Tesseract-OCR/tesseract.exe
   ```

   The project reads this setting and configures `pytesseract` automatically.

**Ubuntu / Debian:**

```bash
sudo apt update
sudo apt install -y tesseract-ocr
tesseract --version
```

**macOS (Homebrew):**

```bash
brew install tesseract
tesseract --version
```

The default OCR language is English (`OCR_LANGUAGE=eng`). Install the matching language data before selecting another language. See the [official installation guide](https://tesseract-ocr.github.io/tessdoc/Installation.html) for platform and language-pack details.

### 1. Backend

```bash
cd backend
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

The API starts at `http://localhost:8000`; interactive API docs are at `http://localhost:8000/docs`.

Local mode defaults to SQLite and FastAPI `BackgroundTasks`, which keeps setup straightforward. This is suitable for a demo, not a production durable queue: a process restart can interrupt in-flight work. For reliable queued jobs, use the Docker Compose stack below.

### 2. Streamlit frontend

In a second terminal, from the repository root:

```bash
cd frontend
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Open `http://localhost:8501`. By default, Streamlit connects to `http://localhost:8000`. Configure `DOCUMENT_API_URL` in the environment or edit the FastAPI URL in the sidebar. The local demo does not require a shared API key.

The dashboard has four areas: multi-file upload and live queue status; document review, JSON corrections, validation errors, one-click LLM verification, always-visible plain-text extraction output/download, and reprocessing; keyword/semantic search; and PDF/PDF or PDF/spreadsheet reconciliation.

### 3. Optional LLM extraction, verification, and semantic search

Set `OPENAI_API_KEY` in `backend/.env` and restart the API. `OPENAI_MODEL` defaults to `gpt-4o-mini`. The extraction call asks for JSON and explicitly instructs the model not to infer missing values. If the provider fails, the rules baseline is used and the selected mode is recorded in the processing event history. In the document review screen, **Run LLM verification** performs a second-pass audit: it classifies the document and checks extracted values against source text, reporting evidence-backed concerns as advisory warnings. It never silently changes the extracted data.

Without `OPENAI_API_KEY`, the app still runs using deterministic label/amount extraction; LLM verification and semantic search are unavailable, while keyword search always works. The provider key is optional and is separate from the removed shared API authentication key.

## Durable queue / Docker Compose

From the repository root:

```bash
cp .env.example .env  # if using the optional root example; otherwise create a root .env
# Set POSTGRES_PASSWORD in the root .env. Add authentication before any public deployment.
docker compose up --build
```

Create a root `.env` with at least:

```dotenv
POSTGRES_PASSWORD=replace-with-a-long-random-password
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
```

Services:

- Streamlit frontend: `http://localhost:8501`
- API: `http://localhost:8000`
- API docs: `http://localhost:8000/docs`
- Redis queue and PostgreSQL database are internal to the Compose network.

The API and worker share the same persistent upload volume. Celery uses late acknowledgments and a prefetch multiplier of one to reduce the chance of losing in-flight jobs when a worker exits. Increase worker replicas/concurrency only after load testing OCR memory/CPU use. The local demo API has no built-in shared-key authentication. Do not expose it directly to the public internet. Put authentication in a trusted server-side proxy or implement user-scoped authentication and authorization before production. The backend Docker image already installs `tesseract-ocr`, so local Windows installation is not needed when you run the full Docker Compose stack.

## API overview

All routes are under `http://localhost:8000`. The local demo API does not require an API key. Add authentication before exposing it outside a trusted local network.

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/health` | Service health and queue mode |
| `POST` | `/documents` | Upload one or more files (`multipart/form-data`, repeated `files` fields) |
| `GET` | `/documents` | List/filter documents (`q`, `status`, `limit`, `offset`) |
| `GET` | `/documents/{id}` | Processing status and extracted fields |
| `GET` | `/documents/{id}/text` | Extracted text |
| `GET` | `/documents/{id}/history` | Processing events and correction revisions |
| `POST` | `/documents/{id}/llm-review` | Independently audit extracted values against source text (requires `OPENAI_API_KEY`) |
| `PATCH` | `/documents/{id}` | Save human corrections and rerun validation |
| `POST` | `/documents/{id}/reprocess` | Requeue a failed or previously processed document |
| `GET` | `/search?q=...&mode=keyword\|semantic` | Search stored documents |
| `POST` | `/reconcile` | Compare 2–20 document IDs across extracted invoice fields |

`POST /documents` returns `202 Accepted`. Poll `GET /documents/{id}` until `completed`, `needs_review`, or `failed`. `needs_review` is a normal workflow state, not a processing failure.

### Recover a document that failed because Tesseract was missing

1. Install Tesseract on the backend machine using the steps above.
2. Verify `tesseract --version` works in a newly opened terminal. If it does not, set `TESSERACT_CMD` in `backend/.env` to the full executable path.
3. Restart FastAPI so it reloads the environment.
4. In Streamlit, open **Review & correct**, select the failed document, and click **Reprocess this document**. The existing uploaded file is reused; uploading it again is unnecessary.

You can also requeue it through `POST /documents/{id}/reprocess` in the API docs.

## Tests

```bash
cd backend
python -m pytest -q
```

The tests cover digital PDF text extraction, spreadsheet parsing, OCR, corrupted PDFs, conservative extraction, validation rules, service updates, API upload/correction/history, and PDF-to-PDF reconciliation. The OCR test requires the Tesseract executable; install it first or run tests in the provided backend Docker image.

## Reproducible evaluation

From the repository root:

```bash
python scripts/create_eval_dataset.py
cd backend && python -m pytest -q && cd ..
python scripts/evaluate.py
```

The evaluation script writes `evaluation/latest_results.json`. `evaluation/report.md` contains the measured run captured for this submission. The dataset is synthetic and deliberately small: report it as a smoke-test baseline, not as evidence of production-grade accuracy. Re-run it after code/model changes and replace the report with measured results from a representative, manually labeled validation set before making real performance claims.

## Architecture and schema

- [Architecture and processing flow](docs/architecture.md)
- [Database schema](docs/database-schema.md)
- [Evaluation report](evaluation/report.md)

## Important scope and production hardening notes

1. **One invoice record per uploaded file.** Multi-page invoices are supported. A single PDF containing many independent invoices is not automatically split into separate invoice records in this starter; add invoice-boundary detection and parent/child document records for that use case.
2. **OCR language:** default is `eng`. Install the required Tesseract language packs and set `OCR_LANGUAGE` for other languages. PDF pages with embedded text are not OCRed unless the extracted page text is sparse.
3. **Semantic search:** vectors are stored as JSON and ranked in application memory to keep this project setup small. Replace this with pgvector / a vector service for large corpora.
4. **Authentication:** shared API-key authentication has been removed for simpler local development. The API is unauthenticated; do not expose it publicly. Add SSO/OIDC, user/role permissions, rate limiting, and audit attribution before production.
5. **File security:** set upload limits; keep storage private; scan files for malware; restrict document downloads; consider archive/decompression limits for spreadsheet formats; encrypt disks/backups; rotate secrets; and enforce retention/deletion policies.
6. **Data integrity:** `PATCH` stores a before/after revision and reruns validations. For production, add optimistic locking/version columns and stronger reviewer identity/sign-off.
7. **Reliability:** add Celery retry/backoff policies, dead-letter handling, idempotency keys, queue monitoring, structured logs, tracing, and alerts. The worker concurrency default of two is conservative because OCR is CPU/memory intensive.
8. **Evaluation:** use a held-out labeled dataset spanning suppliers, layouts, languages, scan qualities, currencies, tax structures, and spreadsheet formats. Measure field precision/recall, exact-match accuracy, numeric tolerance accuracy, line-item accuracy, review rate, latency percentiles, throughput, and failure categories.
9. **PDFs with 1,000 pages:** the parser iterates pages and reports page-level progress rather than rendering the whole PDF at once. Text is accumulated for the single-invoice extraction step, so very large multi-invoice bundles should be split or processed with a chunked/boundary-aware extraction strategy.

## AI-assisted development disclosure

The assistance of AI was used to build this repository, including tasks such as modifying the code, testing, and writing the Readme.md and requirements.txt files. However, the design, folder structure, and code structure were conducted by me. 

