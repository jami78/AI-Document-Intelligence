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
