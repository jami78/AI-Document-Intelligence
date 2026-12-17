from fastapi.testclient import TestClient

from app import main
from app.database import get_db


def test_upload_status_and_manual_correction(tmp_path, db_factory, monkeypatch):
    storage = tmp_path / "storage"
    storage.mkdir()
    monkeypatch.setattr(main, "STORAGE_DIR", storage)
    monkeypatch.setattr(main, "SessionLocal", db_factory)

    def override_db():
        db = db_factory()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(main.app) as client:
            content = (
                "Invoice Number,INV-API-1\nInvoice Date,2026-11-25\nSupplier,Acme Supplies Ltd\n"
                "Customer,Northwind Traders\nCurrency,USD\nSubtotal,200\nTax,20\nGrand Total,220\n"
            )
            response = client.post("/documents", files=[("files", ("invoice.csv", content, "text/csv"))])
            assert response.status_code == 202, response.text
            document_id = response.json()[0]["id"]
            details = client.get(f"/documents/{document_id}")
            assert details.status_code == 200
            assert details.json()["extracted_data"]["invoice_number"] == "INV-API-1"
            searched = client.get("/search", params={"q": "INV-API-1", "mode": "keyword"})
            assert searched.status_code == 200, searched.text
            assert searched.json()["total"] == 1
            correction = client.patch(f"/documents/{document_id}", json={"total": 221, "changed_by": "qa"})
            assert correction.status_code == 200, correction.text
            history = client.get(f"/documents/{document_id}/history")
            assert len(history.json()["revisions"]) == 1
            rerun = client.post(f"/documents/{document_id}/reprocess")
            assert rerun.status_code == 202, rerun.text
            after_rerun = client.get(f"/documents/{document_id}")
            assert after_rerun.json()["extracted_data"]["invoice_number"] == "INV-API-1"
    finally:
        main.app.dependency_overrides.clear()



def test_llm_review_endpoint_adds_advisory_findings(tmp_path, db_factory, monkeypatch):
    from app.schema import LLMReviewFinding, LLMReviewReport

    storage = tmp_path / "storage"
    storage.mkdir()
    monkeypatch.setattr(main, "STORAGE_DIR", storage)
    monkeypatch.setattr(main, "SessionLocal", db_factory)
    monkeypatch.setattr(main, "OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(
        main,
        "llm_review_invoice",
        lambda text, invoice: LLMReviewReport(
            document_type="invoice",
            looks_like_invoice=True,
            summary="One value appears inconsistent.",
            findings=[LLMReviewFinding(field="total", message="Extracted total is not supported.", evidence="Grand Total: 220.00")],
        ),
    )

    def override_db():
        db = db_factory()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(main.app) as client:
            content = (
                "Invoice Number,INV-LLM-1\nInvoice Date,2026-11-25\nSupplier,Acme Supplies Ltd\n"
                "Customer,Northwind Traders\nCurrency,USD\nSubtotal,200\nTax,20\nGrand Total,220\n"
            )
            upload = client.post("/documents", files=[("files", ("invoice.csv", content, "text/csv"))])
            assert upload.status_code == 202, upload.text
            document_id = upload.json()[0]["id"]
            response = client.post(f"/documents/{document_id}/llm-review")
            assert response.status_code == 200, response.text
            assert response.json()["document_type"] == "invoice"
            assert response.json()["findings"][0]["field"] == "total"
            assert any(issue["code"] == "llm_review_finding" for issue in response.json()["validation_errors"])
            history = client.get(f"/documents/{document_id}/history").json()
            assert any(event["event"] == "llm_review_completed" for event in history["events"])
    finally:
        main.app.dependency_overrides.clear()


def test_llm_review_requires_openai_key(tmp_path, db_factory, monkeypatch):
    storage = tmp_path / "storage"
    storage.mkdir()
    monkeypatch.setattr(main, "STORAGE_DIR", storage)
    monkeypatch.setattr(main, "SessionLocal", db_factory)
    monkeypatch.setattr(main, "OPENAI_API_KEY", "")

    def override_db():
        db = db_factory()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(main.app) as client:
            response = client.post("/documents/no-such-document/llm-review")
            assert response.status_code == 503
            assert "OPENAI_API_KEY" in response.json()["detail"]
    finally:
        main.app.dependency_overrides.clear()
