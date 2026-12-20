from decimal import Decimal

from django.db import transaction

from apps.core.constants.default_values import OrderStatus
from apps.medistore.models import Inventory
from apps.orders.models.order_item_model import OrderItem
from apps.orders.models.orders_model import Order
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
        order_status=OrderStatus.PROCESSING.value,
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
