from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from apps.accounts.services.patient_services import get_patient
from apps.core.utilities.jwt_authentication import jwt_cookie_required
from apps.orders.models import Invoice


@jwt_cookie_required
def order_invoice(request, pk):
    patient = get_patient(request.user.id)
    invoice = get_object_or_404(Invoice, order_id=pk, patient=patient)
    html = f"""
    <!doctype html><html><head><meta charset=\"utf-8\"><title>Invoice {invoice.invoice_number}</title>
    <style>body{{font-family:Inter,Arial,sans-serif;max-width:800px;margin:40px auto;color:#0f172a}}table{{width:100%;border-collapse:collapse}}th,td{{padding:10px;border-bottom:1px solid #e2e8f0;text-align:left}}</style></head>
    <body><h1>Curexa Invoice</h1><p>Invoice: {invoice.invoice_number}</p><p>Patient: {patient.patient.get_full_name()}</p>
    <table><tr><th>Subtotal</th><td>\u20b9{invoice.subtotal}</td></tr><tr><th>Tax</th><td>\u20b9{invoice.tax_amount}</td></tr><tr><th>Total</th><td>\u20b9{invoice.total_amount}</td></tr></table>
    <script>window.onload=()=>window.print()</script></body></html>
    """
    return HttpResponse(html, content_type="text/html")