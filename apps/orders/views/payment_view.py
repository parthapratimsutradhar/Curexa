from django.db import transaction
from django.urls import reverse

import razorpay
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.orders.models import Payment
from apps.core.constants.default_values import PaymentStatus, PaymentMethod, AppointmentStatus
from apps.core.utilities.razorpay_client import client
from apps.medistore.services import cart_services


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def verify_razorpay_payment(request):
    data = request.data
    if not isinstance(data, dict):
        return Response({"error": "A JSON object is required."}, status=400)

    required_fields = ("razorpay_order_id", "razorpay_payment_id", "razorpay_signature")
    missing = [
        field for field in required_fields
        if not isinstance(data.get(field), str) or not data[field].strip()
    ]
    if missing:
        return Response({"error": f"Missing fields: {', '.join(missing)}"}, status=400)

    payment = Payment.objects.select_related(
        "invoice",
        "invoice__order",
        "invoice__appointment",
        "invoice__test_booking",
    ).filter(
        transaction_id=data["razorpay_order_id"],
        invoice__patient__patient=request.user,
    ).first()
    if not payment:
        return Response({"error": "Payment record not found."}, status=404)
    if payment.payment_method != PaymentMethod.RAZORPAY.value:
        return Response({"error": "Payment method does not match."}, status=400)

    try:
        client.utility.verify_payment_signature({
            "razorpay_order_id": data["razorpay_order_id"],
            "razorpay_payment_id": data["razorpay_payment_id"],
            "razorpay_signature": data["razorpay_signature"],
        })
    except razorpay.errors.SignatureVerificationError:
        return Response({"error": "Invalid payment signature."}, status=400)

    with transaction.atomic():
        payment = Payment.objects.select_for_update(of=("self", "invoice")).select_related(
            "invoice",
            "invoice__order",
            "invoice__appointment",
            "invoice__test_booking",
        ).get(pk=payment.pk)
        if payment.status == PaymentStatus.SUCCESS.value:
            invoice = payment.invoice
            order = invoice.order
            return Response({
                "status": "success",
                "already_verified": True,
                "order_id": str(order.id) if order else None,
                "order_url": reverse("order_details", kwargs={"pk": order.id}) if order else None,
            })
        if payment.status != PaymentStatus.PENDING.value:
            return Response({"error": "Payment is not pending."}, status=400)

        payment.status = PaymentStatus.SUCCESS.value
        payment.save(update_fields=["status", "updated_at"])
        invoice = payment.invoice
        invoice.is_paid = True
        invoice.save(update_fields=["is_paid", "updated_at"])

        if invoice.appointment:
            invoice.appointment.appointment_status = AppointmentStatus.CONFIRMED.value
            invoice.appointment.save(update_fields=["appointment_status", "updated_at"])
        elif invoice.order:
            cart_services.remove_ordered_items_from_cart(invoice.patient, invoice.order)

    order = invoice.order
    return Response({
        "status": "success",
        "message": "Payment verified successfully.",
        "order_id": str(order.id) if order else None,
        "order_url": reverse("order_details", kwargs={"pk": order.id}) if order else None,
    })