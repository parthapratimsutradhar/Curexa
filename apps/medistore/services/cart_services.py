from apps.medistore.models import Cart, CartItem, Inventory
from decimal import Decimal, ROUND_HALF_UP
from apps.core.services.util_services import enum_name
from apps.core.constants.default_values import DosageForm
from django.db import transaction

def get_or_create_cart(patient):
    cart, _ = Cart.objects.get_or_create(owner=patient)
    return cart

def get_cart_details(patient):
    cart = get_or_create_cart(patient)
    items = CartItem.objects.filter(cart=cart, is_active=True).select_related('medicine', 'medicine__inventory')
    
    GST_RATE = Decimal("12")  # 12% GST

    details = []
    subtotal = Decimal("0.00")

    for item in items:
        med = item.medicine
        if med.is_active:
            quantity = item.quantity
            retail_price = Decimal(med.retail_price)
            original_price = Decimal(med.original_price or med.retail_price)

            total_price = quantity * retail_price
            total_original_price = quantity * original_price

            discount = Decimal("0")
            if total_original_price > total_price:
                discount = ((total_original_price - total_price) * 100 / total_original_price).quantize(Decimal('1'), rounding=ROUND_HALF_UP)

            # Calculate total units
            try:
                units_per_pack = int(str(med.pack_size).strip())
            except:
                units_per_pack = 1  # fallback if not a number
            total_units = quantity * units_per_pack

            try:
                available_quantity = med.inventory.quantity
            except Inventory.DoesNotExist:
                available_quantity = 0

            details.append({
                "cart_item_id": item.id,
                "quantity": quantity,
                "medicine_id": med.id,
                "name": med.name,
                "unit_price": retail_price,
                "retail_price": retail_price * quantity,
                "original_price": original_price,
                "discount": discount,
                "total_price": total_price,
                "total_original_price": total_original_price,
                "description": med.description,
                "images": med.medicine_images,
                "pack_size": med.pack_size,
                "total_units": total_units,
                "dosage_name": (enum_name(DosageForm, med.dosage_form) or "").capitalize(),
                "manufacturer": med.manufacturer,
                "expiry_date": med.expiry_date,
                "is_prescription_required": med.is_prescription_required,
                "available_quantity": available_quantity,
            })

            subtotal += total_price  # accumulate subtotal

    # Now calculate GST on the subtotal
    gst_amount = (subtotal * GST_RATE / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    cgst = (gst_amount / 2).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sgst = (gst_amount / 2).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total = (subtotal + gst_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return {
        "cart_id": cart.id,
        "owner": cart.owner.patient.get_full_name(),
        "items": details,
        "total_items": sum(item["quantity"] for item in details),
        "subtotal": subtotal,        # before GST
        "gst_amount": gst_amount,    # total GST
        "cgst": cgst,                # CGST
        "sgst": sgst,                # SGST
        "total_price": total,        # subtotal + GST
    }
    
def add_item(patient, medicine, quantity):
    cart = get_or_create_cart(patient)
    item, created = CartItem.objects.get_or_create(cart=cart, medicine=medicine, is_active=True)
    if not created:
        item.quantity += quantity
    else:
        item.quantity = quantity
    item.save()
    return item

def remove_item(patient, medicine):
    cart = get_or_create_cart(patient)
    try:
        item = CartItem.objects.get(cart=cart, medicine=medicine, is_active=True)
        item.is_active = False
        item.save()
    except CartItem.DoesNotExist:
        pass

def clear_cart(patient):
    cart = get_or_create_cart(patient)
    
    # Get all active cart items
    items = CartItem.objects.filter(cart=cart, quantity__gt=0, is_active=True)
    
    # Mark them as inactive
    for item in items:
        item.is_active = False
    
    # Bulk update the is_active field
    CartItem.objects.bulk_update(items, ['is_active'])


@transaction.atomic
def remove_ordered_items_from_cart(patient, order):
    cart = get_or_create_cart(patient)
    order_items = order.fk_order_items_order_order_id.select_related("medicine")
    for order_item in order_items:
        cart_item = CartItem.objects.select_for_update().filter(
            cart=cart,
            medicine=order_item.medicine,
            is_active=True,
        ).first()
        if not cart_item:
            continue
        remaining_quantity = cart_item.quantity - order_item.quantity
        if remaining_quantity <= 0:
            cart_item.is_active = False
            cart_item.save(update_fields=["is_active", "updated_at"])
        else:
            cart_item.quantity = remaining_quantity
            cart_item.save(update_fields=["quantity", "updated_at"])
    
    
def cart_total(patient):
    cart = get_or_create_cart(patient)
    items = CartItem.objects.filter(cart=cart, is_active=True).select_related('medicine')
    return sum(item.medicine.retail_price * item.quantity for item in items)

def get_cart_item(patient):
    cart = get_or_create_cart(patient)
    return CartItem.objects.filter(cart=cart, is_active=True).select_related('medicine')

def cart_count(patient):
    cart= get_or_create_cart(patient)
    return sum(CartItem.objects.filter(cart=cart, is_active=True).values_list('quantity', flat=True))