from decimal import Decimal
from collections import defaultdict

from django.db import transaction
from django.db.models import F

from apps.core.constants.default_values import OrderStatus
from apps.medistore.models import Inventory
from apps.orders.models.order_item_model import OrderItem
from apps.orders.models.orders_model import Order
from apps.orders.models.invoice_model import Invoice
from apps.orders.services.invoice_services import create_invoice
from apps.orders.services.payment_service import create_razorpay_order


@transaction.atomic
def checkout_cart(patient, cart_items, prescription=None):
    items = list(
        cart_items.select_for_update(of=("self",)).select_related("medicine", "medicine__inventory")
    )
    if not items:
        raise ValueError("Cart is empty.")
    if any(item.medicine.is_prescription_required for item in items):
        if not prescription or prescription.patient_id != patient.id or not prescription.is_active:
            raise ValueError("Attach a prescription before checking out.")

    order = Order.objects.create(
        patient=patient,
        prescription=prescription,
        order_status=OrderStatus.PENDING_PAYMENT.value,
    )
    subtotal = Decimal("0.00")

    for cart_item in items:
        medicine = cart_item.medicine
        if not medicine.is_active:
            raise ValueError(f"{medicine.name} is no longer available.")
        try:
            available_quantity = medicine.inventory.quantity
        except Inventory.DoesNotExist:
            available_quantity = 0
        if cart_item.quantity > available_quantity:
            raise ValueError(f"Only {available_quantity} of {medicine.name} remain in stock.")

        order_item = OrderItem.objects.create(
            order=order,
            medicine=medicine,
            quantity=cart_item.quantity,
            unit_price=medicine.retail_price,
        )
        subtotal += order_item.total_price

    invoice = create_invoice(
        patient=patient,
        order=order,
        subtotal=subtotal,
        tax_rate=Decimal("12.00"),
    )
    payment_payload = create_razorpay_order(invoice)
    payment_payload["order_id"] = str(order.id)
    return payment_payload


class OrderCancellationError(ValueError):
    pass


@transaction.atomic
def cancel_order(order_id, patient):
    order = Order.objects.select_for_update(of=("self",)).filter(
        pk=order_id,
        patient=patient,
    ).first()
    if not order:
        return None
    if order.order_status != OrderStatus.PROCESSING.value:
        raise OrderCancellationError("This order can no longer be cancelled.")

    invoice = Invoice.objects.select_for_update(of=("self",)).filter(order=order).first()
    refund_requested = bool(invoice and invoice.is_paid)

    if order.inventory_deducted:
        items = list(
            OrderItem.objects.select_for_update(of=("self",))
            .filter(order=order)
            .order_by("medicine_id")
        )
        quantities = defaultdict(int)
        for item in items:
            quantities[item.medicine_id] += item.quantity
        inventories = {
            inventory.medicine_id: inventory
            for inventory in Inventory.objects.select_for_update(of=("self",))
            .filter(medicine_id__in=quantities)
            .order_by("medicine_id")
        }
        missing = set(quantities) - set(inventories)
        if missing:
            raise OrderCancellationError(
                "Inventory records are unavailable; support must resolve the cancellation."
            )
        for medicine_id, quantity in quantities.items():
            Inventory.objects.filter(pk=inventories[medicine_id].pk).update(
                quantity=F("quantity") + quantity
            )
        order.inventory_deducted = False

    order.order_status = OrderStatus.CANCELLED.value
    order.save(update_fields=["order_status", "inventory_deducted", "updated_at"])
    history = order.status_history.filter(
        status=OrderStatus.CANCELLED.value
    ).order_by("-created_at", "-id").first()
    if history:
        history.note = (
            "Patient requested cancellation after payment; refund is handled by support."
            if refund_requested
            else "Cancelled by patient."
        )
        history.save(update_fields=["note", "updated_at"])
    return {
        "refund_requested": refund_requested,
        "message": (
            "Order cancelled. Refund handling has been recorded for support."
            if refund_requested
            else "Order cancelled."
        ),
    }
