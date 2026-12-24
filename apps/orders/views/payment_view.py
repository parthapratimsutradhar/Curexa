from django.urls import reverse

import razorpay
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from apps.core.utilities.permissions import IsPatient
from rest_framework.response import Response

from apps.orders.models import Payment
from apps.core.constants.default_values import PaymentMethod
from apps.core.utilities.razorpay_client import client
from apps.orders.services.payment_completion_service import (
    PaymentCompletionError,
    complete_razorpay_payment,
)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsPatient])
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

    try:
        result = complete_razorpay_payment(
            data["razorpay_order_id"],
            data["razorpay_payment_id"],
        )
    except Payment.DoesNotExist:
        return Response({"error": "Payment record not found."}, status=404)
    except PaymentCompletionError as error:
        return Response({"error": str(error)}, status=409)

    order_id = result["order_id"]
    appointment_id = result.get("appointment_id")
    lab_booking_id = result.get("lab_booking_id")
    return Response({
        "status": "success",
        "message": result["message"],
        "already_verified": result["already_processed"],
        "stock_issue": result["stock_issue"],
        "payment_issue": result.get("payment_issue", False),
        "order_id": order_id,
        "order_url": reverse("order_details", kwargs={"pk": order_id}) if order_id else None,
        "appointment_id": appointment_id,
        "appointments_url": reverse("appointments") if appointment_id else None,
        "lab_booking_id": lab_booking_id,
        "lab_history_url": reverse("labtests_history") if lab_booking_id else None,
    })