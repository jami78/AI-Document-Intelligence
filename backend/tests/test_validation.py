from app.schema import InvoiceData, InvoiceLineItem
from app.validation import validate_invoice, requires_manual_review


def test_valid_invoice_is_not_flagged():
    invoice = InvoiceData(
        invoice_number="INV-1", invoice_date="2026-10-01", supplier_name="A", customer_name="B",
        subtotal=200, tax=20, total=220, currency="USD",
        line_items=[InvoiceLineItem(description="Work", quantity=2, unit_price=100, amount=200)],
    )
    issues = validate_invoice(invoice)
    assert issues == []
    assert not requires_manual_review(issues)


def test_missing_and_arithmetic_errors_are_flagged():
    invoice = InvoiceData(invoice_number="INV-2", subtotal=100, tax=10, total=150, line_items=[])
    issues = validate_invoice(invoice)
    codes = {issue.code for issue in issues}
    assert "missing_field" in codes
    assert "subtotal_tax_total_mismatch" in codes
    assert "line_items_not_extracted" in codes
    assert requires_manual_review(issues)


def test_line_item_extension_is_checked():
    invoice = InvoiceData(
        invoice_number="INV-3", subtotal=100, tax=0, total=100,
        line_items=[InvoiceLineItem(description="Work", quantity=2, unit_price=40, amount=100)],
    )
    assert any(i.code == "line_item_extension_mismatch" for i in validate_invoice(invoice))


def test_duplicate_invoice_flag():
    invoice = InvoiceData(invoice_number="INV-4")
    assert any(i.code == "duplicate_invoice" for i in validate_invoice(invoice, ["existing-doc-id"]))
