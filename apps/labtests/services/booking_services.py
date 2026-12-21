from datetime import datetime, time, timedelta
from decimal import Decimal
import uuid

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_time

from apps.core.constants.default_values import TestBookingStatus
from apps.core.constants.default_values import PaymentStatus
from apps.labtests.models import LabCollectionSlot, MedicalTest, TestBooking
from apps.orders.models import Invoice
from apps.orders.services.invoice_services import create_invoice
from apps.orders.services.payment_service import create_razorpay_order


LAB_TEST_SLOTS = (
    time(8, 0),
    time(9, 0),
    time(10, 0),
    time(11, 0),
    time(12, 0),
    time(13, 0),
    time(14, 0),
    time(15, 0),
    time(16, 0),
)
COLLECTION_TYPES = {"HOME", "CENTER"}


class LabBookingError(ValueError):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def parse_booking_slot(date_value, time_value):
    booking_date = parse_date(str(date_value or ""))
    start_time = parse_time(str(time_value or ""))
    if not booking_date or not start_time:
        raise LabBookingError("Choose a valid collection date and time.")
    if start_time not in LAB_TEST_SLOTS:
        raise LabBookingError("Choose one of the available collection times.")

    today = timezone.localdate()
    max_date = today + timedelta(days=getattr(settings, "LAB_TEST_MAX_ADVANCE_DAYS", 30))
    if booking_date < today:
        raise LabBookingError("Collection dates cannot be in the past.")
    if booking_date > max_date:
        raise LabBookingError("Collection date is outside the booking window.")
    slot_datetime = timezone.make_aware(
        datetime.combine(booking_date, start_time),
        timezone.get_current_timezone(),
    )
    if slot_datetime <= timezone.now():
        raise LabBookingError("Choose a collection time that has not passed.")
    return booking_date, start_time


def _active_slot_bookings(slot, now=None, exclude_group=None):
    now = now or timezone.now()
    queryset = TestBooking.objects.filter(slot=slot).filter(
        Q(status=TestBookingStatus.BOOKED.value)
        | Q(
            status=TestBookingStatus.PENDING.value,
        ) & (
            Q(hold_expires_at__isnull=True)
            | Q(hold_expires_at__gt=now)
        )
    )
    if exclude_group:
        queryset = queryset.exclude(booking_group=exclude_group)
    return queryset.values("booking_group").distinct().count()


@transaction.atomic
def release_expired_lab_holds():
    now = timezone.now()
    group_ids = list(
        TestBooking.objects.filter(
            status=TestBookingStatus.PENDING.value,
            hold_expires_at__lte=now,
        ).values_list("booking_group", flat=True).distinct()
    )
    if group_ids:
        TestBooking.objects.filter(
            booking_group__in=group_ids,
            status=TestBookingStatus.PENDING.value,
        ).update(
            status=TestBookingStatus.CANCELLED.value,
            updated_at=now,
        )
    return len(group_ids)


def get_lab_slots(booking_date):
    release_expired_lab_holds()
    now = timezone.now()
    capacity_default = getattr(settings, "LAB_TEST_SLOT_CAPACITY", 4)
    slots_by_time = {
        slot.start_time: slot
        for slot in LabCollectionSlot.objects.filter(booking_date=booking_date)
    }
    counts = {
        row["slot__start_time"]: row["booking_count"]
        for row in TestBooking.objects.filter(
            booking_date=booking_date,
            slot__isnull=False,
        ).filter(
            Q(status=TestBookingStatus.BOOKED.value)
            | Q(status=TestBookingStatus.PENDING.value, hold_expires_at__isnull=True)
            | Q(status=TestBookingStatus.PENDING.value, hold_expires_at__gt=now)
        ).values("slot__start_time").annotate(
            booking_count=Count("booking_group", distinct=True)
        )
    }
    now_local = timezone.localtime(now)
    result = []
    for start_time in LAB_TEST_SLOTS:
        slot_datetime = timezone.make_aware(
            datetime.combine(booking_date, start_time),
            timezone.get_current_timezone(),
        )
        slot = slots_by_time.get(start_time)
        capacity = slot.capacity if slot else capacity_default
        booked = counts.get(start_time, 0)
        result.append({
            "time": start_time.strftime("%H:%M"),
            "label": timezone.localtime(slot_datetime).strftime("%I:%M %p").lstrip("0"),
            "capacity": capacity,
            "booked": booked,
            "available": max(0, capacity - booked),
            "is_available": (
                slot_datetime > now_local
                and booked < capacity
                and (slot is None or slot.is_active)
            ),
        })
    return result


def _collection_address(patient, collection_type):
    if collection_type == "CENTER":
        return ""
    if collection_type != "HOME":
        raise LabBookingError("Choose a valid collection type.")
    address = {
        "house_number": patient.house_number or "",
        "street": patient.street or "",
        "city": patient.city or "",
        "state": patient.state or "",
        "pin_code": patient.pin_code or "",
        "country": patient.country or "",
    }
    missing = [
        label for field, label in (
            ("street", "street"),
            ("city", "city"),
            ("state", "state"),
            ("pin_code", "postal code"),
            ("country", "country"),
        ) if not address[field]
    ]
    if not patient.phone_number:
        missing.append("contact phone")
    if missing:
        raise LabBookingError(
            "Complete your profile address before selecting home collection: "
            + ", ".join(missing)
            + "."
        )
    return "\n".join(
        value for value in (
            address["house_number"],
            address["street"],
            ", ".join((address["city"], address["state"])),
            address["pin_code"],
            address["country"],
            "Phone: " + (patient.phone_number or ""),
        ) if value
    )


def _get_locked_slot(booking_date, start_time):
    slot, _ = LabCollectionSlot.objects.get_or_create(
        booking_date=booking_date,
        start_time=start_time,
        defaults={"capacity": getattr(settings, "LAB_TEST_SLOT_CAPACITY", 4)},
    )
    slot = LabCollectionSlot.objects.select_for_update().get(pk=slot.pk)
    if not slot.is_active:
        raise LabBookingError("That collection time is unavailable.", status_code=409)
    return slot


@transaction.atomic
def create_lab_booking(patient, test_ids, date_value, time_value, collection_type):
    release_expired_lab_holds()
    booking_date, start_time = parse_booking_slot(date_value, time_value)
    collection_type = str(collection_type or "").upper()
    address_snapshot = _collection_address(patient, collection_type)

    if not isinstance(test_ids, list) or not test_ids:
        raise LabBookingError("Select at least one lab test.")
    if len(test_ids) > 10:
        raise LabBookingError("A booking can include at most 10 tests.")
    try:
        requested_ids = [uuid.UUID(str(test_id)) for test_id in test_ids]
    except (TypeError, ValueError, AttributeError) as error:
        raise LabBookingError("One or more selected tests are invalid.") from error
    if len(set(requested_ids)) != len(requested_ids):
        raise LabBookingError("A test can only be selected once per booking.")
    tests = list(
        MedicalTest.objects.filter(
            pk__in=requested_ids,
            is_active=True,
        ).order_by("id")
    )
    if len(tests) != len(requested_ids):
        raise LabBookingError("One or more selected tests are no longer available.")

    slot = _get_locked_slot(booking_date, start_time)
    if _active_slot_bookings(slot) >= slot.capacity:
        raise LabBookingError(
            "That collection time was just booked. Choose another available time.",
            status_code=409,
        )

    booking_group = uuid.uuid4()
    hold_expires_at = timezone.now() + timedelta(
        minutes=getattr(settings, "LAB_BOOKING_HOLD_MINUTES", 10)
    )
    bookings = [
        TestBooking(
            patient=patient,
            test=test,
            booking_date=booking_date,
            booking_group=booking_group,
            slot=slot,
            collection_type=collection_type,
            collection_address_snapshot=address_snapshot,
            hold_expires_at=hold_expires_at,
            status=TestBookingStatus.PENDING.value,
            total_price=test.price,
        )
        for test in tests
    ]
    TestBooking.objects.bulk_create(bookings)
    primary_booking = TestBooking.objects.get(
        booking_group=booking_group,
        test=tests[0],
    )
    subtotal = sum((test.price for test in tests), Decimal("0.00"))
    invoice = create_invoice(
        patient=patient,
        test_booking=primary_booking,
        billing_address=address_snapshot or "Collection center",
        subtotal=subtotal,
    )
    payment = create_razorpay_order(invoice)
    payment["booking_id"] = str(booking_group)
    return {
        "booking_id": str(booking_group),
        "booking_date": booking_date.isoformat(),
        "slot": start_time.strftime("%H:%M"),
        "collection_type": collection_type,
        "test_names": [test.name for test in tests],
        "total_amount": str(invoice.total_amount),
        "payment": payment,
    }


def _booking_slot_datetime(booking):
    if not booking.slot_id:
        return timezone.make_aware(
            datetime.combine(booking.booking_date, time.min),
            timezone.get_current_timezone(),
        )
    return timezone.make_aware(
        datetime.combine(booking.booking_date, booking.slot.start_time),
        timezone.get_current_timezone(),
    )


@transaction.atomic
def cancel_lab_booking(booking_group, patient):
    release_expired_lab_holds()
    initial = TestBooking.objects.filter(
        booking_group=booking_group,
        patient=patient,
    ).values("slot_id").first()
    if not initial:
        return None
    invoice = Invoice.objects.select_for_update(of=("self",)).filter(
        test_booking__booking_group=booking_group,
    ).first()
    if initial["slot_id"]:
        LabCollectionSlot.objects.select_for_update(of=("self",)).get(
            pk=initial["slot_id"],
        )
    bookings = list(
        TestBooking.objects.select_for_update(of=("self",)).filter(
            booking_group=booking_group,
            patient=patient,
        ).select_related("slot")
    )
    if not bookings:
        return None
    booking = bookings[0]
    if booking.status in {
        TestBookingStatus.COMPLETED.value,
        TestBookingStatus.CANCELLED.value,
    } or _booking_slot_datetime(booking) <= timezone.now():
        raise LabBookingError("This lab booking can no longer be cancelled.", 409)

    refund_requested = bool(invoice and invoice.is_paid)
    TestBooking.objects.filter(booking_group=booking_group).update(
        status=TestBookingStatus.CANCELLED.value,
        refund_requested=refund_requested,
        updated_at=timezone.now(),
    )
    return {
        "booking_id": str(booking_group),
        "refund_requested": refund_requested,
        "message": (
            "Lab booking cancelled. Any refund is handled by support."
            if refund_requested
            else "Lab booking cancelled."
        ),
    }


@transaction.atomic
def reschedule_lab_booking(booking_group, patient, date_value, time_value):
    release_expired_lab_holds()
    initial = TestBooking.objects.filter(
        booking_group=booking_group,
        patient=patient,
    ).values("slot_id").first()
    if not initial:
        return None
    Invoice.objects.select_for_update(of=("self",)).filter(
        test_booking__booking_group=booking_group,
    ).first()
    booking = TestBooking.objects.filter(
        booking_group=booking_group,
        patient=patient,
    ).select_related("slot").first()
    if not booking:
        return None
    if booking.status not in {
        TestBookingStatus.PENDING.value,
        TestBookingStatus.BOOKED.value,
    } or _booking_slot_datetime(booking) <= timezone.now() or (
        booking.hold_expires_at
        and booking.hold_expires_at <= timezone.now()
    ):
        raise LabBookingError("This lab booking can no longer be rescheduled.", 409)

    new_date, new_time = parse_booking_slot(date_value, time_value)
    new_slot = _get_locked_slot(new_date, new_time)
    bookings = list(
        TestBooking.objects.select_for_update(of=("self",)).filter(
            booking_group=booking_group,
            patient=patient,
        ).select_related("slot")
    )
    if not bookings:
        return None
    booking = bookings[0]
    old_slot_ids = {row.slot_id for row in bookings if row.slot_id}
    if booking.slot_id and booking.slot_id not in old_slot_ids:
        raise LabBookingError("The current collection slot is inconsistent.", 409)
    if _active_slot_bookings(
        new_slot,
        exclude_group=booking_group,
    ) >= new_slot.capacity:
        raise LabBookingError(
            "That collection time was just booked. Your original booking is unchanged.",
            status_code=409,
        )

    hold_expires_at = (
        timezone.now() + timedelta(minutes=getattr(settings, "LAB_BOOKING_HOLD_MINUTES", 10))
        if booking.status == TestBookingStatus.PENDING.value
        else None
    )
    TestBooking.objects.filter(booking_group=booking_group).update(
        booking_date=new_date,
        slot=new_slot,
        hold_expires_at=hold_expires_at,
        updated_at=timezone.now(),
    )
    return {
        "booking_id": str(booking_group),
        "booking_date": new_date.isoformat(),
        "slot": new_time.strftime("%H:%M"),
    }


def pending_payment_payload(booking_group, patient):
    booking = TestBooking.objects.filter(
        booking_group=booking_group,
        patient=patient,
    ).first()
    if not booking:
        return None
    if (
        booking.status != TestBookingStatus.PENDING.value
        or (booking.hold_expires_at and booking.hold_expires_at <= timezone.now())
    ):
        raise LabBookingError("This lab booking payment hold has expired.", 409)
    invoice = Invoice.objects.filter(test_booking__booking_group=booking_group).first()
    if not invoice:
        raise LabBookingError("Payment details are unavailable for this booking.", 409)
    payment = invoice.fk_invoice_payments_invoice_id.filter(
        status=PaymentStatus.PENDING.value,
    ).first()
    if not payment:
        raise LabBookingError("There is no pending payment to retry.", 409)
    return {
        "invoice_id": str(invoice.id),
        "invoice_number": invoice.invoice_number,
        "razorpay_order_id": payment.transaction_id,
        "key_id": settings.RAZORPAY_TEST_KEY_ID,
        "amount": int(Decimal(invoice.total_amount) * 100),
        "currency": "INR",
        "target_type": "test_booking",
        "target_id": str(booking.id),
        "booking_id": str(booking_group),
    }
