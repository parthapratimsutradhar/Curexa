import hashlib
import hmac
import json
from decimal import Decimal

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.core.constants.default_values import PaymentMethod
from apps.orders.models import Payment
from apps.orders.services.payment_completion_service import (
    PaymentCompletionError,
    complete_razorpay_payment,
)


@csrf_exempt
@require_POST
def razorpay_webhook(request):
    secret = settings.RAZORPAY_WEBHOOK_SECRET
    if not secret:
        return JsonResponse({"error": "Webhook secret is not configured."}, status=503)

    signature = request.headers.get("X-Razorpay-Signature", "")
    expected_signature = hmac.new(
        secret.encode("utf-8"),
        request.body,
        hashlib.sha256,
    ).hexdigest()
    if not signature or not hmac.compare_digest(signature, expected_signature):
        return JsonResponse({"error": "Invalid signature."}, status=400)

    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid JSON payload."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Webhook payload must be an object."}, status=400)

    if payload.get("event") != "payment.captured":
        return JsonResponse({"status": "ignored"})

    try:
        entity = payload["payload"]["payment"]["entity"]
        razorpay_order_id = entity["order_id"]
        razorpay_payment_id = entity["id"]
        amount = entity["amount"]
        currency = entity["currency"]
    except (KeyError, TypeError):
        return JsonResponse({"error": "Payment event is incomplete."}, status=400)

    if (
        not isinstance(razorpay_order_id, str)
        or not isinstance(razorpay_payment_id, str)
        or not razorpay_order_id
        or not razorpay_payment_id
        or not isinstance(amount, int)
        or isinstance(amount, bool)
        or currency != "INR"
    ):
        return JsonResponse({"error": "Payment event fields are invalid."}, status=400)

    payment = Payment.objects.select_related("invoice").filter(
        transaction_id=razorpay_order_id,
        payment_method=PaymentMethod.RAZORPAY.value,
    ).first()
    if not payment:
        return JsonResponse({"status": "ignored"})

    expected_amount = int(Decimal(payment.amount) * 100)
    if amount != expected_amount:
        return JsonResponse({"error": "Captured amount does not match the order."}, status=400)

    try:
        result = complete_razorpay_payment(
            razorpay_order_id,
            razorpay_payment_id,
        )
    except PaymentCompletionError as error:
        return JsonResponse({"error": str(error)}, status=409)

    return JsonResponse({"status": "ok", **result})
