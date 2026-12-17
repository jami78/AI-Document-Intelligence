from __future__ import annotations

from decimal import Decimal, InvalidOperation

from .schema import InvoiceData, ValidationIssue

REQUIRED_FIELDS = [
    "invoice_number", "invoice_date", "supplier_name", "customer_name",
    "subtotal", "tax", "total", "currency",
]


def _decimal(value) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def validate_invoice(invoice: InvoiceData, duplicate_matches: list[str] | None = None) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for field in REQUIRED_FIELDS:
        value = getattr(invoice, field)
        if value is None or (isinstance(value, str) and not value.strip()):
            issues.append(ValidationIssue(
                code="missing_field", field=field, severity="error",
                message=f"{field.replace('_', ' ').capitalize()} is missing; verify the source document.",
            ))

    monetary = {name: _decimal(getattr(invoice, name)) for name in ("subtotal", "tax", "total")}
    for field, value in monetary.items():
        if value is not None and value < 0:
            issues.append(ValidationIssue(
                code="negative_amount", field=field, severity="error",
                message=f"{field.capitalize()} is negative; check sign and source formatting.",
            ))

    subtotal, tax, total = monetary["subtotal"], monetary["tax"], monetary["total"]
    if subtotal is not None and tax is not None and total is not None:
        difference = abs((subtotal + tax) - total)
        tolerance = max(Decimal("0.02"), abs(total) * Decimal("0.001"))
        if difference > tolerance:
            issues.append(ValidationIssue(
                code="subtotal_tax_total_mismatch", field="total", severity="error",
                message=f"Subtotal + tax differs from total by {difference:.2f} (tolerance {tolerance:.2f}).",
            ))

    line_amounts = []
    for index, item in enumerate(invoice.line_items):
        quantity = _decimal(item.quantity)
        unit_price = _decimal(item.unit_price)
        amount = _decimal(item.amount)
        if quantity is not None and unit_price is not None and amount is not None:
            expected = quantity * unit_price
            tolerance = max(Decimal("0.02"), abs(amount) * Decimal("0.001"))
            if abs(expected - amount) > tolerance:
                issues.append(ValidationIssue(
                    code="line_item_extension_mismatch", field=f"line_items.{index}.amount", severity="error",
                    message=f"Line item {index + 1}: quantity × unit price does not equal line amount.",
                ))
        if amount is not None:
            line_amounts.append(amount)

    if line_amounts and subtotal is not None:
        line_sum = sum(line_amounts, Decimal("0"))
        tolerance = max(Decimal("0.02"), abs(subtotal) * Decimal("0.001"))
        if abs(line_sum - subtotal) > tolerance:
            issues.append(ValidationIssue(
                code="line_items_subtotal_mismatch", field="subtotal", severity="warning",
                message=f"Sum of extracted line items ({line_sum:.2f}) differs from subtotal ({subtotal:.2f}).",
            ))
    elif not invoice.line_items:
        issues.append(ValidationIssue(
            code="line_items_not_extracted", field="line_items", severity="warning",
            message="No line items were confidently extracted; review the source document.",
        ))

    for duplicate_id in duplicate_matches or []:
        issues.append(ValidationIssue(
            code="duplicate_invoice", field="invoice_number", severity="error",
            message=f"Potential duplicate invoice: another document ({duplicate_id}) has the same supplier and invoice number.",
        ))

    return issues


def requires_manual_review(issues: list[ValidationIssue]) -> bool:
    return any(issue.severity == "error" or issue.severity == "warning" for issue in issues)
