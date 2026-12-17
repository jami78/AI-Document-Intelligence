"""Simple Streamlit frontend for the Document Intelligence FastAPI backend."""
from __future__ import annotations

import json
import os
from typing import Any

import requests
import streamlit as st

st.set_page_config(
    page_title="Document Intelligence",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded",
)

DEFAULT_API_URL = os.getenv("DOCUMENT_API_URL", "http://localhost:8000").rstrip("/")
ALLOWED_TYPES = ["pdf", "jpg", "jpeg", "png", "tif", "tiff", "xlsx", "xls", "csv"]


def api_call(method: str, path: str, **kwargs: Any) -> Any:
    """Call the backend and raise a readable exception for the UI."""
    headers = kwargs.pop("headers", {})
    try:
        response = requests.request(
            method,
            f"{st.session_state.api_url}{path}",
            headers=headers,
            timeout=kwargs.pop("timeout", 60),
            **kwargs,
        )
    except requests.RequestException as exc:
        raise RuntimeError(
            f"Could not connect to the API at {st.session_state.api_url}. "
            "Start the FastAPI backend and check the URL. "
            f"Details: {exc}"
        ) from exc

    if not response.ok:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        raise RuntimeError(f"API returned HTTP {response.status_code}: {detail}")
    if response.status_code == 204 or not response.content:
        return None
    return response.json()


def show_api_error(exc: Exception) -> None:
    message = str(exc)
    st.error(message)
    if "Tesseract" in message or "tesseract" in message:
        st.info(
            "Install Tesseract OCR on the machine running the **backend**, not just the "
            "machine/browser running Streamlit. Then restart the backend and click "
            "**Reprocess** for the failed document. See the README's Tesseract setup section."
        )


def get_documents(query: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"limit": limit}
    if query:
        params["q"] = query
    result = api_call("GET", "/documents", params=params)
    return result or []


# Sidebar connection settings.
st.sidebar.title("⚙️ Connection")
st.sidebar.text_input("FastAPI URL", value=DEFAULT_API_URL, key="api_url")
st.sidebar.caption("Local demo connection. No shared API key is required.")

st.title("📄 Document Intelligence")
st.caption("Upload invoices, extract structured data, validate amounts, and reconcile documents.")

try:
    health = api_call("GET", "/health", timeout=10)
    st.sidebar.success(f"API connected · {health.get('queue_mode', 'unknown queue')}")
except Exception as exc:
    st.sidebar.error("API unavailable")
    st.sidebar.caption(str(exc))
    st.warning("Start the FastAPI backend before using the dashboard.")
    st.stop()

upload_tab, review_tab, search_tab, reconcile_tab = st.tabs(
    ["Upload documents", "Review & correct", "Search", "Cross-verify"]
)

with upload_tab:
    st.subheader("Upload documents")
    st.write("You can select several PDFs, images, Excel workbooks, or CSV files at once.")
    uploaded_files = st.file_uploader(
        "Choose files",
        type=ALLOWED_TYPES,
        accept_multiple_files=True,
        help="Supported: PDF, JPG, PNG, TIFF, XLSX, XLS, CSV. The backend enforces its configured file-size limit.",
    )
    if st.button("Upload and process", type="primary", disabled=not uploaded_files):
        multipart = [
            ("files", (file.name, file.getvalue(), file.type or "application/octet-stream"))
            for file in uploaded_files
        ]
        with st.spinner("Uploading documents and creating processing jobs..."):
            try:
                created = api_call("POST", "/documents", files=multipart, timeout=180)
                st.session_state.last_uploaded_ids = [item["id"] for item in created]
                st.success(f"Accepted {len(created)} document(s). Processing runs in the backend.")
                st.dataframe(
                    [{"filename": item["original_filename"], "id": item["id"], "status": item["status"]}
                     for item in created],
                    use_container_width=True,
                    hide_index=True,
                )
            except Exception as exc:
                show_api_error(exc)

    if st.session_state.get("last_uploaded_ids"):
        st.caption("Recently uploaded document IDs")
        st.code("\n".join(st.session_state.last_uploaded_ids))

    st.divider()
    st.subheader("Processing queue")

    @st.fragment(run_every="3s")
    def live_queue() -> None:
        try:
            documents = get_documents(limit=100)
            if not documents:
                st.info("No documents have been uploaded yet.")
                return
            rows = [
                {
                    "Filename": doc["original_filename"],
                    "Status": doc["status"],
                    "Stage": doc["stage"],
                    "Progress": f"{doc['progress']}%",
                    "Pages": doc["page_count"],
                    "Updated": doc["updated_at"],
                }
                for doc in documents
            ]
            st.dataframe(rows, use_container_width=True, hide_index=True)
        except Exception as exc:
            show_api_error(exc)

    live_queue()
    st.caption("Queue status refreshes automatically every three seconds while this page is open.")

with review_tab:
    st.subheader("Inspect and correct an extracted invoice")
    try:
        docs = get_documents(limit=200)
    except Exception as exc:
        show_api_error(exc)
        docs = []

    if docs:
        options = {
            f"{doc['original_filename']} · {doc['status']} · {doc['id'][:8]}": doc["id"]
            for doc in docs
        }
        selected_label = st.selectbox("Select a document", list(options))
        selected_id = options[selected_label]
        try:
            document = api_call("GET", f"/documents/{selected_id}")
            col1, col2, col3 = st.columns(3)
            col1.metric("Status", document["status"])
            col2.metric("Progress", f"{document['progress']}%")
            col3.metric("Pages / sheets", document["page_count"])

            if document.get("processing_error"):
                st.error(f"Processing error: {document['processing_error']}")
                if "Tesseract" in document["processing_error"]:
                    st.info(
                        "Install Tesseract on the backend machine, restart FastAPI, then use Reprocess below. "
                        "The existing uploaded file can be reused; you do not need to upload it again."
                    )
                if st.button("Reprocess this document"):
                    try:
                        api_call("POST", f"/documents/{selected_id}/reprocess")
                        st.success("Document queued for reprocessing.")
                        st.rerun()
                    except Exception as exc:
                        show_api_error(exc)

            invoice = document.get("extracted_data")
            if invoice is not None:
                st.markdown("#### Extracted invoice data")
                st.json(invoice, expanded=True)

                st.markdown("#### Manual correction")
                st.caption("Edit the JSON, preserving field names. Use null for unknown values and [] for no line items.")
                with st.form(f"correction_form_{selected_id}"):
                    edited_json = st.text_area(
                        "Invoice JSON",
                        value=json.dumps(invoice, indent=2, ensure_ascii=False),
                        height=360,
                    )
                    changed_by = st.text_input("Reviewer", value="streamlit_user")
                    save = st.form_submit_button("Save corrections and revalidate", type="primary")
                if save:
                    try:
                        corrected = json.loads(edited_json)
                        if not isinstance(corrected, dict):
                            raise ValueError("The invoice data must be a JSON object.")
                        corrected["changed_by"] = changed_by.strip() or "streamlit_user"
                        updated = api_call("PATCH", f"/documents/{selected_id}", json=corrected)
                        st.success("Corrections saved. Validation has been rerun.")
                        st.json(updated.get("extracted_data"), expanded=True)
                        st.rerun()
                    except (json.JSONDecodeError, ValueError) as exc:
                        st.error(f"Invalid JSON: {exc}")
                    except Exception as exc:
                        show_api_error(exc)
            elif document["status"] in {"queued", "processing"}:
                st.info("Extraction is still in progress. This document's status will update on refresh.")

            st.markdown("#### LLM verification")
            st.caption("A second-pass review compares the extracted values with the source text. Findings are advisory and never overwrite extracted values.")
            if st.button("Run LLM verification", key=f"llm_review_{selected_id}", type="secondary"):
                try:
                    review = api_call("POST", f"/documents/{selected_id}/llm-review", timeout=120)
                    document["validation_errors"] = review.get("validation_errors", document.get("validation_errors", []))
                    st.success(f"Review complete · document type: {review.get('document_type', 'uncertain')}")
                    st.write(review.get("summary", ""))
                    findings = review.get("findings", [])
                    if findings:
                        for finding in findings:
                            st.warning(f"**{finding.get('field', 'Document')}** — {finding.get('message', '')}")
                            if finding.get("evidence"):
                                st.caption(f"Source evidence: {finding['evidence']}")
                    else:
                        st.success("The LLM found no clear extraction conflicts.")
                    st.info(review.get("note", ""))
                except Exception as exc:
                    show_api_error(exc)
                    if "OPENAI_API_KEY" in str(exc):
                        st.info("Add OPENAI_API_KEY to backend/.env and restart FastAPI. The shared API_KEY has been removed; this is the separate provider key.")

            issues = document.get("validation_errors") or []
            st.markdown("#### Validation")
            if issues:
                for issue in issues:
                    prefix = "❌" if issue.get("severity") == "error" else "⚠️"
                    st.write(f"{prefix} **{issue.get('field') or issue.get('code')}** — {issue.get('message')}")
            else:
                st.success("No validation issues reported.")

            st.markdown("#### Extracted source text")
            try:
                text_result = api_call("GET", f"/documents/{selected_id}/text", timeout=180)
                extracted_text = text_result.get("text") or ""
                st.caption(f"{len(extracted_text):,} characters · plain text from the document reader/OCR")
                st.text_area("Extracted text (read-only)", value=extracted_text, height=420, disabled=True)
                st.download_button(
                    "Download extracted text (.txt)",
                    data=extracted_text,
                    file_name=f"{document['original_filename']}.txt",
                    mime="text/plain",
                    key=f"download_text_{selected_id}",
                )
            except Exception as exc:
                show_api_error(exc)

            with st.expander("Processing history and correction revisions"):
                history = api_call("GET", f"/documents/{selected_id}/history")
                st.write("Events")
                st.json(history.get("events", []))
                st.write("Revisions")
                st.json(history.get("revisions", []))
        except Exception as exc:
            show_api_error(exc)
    else:
        st.info("Upload a document first.")

with search_tab:
    st.subheader("Search processed documents")
    with st.form("search_form"):
        query = st.text_input("Search by filename, supplier, invoice number, or extracted text")
        mode = st.selectbox("Search mode", ["keyword", "semantic"])
        search_clicked = st.form_submit_button("Search")
    if search_clicked:
        if not query.strip():
            st.warning("Enter a search term.")
        else:
            try:
                result = api_call("GET", "/search", params={"q": query, "mode": mode, "limit": 50})
                st.write(f"Found {result['total']} matching candidate(s).")
                if result["items"]:
                    st.dataframe(
                        [{
                            "Filename": item["original_filename"],
                            "Status": item["status"],
                            "Invoice number": (item.get("extracted_data") or {}).get("invoice_number"),
                            "Supplier": (item.get("extracted_data") or {}).get("supplier_name"),
                            "Total": (item.get("extracted_data") or {}).get("total"),
                            "ID": item["id"],
                        } for item in result["items"]],
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    st.info("No matches found.")
            except Exception as exc:
                show_api_error(exc)

with reconcile_tab:
    st.subheader("PDF–PDF and PDF–spreadsheet cross-verification")
    st.write("Select two or more processed documents. The backend compares extracted invoice fields and line items.")
    try:
        ready_docs = [doc for doc in get_documents(limit=200) if doc.get("extracted_data")]
    except Exception as exc:
        show_api_error(exc)
        ready_docs = []

    if len(ready_docs) < 2:
        st.info("At least two documents with extracted invoice data are needed for reconciliation.")
    else:
        labels = {
            f"{doc['original_filename']} · {doc['file_type']} · {doc['id'][:8]}": doc["id"]
            for doc in ready_docs
        }
        selected_labels = st.multiselect("Documents to compare (2–20)", list(labels))
        if st.button("Run cross-verification", type="primary", disabled=len(selected_labels) < 2 or len(selected_labels) > 20):
            try:
                result = api_call("POST", "/reconcile", json={"document_ids": [labels[label] for label in selected_labels]})
                if result.get("all_compared_fields_consistent"):
                    st.success(result.get("recommendation", "All selected fields are consistent."))
                else:
                    st.warning(result.get("recommendation", "Differences found; manual review required."))
                st.write(f"Comparison type: `{result.get('cross_format_check')}`")
                st.dataframe(
                    [{
                        "Field": row["field"],
                        "Consistent": row["consistent"],
                        "Values": json.dumps(row["values"], ensure_ascii=False),
                        "Note": row.get("note"),
                    } for row in result.get("comparisons", [])],
                    use_container_width=True,
                    hide_index=True,
                )
            except Exception as exc:
                show_api_error(exc)
