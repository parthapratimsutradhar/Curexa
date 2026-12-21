from decimal import Decimal
from collections import defaultdict

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.core.constants.default_values import OrderStatus
from apps.medistore.models import CartItem, Inventory
from apps.medistore.services import cart_services
from apps.orders.models.order_item_model import OrderItem
from apps.orders.models.orders_model import Order
from apps.orders.models.invoice_model import Invoice
from apps.orders.services.invoice_services import create_invoice
from apps.orders.services.payment_service import create_razorpay_order


@transaction.atomic
def checkout_cart(
    patient,
    cart_items,
    *,
    prescription=None,
    doctor_prescription=None,
    delivery_address_snapshot,
    delivery_phone_snapshot,
):
    items = list(
        cart_items.select_for_update(of=("self",)).select_related("medicine", "medicine__inventory")
    )
    if not items:
        raise ValueError("Cart is empty.")
    if any(item.medicine.is_prescription_required for item in items):
        upload_is_valid = bool(
            prescription
            and prescription.patient_id == patient.id
            and prescription.is_active
        )
        doctor_prescription_is_valid = bool(
            doctor_prescription
            and doctor_prescription.patient_id == patient.id
            and doctor_prescription.is_active
            and doctor_prescription.valid_until
            and doctor_prescription.valid_until >= timezone.localdate()
        )
        if not upload_is_valid and not doctor_prescription_is_valid:
            raise ValueError("Attach a prescription before checking out.")

    order = Order.objects.create(
        patient=patient,
        prescription=prescription,
        doctor_prescription=doctor_prescription,
        order_status=OrderStatus.PENDING_PAYMENT.value,
        delivery_address_snapshot=delivery_address_snapshot,
        delivery_phone_snapshot=delivery_phone_snapshot,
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
        billing_address=delivery_address_snapshot,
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


class OrderReorderError(ValueError):
    pass


@transaction.atomic
def reorder_order(order_id, patient):
    order = Order.objects.select_for_update(of=("self",)).filter(
        pk=order_id,
        patient=patient,
    ).first()
    if not order:
        return None
    if order.order_status not in {
        OrderStatus.DELIVERED.value,
        OrderStatus.CANCELLED.value,
    }:
        raise OrderReorderError("This order cannot be reordered in its current status.")

    requested = {}
    for item in OrderItem.objects.filter(order=order).select_related("medicine").order_by("medicine_id"):
        entry = requested.setdefault(
            item.medicine_id,
            {"medicine": item.medicine, "quantity": 0},
        )
        entry["quantity"] += item.quantity
    if not requested:
        raise OrderReorderError("This order has no items to reorder.")

    medicine_ids = list(requested)
    inventories = {
        inventory.medicine_id: inventory
        for inventory in Inventory.objects.select_for_update(of=("self",))
        .filter(medicine_id__in=medicine_ids)
        .order_by("medicine_id")
    }
    cart = cart_services.get_or_create_cart(patient)
    cart_items = {
        item.medicine_id: item
        for item in CartItem.objects.select_for_update(of=("self",))
        .filter(cart=cart, is_active=True, medicine_id__in=medicine_ids)
        .order_by("medicine_id")
    }

    added = []
    unavailable = []
    out_of_stock = []
    for medicine_id, entry in requested.items():
        medicine = entry["medicine"]
        result = {
            "medicine_id": str(medicine_id),
            "name": medicine.name,
            "quantity": entry["quantity"],
        }
        if not medicine.is_active:
            unavailable.append(result)
            continue

        inventory = inventories.get(medicine_id)
        cart_item = cart_items.get(medicine_id)
        cart_quantity = cart_item.quantity if cart_item else 0
        if not inventory or inventory.quantity < cart_quantity + entry["quantity"]:
            out_of_stock.append(result)
            continue

        cart_services.add_item(patient, medicine, entry["quantity"])
        added.append(result)

    return {
        "added": added,
        "unavailable": unavailable,
        "out_of_stock": out_of_stock,
        "cart": cart_services.get_cart_details(patient),
    }
