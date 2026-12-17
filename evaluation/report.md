# Evaluation report

**Run date:** 17 December 2026  
**Pipeline:** rules-based baseline, no external LLM API key  
**Dataset:** six generated, labeled invoice examples

## Results

| Metric | Measured result |
|---|---:|
| Documents attempted | 6 |
| Documents processed successfully | 6 / 6 |
| Document success rate | 100.00% |
| Document failure rate | 0.00% |
| Required scalar fields correct | 48 / 48 |
| Field-level accuracy | 100.00% |
| Documents with line items detected | 6 / 6 (100.00%) |
| Mean single-document processing time | 0.429 seconds |
| Median single-document processing time | 0.384 seconds |

## Dataset composition and per-file timings

| Input | Reader path | Time (seconds) | Scalar field match |
|---|---|---:|---:|
| Digital PDF | PyMuPDF embedded text | 0.007 | 8 / 8 |
| Scanned PDF | PyMuPDF render + Tesseract OCR | 1.030 | 8 / 8 |
| JPG image | Pillow + Tesseract OCR | 0.760 | 8 / 8 |
| TIFF image | Pillow + Tesseract OCR | 0.770 | 8 / 8 |
| XLSX workbook (two sheets) | openpyxl read-only | 0.005 | 8 / 8 |
| CSV | pandas | 0.003 | 8 / 8 |

The eight scalar fields scored were invoice number, invoice date, supplier name, customer name, subtotal, tax, total, and currency. Numeric fields were compared with an absolute tolerance of 0.01. Every sample also included a single known line item, which was detected in all six files.

The exact machine-readable result is in `latest_results.json`; regenerate it with `python scripts/evaluate.py` after regenerating the samples if needed.

## Automated tests

`python -m pytest -q` completed with **15 passed**. Tests cover digital PDF extraction, mixed two-page digital/scanned PDF page handling, OCR of raster images, XLSX multi-sheet parsing, CSV parsing, corrupt PDF behavior, baseline extraction, validation failures, duplicate flags, service success/failure paths, PDF-to-PDF and PDF-to-spreadsheet reconciliation, API upload/status/correction/history/reprocessing, and keyword search.

## Limitations / honest interpretation

- Six synthetic documents are a smoke test, not a representative invoice corpus. The 100% result must not be presented as production accuracy.
- The labeled documents use a consistent layout and English text. Real-world supplier templates, handwriting, stamps, skew, blur, multiple currencies, taxes, tables spanning pages, and low-quality scans will reduce accuracy until tested and tuned.
- XLS parsing is implemented through the `xlrd` engine declared in `requirements.txt`, but was not included in this offline evaluation run. The environment did not have `xlrd`, and package installation was unavailable during this build.
- The optional LLM extraction and OpenAI embedding paths were not exercised because no API key was configured.
- Celery/Redis and PostgreSQL are configured in Docker Compose but were not launched in this environment. The test suite exercised the local FastAPI background-task path.
- The frontend was subsequently replaced with Streamlit. Its runtime was not exercised in the original backend evaluation; install `frontend/requirements.txt` and run the dashboard in the target environment.
- No 1,000-page performance or concurrent throughput benchmark was run. The PDF reader processes pages sequentially and updates progress periodically; full-scale latency, memory use, and queue throughput still need measurement.

## Recommended next evaluation

Use a held-out, permission-cleared set from multiple suppliers and document types. Double-label each invoice; separately score extraction precision/recall and exact-match accuracy by field, line-item precision/recall, arithmetic-validation precision, duplicate-detection precision/recall, manual-review rate, p50/p95/p99 latency, pages per minute, throughput under concurrency, and failure categories. Include adversarial or malformed files and multi-invoice PDF bundles.
