# Suggested recorded walkthrough (2–4 minutes)

The screen recording is intentionally left to the candidate so it can show their own local running environment and explain design choices naturally.

1. **Start the services.** Show the API docs and the Streamlit dashboard. Mention that local mode uses SQLite + FastAPI BackgroundTasks; the Compose profile adds PostgreSQL + Redis + Celery.
2. **Upload a small batch.** Select the included digital PDF, scanned PDF, XLSX, and CSV examples from `evaluation/sample_dataset/`. Show that uploads return immediately and the queue status progresses.
3. **Inspect extracted data.** Open a digital invoice and a scanned invoice. Show invoice number/date, parties, totals, line item and extracted text.
4. **Demonstrate validation.** Correct the total to a deliberately wrong value, save, and show that subtotal + tax validation flags the discrepancy. Correct it back and show the revision history through the API endpoint.
5. **Cross-verify.** Select the PDF and XLSX records for the same sample invoice and use the Cross-verify tab. Then select two records with differing invoice values to show mismatches.
6. **Search and reprocess.** Search by invoice number, then use the reprocess action on a failed record if one is available.
7. **Close with evaluation boundaries.** State the measured synthetic baseline results and explicitly say that a representative real-world labeled dataset, production throughput benchmark, external LLM run, and full deployment test remain future work.
