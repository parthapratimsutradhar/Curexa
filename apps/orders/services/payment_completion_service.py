from collections import defaultdict
from datetime import datetime, time

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.core.constants.default_values import (
    AppointmentStatus,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    TestBookingStatus,
)
from apps.medistore.models import Inventory
from apps.medistore.services import cart_services
from apps.docbook.models import Appointment, Availability
from apps.labtests.models import TestBooking
from apps.orders.models import Invoice, Order, OrderItem, OrderStatusHistory, Payment


class PaymentCompletionError(ValueError):
    pass


def _update_history_note(order, note):
    history = OrderStatusHistory.objects.filter(
        order=order,
        status=order.order_status,
    ).order_by("-created_at", "-id").first()
    if history:
        history.note = note
        history.save(update_fields=["note", "updated_at"])


def _mark_paid(payment, invoice, provider_payment_id):
    payment.status = PaymentStatus.SUCCESS.value
    payment.provider_payment_id = provider_payment_id
    payment.save(update_fields=["status", "provider_payment_id", "updated_at"])
    if not invoice.is_paid:
        invoice.is_paid = True
        invoice.save(update_fields=["is_paid", "updated_at"])


def _stock_issue_result(order, message):
    if order.order_status != OrderStatus.STOCK_ISSUE.value:
        order.order_status = OrderStatus.STOCK_ISSUE.value
        order.save(update_fields=["order_status", "updated_at"])
    _update_history_note(order, message)
    return {
        "order_id": str(order.id),
        "stock_issue": True,
        "message": message,
        "already_processed": False,
    }


@transaction.atomic
def complete_razorpay_payment(razorpay_order_id, razorpay_payment_id):
    if not razorpay_payment_id:
        raise PaymentCompletionError("Razorpay payment ID is required.")

    try:
        payment = Payment.objects.select_for_update(of=("self",)).select_related(
            "invoice"
        ).get(transaction_id=razorpay_order_id)
    except Payment.DoesNotExist as error:
        raise Payment.DoesNotExist from error

    if payment.payment_method != PaymentMethod.RAZORPAY.value:
        raise PaymentCompletionError("Payment method does not match.")

    invoice = Invoice.objects.select_for_update(of=("self",)).get(pk=payment.invoice_id)
    order = None
    if invoice.order_id:
        order = Order.objects.select_for_update(of=("self",)).get(pk=invoice.order_id)

    if payment.status == PaymentStatus.SUCCESS.value:
        if (
            payment.provider_payment_id
            and payment.provider_payment_id != razorpay_payment_id
        ):
            raise PaymentCompletionError(
                "A different Razorpay payment is already recorded for this order."
            )
        appointment = invoice.appointment if invoice.appointment_id else None
        lab_booking = invoice.test_booking if invoice.test_booking_id else None
        payment_issue = bool(
            (appointment and appointment.refund_requested)
            or (lab_booking and lab_booking.refund_requested)
        )
        return {
            "order_id": str(order.id) if order else None,
            "appointment_id": str(appointment.id) if appointment else None,
            "lab_booking_id": str(lab_booking.booking_group) if lab_booking else None,
            "payment_issue": payment_issue,
            "stock_issue": bool(
                order and order.order_status == OrderStatus.STOCK_ISSUE.value
            ),
            "message": (
                "Payment received, but this order needs support review."
                if order and order.order_status == OrderStatus.STOCK_ISSUE.value
                else (
                    "Payment was received after the appointment hold ended. Refund handling is with support."
                    if appointment and appointment.refund_requested
                    else (
                        "Payment was received after the lab booking hold ended. "
                        "Refund handling is with support."
                        if lab_booking and lab_booking.refund_requested
                        else "Payment has already been confirmed."
                    )
                )
            ),
            "already_processed": True,
        }

    if payment.status != PaymentStatus.PENDING.value and not (
        payment.status == PaymentStatus.FAILED.value and invoice.appointment_id
    ):
        raise PaymentCompletionError("Payment is not pending.")

    if order:
        if order.order_status in {
            OrderStatus.CANCELLED.value,
            OrderStatus.SHIPPED.value,
            OrderStatus.DELIVERED.value,
            OrderStatus.STOCK_ISSUE.value,
        }:
            _mark_paid(payment, invoice, razorpay_payment_id)
            return _stock_issue_result(
                order,
                "Payment was received after this order could no longer be fulfilled. "
                "The order is on hold; refund handling must be completed by support.",
            )

        if order.inventory_deducted:
            raise PaymentCompletionError(
                "Inventory was already deducted for this pending order."
            )

        order_items = list(
            OrderItem.objects.select_for_update(of=("self",))
            .filter(order=order)
            .select_related("medicine")
            .order_by("medicine_id")
        )
        requested_by_medicine = defaultdict(int)
        for item in order_items:
            requested_by_medicine[item.medicine_id] += item.quantity

        inventories = {
            inventory.medicine_id: inventory
            for inventory in Inventory.objects.select_for_update(of=("self",))
            .filter(medicine_id__in=requested_by_medicine)
            .order_by("medicine_id")
        }
        shortages = []
        for item in order_items:
            inventory = inventories.get(item.medicine_id)
            available = inventory.quantity if inventory else 0
            if not item.medicine.is_active or available < requested_by_medicine[item.medicine_id]:
                shortages.append(
                    f"{item.medicine.name} (requested {requested_by_medicine[item.medicine_id]}, "
                    f"available {available})"
                )
        if not order_items:
            shortages.append("the order contains no items")

        if shortages:
            _mark_paid(payment, invoice, razorpay_payment_id)
            return _stock_issue_result(
                order,
                "Payment was received, but stock could not be reserved for "
                + ", ".join(shortages)
                + ". The order is on hold; please contact support for resolution.",
            )

        for medicine_id, quantity in requested_by_medicine.items():
            inventory = inventories[medicine_id]
            updated = Inventory.objects.filter(
                pk=inventory.pk,
                quantity__gte=quantity,
            ).update(quantity=F("quantity") - quantity)
            if updated != 1:
                raise PaymentCompletionError(
                    "Stock changed while confirming payment; no inventory was deducted."
                )

        order.inventory_deducted = True
        order.order_status = OrderStatus.PROCESSING.value
        order.save(update_fields=["inventory_deducted", "order_status", "updated_at"])
        _mark_paid(payment, invoice, razorpay_payment_id)
        cart_services.remove_ordered_items_from_cart(invoice.patient, order)
        return {
            "order_id": str(order.id),
            "stock_issue": False,
            "message": "Payment verified and your order is confirmed.",
            "already_processed": False,
        }

    if invoice.appointment_id:
        availability_id = Appointment.objects.filter(
            pk=invoice.appointment_id,
        ).values_list("availability_id", flat=True).first()
        availability = Availability.objects.select_for_update(of=("self",)).get(
            pk=availability_id,
        )
        appointment = Appointment.objects.select_for_update(of=("self",)).select_related(
            "doctor__doctor",
        ).get(pk=invoice.appointment_id)
        hold_is_active = (
            appointment.appointment_status in {
                AppointmentStatus.PENDING_PAYMENT.value,
                AppointmentStatus.SCHEDULED.value,
            }
            and (
                appointment.hold_expires_at is None
                or appointment.hold_expires_at > timezone.now()
            )
            and availability.is_active
            and not availability.is_leave
            and appointment.doctor.doctor.is_active
        )
        _mark_paid(payment, invoice, razorpay_payment_id)
        if hold_is_active:
            if appointment.appointment_status != AppointmentStatus.CONFIRMED.value:
                appointment.appointment_status = AppointmentStatus.CONFIRMED.value
                appointment.save(update_fields=["appointment_status", "updated_at"])
            return {
                "order_id": None,
                "appointment_id": str(appointment.id),
                "payment_issue": False,
                "stock_issue": False,
                "message": "Payment verified and your appointment is confirmed.",
                "already_processed": False,
            }

        if appointment.appointment_status != AppointmentStatus.CANCELLED.value:
            appointment.appointment_status = AppointmentStatus.CANCELLED.value
        appointment.refund_requested = True
        appointment.refund_requested_at = appointment.refund_requested_at or timezone.now()
        appointment.save(update_fields=[
            "appointment_status",
            "refund_requested",
            "refund_requested_at",
            "updated_at",
        ])
        another_booking = Appointment.objects.filter(
            availability=availability,
            is_active=True,
        ).exclude(
            pk=appointment.pk,
        ).exclude(
            appointment_status=AppointmentStatus.CANCELLED.value,
        ).exists()
        if not another_booking and availability.is_active and not availability.is_leave:
            availability.is_available = True
            availability.save(update_fields=["is_available", "updated_at"])
        return {
            "order_id": None,
            "appointment_id": str(appointment.id),
            "lab_booking_id": None,
            "payment_issue": True,
            "stock_issue": False,
            "message": "Payment was received after the appointment hold ended. Refund handling is with support.",
            "already_processed": False,
        }

    if invoice.test_booking_id:
        primary_booking = TestBooking.objects.filter(
            pk=invoice.test_booking_id,
        ).values("booking_group", "slot_id").first()
        if not primary_booking:
            raise PaymentCompletionError("Lab booking was not found.")
        if primary_booking["slot_id"]:
            from apps.labtests.models import LabCollectionSlot

            LabCollectionSlot.objects.select_for_update().get(
                pk=primary_booking["slot_id"],
            )
        bookings = list(
            TestBooking.objects.select_for_update()
            .filter(booking_group=primary_booking["booking_group"])
            .order_by("id")
        )
        booking = next(
            (item for item in bookings if item.pk == invoice.test_booking_id),
            None,
        )
        if not booking:
            raise PaymentCompletionError("Lab booking was not found.")
        slot = booking.slot
        slot_datetime = timezone.make_aware(
            datetime.combine(
                booking.booking_date,
                slot.start_time if slot else time.min,
            ),
            timezone.get_current_timezone(),
        )
        hold_is_active = (
            booking.status in {
                TestBookingStatus.PENDING.value,
                TestBookingStatus.BOOKED.value,
            }
            and (
                booking.hold_expires_at is None
                or booking.hold_expires_at > timezone.now()
            )
            and slot_datetime > timezone.now()
        )
        _mark_paid(payment, invoice, razorpay_payment_id)
        if hold_is_active:
            TestBooking.objects.filter(booking_group=booking.booking_group).update(
                status=TestBookingStatus.BOOKED.value,
                hold_expires_at=None,
                updated_at=timezone.now(),
            )
            return {
                "order_id": None,
                "appointment_id": None,
                "lab_booking_id": str(booking.booking_group),
                "payment_issue": False,
                "stock_issue": False,
                "message": "Payment verified and your lab booking is confirmed.",
                "already_processed": False,
            }

        TestBooking.objects.filter(booking_group=booking.booking_group).update(
            status=TestBookingStatus.CANCELLED.value,
            refund_requested=True,
            updated_at=timezone.now(),
        )
        return {
            "order_id": None,
            "appointment_id": None,
            "lab_booking_id": str(booking.booking_group),
            "payment_issue": True,
            "stock_issue": False,
            "message": (
                "Payment was received after the lab booking hold ended. "
                "Refund handling is with support."
            ),
            "already_processed": False,
        }

    _mark_paid(payment, invoice, razorpay_payment_id)
    return {
        "order_id": None,
        "appointment_id": None,
        "lab_booking_id": None,
        "payment_issue": False,
        "stock_issue": False,
        "message": "Payment verified successfully.",
        "already_processed": False,
    }
