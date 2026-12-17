# Submission checklist

| Deliverable | Included | Verification / notes |
|---|---|---|
| Source repository | Yes | Local Git repository initialized; no remote configured. |
| README and setup | Yes | Local SQLite mode and Docker Compose mode documented. |
| Architecture diagram | Yes | `docs/architecture.md` (Mermaid). |
| Database schema | Yes | `docs/database-schema.md`. |
| Backend API | Yes | FastAPI routes for upload, status, result, history, correction, search, reconciliation, and reprocessing. |
| Frontend | Yes | Streamlit UI in `frontend/`. |
| PDF, image, Excel, CSV pipelines | Yes | PDF, raster, XLSX, and CSV exercised. XLS parser implemented via `xlrd`, but not executed in this offline environment. |
| Automated tests | Yes | 15 passed; see `evaluation/test-results.txt`. |
| Evaluation report | Yes | Six synthetic labeled documents; 48/48 fields correct in this run. See caveats in `evaluation/report.md`. |
| Walkthrough recording | Not included | Record a short browser walkthrough after starting the stack; recommended sequence is upload → inspect status → correct a field → compare two records → search. |
| AI prompts and disclosure | Yes | `docs/ai-prompts-and-disclosure.md`. |

## Environment verification gaps

- The Streamlit UI source is included. Run `pip install -r frontend/requirements.txt` and `streamlit run frontend/streamlit_app.py` to verify it in the target environment.
- Docker Compose is configured but was not launched here; Redis/Celery/PostgreSQL operation must be checked in the target environment.
- The LLM/embedding provider path was not exercised without an API key.
- The default local test path uses SQLite and FastAPI BackgroundTasks. Use the Compose queue for durable background processing.
