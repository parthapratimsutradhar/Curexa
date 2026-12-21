from io import BytesIO

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.html import escape
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.accounts.services.patient_services import get_patient
from apps.core.utilities.jwt_authentication import jwt_cookie_required
from apps.orders.models import Invoice
from apps.orders.models.order_item_model import OrderItem


def _format_inr(amount):
    return f"INR {amount:,.2f}"


def _paragraph(value, style):
    return Paragraph(escape(str(value or "")).replace("\n", "<br/>"), style)


@jwt_cookie_required
def order_invoice(request, pk):
    patient = get_patient(request.user.id)
    invoice = get_object_or_404(
        Invoice.objects.select_related("order", "patient__patient"),
        order_id=pk,
        patient=patient,
    )
    order_items = OrderItem.objects.filter(order_id=pk).select_related("medicine").order_by("id")

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"Curexa Invoice {invoice.invoice_number}",
    )
    styles = getSampleStyleSheet()
    title_style = styles["Title"]
    body_style = styles["BodyText"]
    small_style = ParagraphStyle("InvoiceSmall", parent=body_style, fontSize=8, leading=10)
    right_style = ParagraphStyle("InvoiceRight", parent=body_style, alignment=TA_RIGHT)

    story = [
        Paragraph("Curexa", title_style),
        Paragraph("Order invoice", styles["Heading2"]),
        Spacer(1, 4 * mm),
        _paragraph(f"Invoice number: {invoice.invoice_number}", body_style),
        _paragraph(f"Issued: {invoice.issued_at:%d %b %Y}", body_style),
        _paragraph(f"Order ID: {pk}", small_style),
        Spacer(1, 4 * mm),
        _paragraph(f"Patient: {patient.patient.get_full_name()}", body_style),
        _paragraph(patient.patient.email, body_style),
    ]
    delivery_address = invoice.order.delivery_address_snapshot or invoice.billing_address
    if delivery_address:
        story.extend([
            _paragraph("Address saved with invoice:", body_style),
            _paragraph(delivery_address, small_style),
        ])
    if invoice.order.delivery_phone_snapshot:
        story.append(_paragraph(f"Delivery phone: {invoice.order.delivery_phone_snapshot}", body_style))
    story.append(Spacer(1, 6 * mm))

    table_rows = [[
        Paragraph("Medicine", body_style),
        Paragraph("Qty", right_style),
        Paragraph("Unit price", right_style),
        Paragraph("Line total", right_style),
    ]]
    for item in order_items:
        table_rows.append([
            _paragraph(item.medicine.name, small_style),
            Paragraph(str(item.quantity), right_style),
            Paragraph(_format_inr(item.unit_price), right_style),
            Paragraph(_format_inr(item.total_price), right_style),
        ])
    if len(table_rows) == 1:
        table_rows.append([Paragraph("No items recorded", small_style), "", "", ""])

    items_table = Table(table_rows, colWidths=[76 * mm, 14 * mm, 42 * mm, 42 * mm], repeatRows=1)
    items_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.black),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.lightgrey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.extend([items_table, Spacer(1, 6 * mm)])

    totals = [
        ["Subtotal", _format_inr(invoice.subtotal)],
        ["Tax", _format_inr(invoice.tax_amount)],
        ["Discount", _format_inr(invoice.discount_amount)],
        ["Total", _format_inr(invoice.total_amount)],
    ]
    totals_table = Table(totals, colWidths=[108 * mm, 66 * mm], hAlign="RIGHT")
    totals_table.setStyle(TableStyle([
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.black),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(totals_table)
    document.build(story)

    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = (
        f'attachment; filename="Curexa-invoice-{invoice.invoice_number}.pdf"'
    )
    response["Cache-Control"] = "private, no-store"
    return response
