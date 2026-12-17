from pathlib import Path

import fitz
import pytest
from PIL import Image, ImageDraw, ImageFont
from openpyxl import Workbook

from app.processing import extract_document_content, extract_invoice, rule_based_extract

INVOICE_TEXT = """Invoice Number: INV-1001
Invoice Date: 2026-11-20
Supplier: Acme Supplies Ltd
Customer: Northwind Traders
Currency: USD
Description | Quantity | Unit Price | Amount
Consulting Services | 2 | 100.00 | 200.00
Subtotal: 200.00
Tax: 20.00
Grand Total: 220.00
"""


def test_digital_pdf_and_extraction(tmp_path):
    path = tmp_path / "invoice.pdf"
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_textbox(fitz.Rect(50, 50, 550, 750), INVOICE_TEXT, fontsize=12)
    pdf.save(path)
    pdf.close()

    text, pages = extract_document_content(path)
    invoice = rule_based_extract(text)
    assert pages == 1
    assert invoice.invoice_number == "INV-1001"
    assert invoice.supplier_name == "Acme Supplies Ltd"
    assert invoice.total == 220.0
    assert len(invoice.line_items) == 1


def test_xlsx_multisheet_parsing(tmp_path):
    path = tmp_path / "invoice.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "Invoice"
    for row in [
        ["Invoice Number", "INV-1002"], ["Invoice Date", "2026-11-21"],
        ["Supplier", "Acme Supplies Ltd"], ["Customer", "Northwind Traders"],
        ["Currency", "USD"], ["Description", "Quantity", "Unit Price", "Amount"],
        ["Consulting Services", 2, 100, 200], ["Subtotal", 200], ["Tax", 20], ["Grand Total", 220],
    ]:
        sheet.append(row)
    second = book.create_sheet("Notes")
    second.append(["Internal reference", "PO-77"])
    book.save(path)

    text, sheets = extract_document_content(path)
    invoice = rule_based_extract(text)
    assert sheets == 2
    assert "Sheet: Notes" in text
    assert invoice.invoice_number == "INV-1002"
    assert invoice.total == 220.0


def test_csv_parsing(tmp_path):
    path = tmp_path / "invoice.csv"
    path.write_text(
        "Field,Value\nInvoice Number,INV-1003\nInvoice Date,2026-11-22\nSupplier,Acme Supplies Ltd\n"
        "Customer,Northwind Traders\nCurrency,USD\nSubtotal,200.00\nTax,20.00\nGrand Total,220.00\n",
        encoding="utf-8",
    )
    text, count = extract_document_content(path)
    invoice = rule_based_extract(text)
    assert count == 1
    assert invoice.invoice_number == "INV-1003"
    assert invoice.subtotal == 200.0


def test_ocr_image(tmp_path):
    path = tmp_path / "scan.png"
    image = Image.new("RGB", (1500, 950), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 40)
    except OSError:
        font = ImageFont.load_default()
    y = 70
    for line in INVOICE_TEXT.splitlines():
        draw.text((60, y), line, fill="black", font=font)
        y += 75
    image.save(path)
    text, frames = extract_document_content(path)
    invoice = rule_based_extract(text)
    assert frames == 1
    assert invoice.invoice_number == "INV-1001"
    assert invoice.total == 220.0


def test_corrupted_pdf_raises(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"not a pdf")
    with pytest.raises(Exception):
        extract_document_content(path)


def test_llm_provider_is_opt_in(monkeypatch):
    monkeypatch.setattr("app.processing.OPENAI_API_KEY", "")
    invoice, mode = extract_invoice(INVOICE_TEXT)
    assert mode == "rules_baseline_no_api_key"
    assert invoice.total == 220.0


def test_mixed_multpage_pdf_uses_text_and_page_ocr(tmp_path):
    path = tmp_path / "mixed.pdf"
    image = Image.new("RGB", (1200, 500), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 44)
    except OSError:
        font = ImageFont.load_default()
    draw.text((50, 150), "Second page scanned token 98765", fill="black", font=font)
    image_path = tmp_path / "page.png"
    image.save(image_path)
    pdf = fitz.open()
    first = pdf.new_page()
    first.insert_text((50, 80), "Digital first page contains embedded searchable text.", fontsize=14)
    second = pdf.new_page()
    second.insert_image(second.rect, filename=str(image_path))
    pdf.save(path)
    pdf.close()

    text, pages = extract_document_content(path)
    assert pages == 2
    assert "embedded searchable text" in text
    assert "98765" in text


def test_missing_tesseract_has_actionable_message(monkeypatch):
    from app import processing

    def missing_executable(*args, **kwargs):
        raise processing.pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(processing.pytesseract, "image_to_string", missing_executable)
    with pytest.raises(RuntimeError, match="Install Tesseract") as error:
        processing.ocr_image(Image.new("RGB", (20, 20), "white"))
    assert "TESSERACT_CMD" in str(error.value)
