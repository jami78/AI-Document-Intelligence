from __future__ import annotations

import csv
import json
from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFont
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evaluation" / "sample_dataset"
OUT.mkdir(parents=True, exist_ok=True)

FIELDS = [
    ("Invoice Number", "INV-EVAL-001"),
    ("Invoice Date", "2026-11-20"),
    ("Supplier", "Acme Supplies Ltd"),
    ("Customer", "Northwind Traders"),
    ("Currency", "USD"),
]
LINE_ITEM = ["Consulting Services", "2", "100.00", "200.00"]
TAIL = [("Subtotal", "200.00"), ("Tax", "20.00"), ("Grand Total", "220.00")]


def invoice_text(invoice_no="INV-EVAL-001"):
    return "\n".join([
        f"Invoice Number: {invoice_no}",
        "Invoice Date: 2026-11-20",
        "Supplier: Acme Supplies Ltd",
        "Customer: Northwind Traders",
        "Currency: USD",
        "Description | Quantity | Unit Price | Amount",
        "Consulting Services | 2 | 100.00 | 200.00",
        "Subtotal: 200.00",
        "Tax: 20.00",
        "Grand Total: 220.00",
    ])


def make_image(text: str, path: Path):
    image = Image.new("RGB", (1650, 1100), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 42)
    except OSError:
        font = ImageFont.load_default()
    y = 70
    for line in text.splitlines():
        draw.text((70, y), line, fill="black", font=font)
        y += 90
    image.save(path)
    return image


def main():
    for path in OUT.iterdir():
        if path.is_file():
            path.unlink()
    truth = []

    # Digital PDF: exercises embedded text extraction.
    pdf_path = OUT / "01_digital_invoice.pdf"
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_textbox(fitz.Rect(45, 45, 550, 790), invoice_text(), fontsize=12)
    pdf.save(pdf_path)
    pdf.close()
    truth.append({"file": pdf_path.name, "invoice_number": "INV-EVAL-001"})

    # Scanned PDF: a single raster page exercises per-page OCR.
    image = make_image(invoice_text("INV-EVAL-002"), OUT / "scan-source.png")
    scanned_pdf_path = OUT / "02_scanned_invoice.pdf"
    pdf = fitz.open()
    page = pdf.new_page(width=595, height=842)
    pix = fitz.Pixmap(str(OUT / "scan-source.png"))
    page.insert_image(page.rect, pixmap=pix)
    pdf.save(scanned_pdf_path)
    pdf.close()
    (OUT / "scan-source.png").unlink()
    truth.append({"file": scanned_pdf_path.name, "invoice_number": "INV-EVAL-002"})

    # Raster image and TIFF exercise direct image OCR.
    jpg_path = OUT / "03_photo_invoice.jpg"
    make_image(invoice_text("INV-EVAL-003"), jpg_path)
    truth.append({"file": jpg_path.name, "invoice_number": "INV-EVAL-003"})

    tiff_path = OUT / "04_tiff_invoice.tiff"
    make_image(invoice_text("INV-EVAL-004"), tiff_path).save(tiff_path, format="TIFF")
    truth.append({"file": tiff_path.name, "invoice_number": "INV-EVAL-004"})

    # XLSX with a key/value block and a line-item table.
    xlsx_path = OUT / "05_invoice.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "Invoice"
    for label, value in [*FIELDS[:], *TAIL[:2], TAIL[2]]:
        sheet.append([label, value])
    sheet.append(["Description", "Quantity", "Unit Price", "Amount"])
    sheet.append(LINE_ITEM)
    book.create_sheet("Supporting data").append(["PO reference", "PO-1005"])
    book.save(xlsx_path)
    truth.append({"file": xlsx_path.name, "invoice_number": "INV-EVAL-001"})

    # CSV key/value representation.
    csv_path = OUT / "06_invoice.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Field", "Value", "", ""])
        for label, value in [*FIELDS, *TAIL]:
            writer.writerow([label, value, "", ""])
        writer.writerow(["Description", "Quantity", "Unit Price", "Amount"])
        writer.writerow(LINE_ITEM)
    truth.append({"file": csv_path.name, "invoice_number": "INV-EVAL-001"})

    (OUT / "ground_truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")
    print(f"Created {len(truth)} synthetic evaluation documents in {OUT}")


if __name__ == "__main__":
    main()
