from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.timezone import get_current_timezone, localdate

from apps.core.constants.default_values import AppointmentStatus, PaymentStatus
from apps.docbook.exceptions import AppointmentActionConflict, AppointmentSlotConflict
from apps.docbook.models import Appointment, Availability
from apps.orders.models import Invoice, Payment


def create_patient_appointment(validated_data):
    with transaction.atomic():
        slot = Availability.objects.select_for_update().select_related(
            "doctor",
            "doctor__doctor",
        ).get(pk=validated_data["availability"].pk)
        now = timezone.now()

        appointment_date = localdate(now)
        if slot.date < appointment_date or (
            slot.date == appointment_date
            and slot.start_time
            and slot.start_time <= timezone.localtime(now).time()
        ):
            raise AppointmentSlotConflict("Past appointment slots cannot be booked.")
        if (
            not slot.is_active
            or not slot.is_available
            or slot.is_leave
            or not slot.start_time
            or not slot.end_time
            or not slot.doctor.doctor.is_active
            or Availability.objects.filter(
                doctor=slot.doctor,
                date=slot.date,
                is_active=True,
                is_leave=True,
            ).exists()
            or Appointment.objects.filter(
                availability=slot,
                is_active=True,
            ).exclude(appointment_status=AppointmentStatus.CANCELLED.value).exists()
        ):
            raise AppointmentSlotConflict()

        appointment = Appointment.objects.create(
            **{
                **validated_data,
                "availability": slot,
                "appointment_status": AppointmentStatus.PENDING_PAYMENT.value,
                "hold_expires_at": now + timedelta(
                    minutes=settings.APPOINTMENT_HOLD_MINUTES
                ),
            }
        )
        slot.is_available = False
        slot.save(update_fields=["is_available", "updated_at"])
        return appointment


@transaction.atomic
def release_appointment_hold(*, appointment_id, patient=None, only_if_expired=False, now=None):
    now = now or timezone.now()
    invoice_id = Invoice.objects.filter(
        appointment_id=appointment_id,
    ).values_list("id", flat=True).first()
    payment = None
    if invoice_id:
        payment = Payment.objects.select_for_update().filter(
            invoice_id=invoice_id,
        ).order_by("-created_at").first()
        invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
    else:
        invoice = None

    availability_id = Appointment.objects.filter(
        pk=appointment_id,
    ).values_list("availability_id", flat=True).first()
    if not availability_id:
        return False
    slot = Availability.objects.select_for_update().get(pk=availability_id)
    appointment = Appointment.objects.select_for_update().get(pk=appointment_id)

    if patient is not None and appointment.patient_id != patient.id:
        return False
    if appointment.appointment_status != AppointmentStatus.PENDING_PAYMENT.value:
        return False
    if appointment.hold_expires_at is None:
        return False
    if only_if_expired and appointment.hold_expires_at > now:
        return False
    if payment and payment.status == PaymentStatus.SUCCESS.value:
        return False

    if payment and payment.status == PaymentStatus.PENDING.value:
        payment.status = PaymentStatus.FAILED.value
        payment.save(update_fields=["status", "updated_at"])

    appointment.appointment_status = AppointmentStatus.CANCELLED.value
    appointment.save(update_fields=["appointment_status", "updated_at"])
    another_booking = Appointment.objects.filter(
        availability=slot,
        is_active=True,
    ).exclude(
        pk=appointment.pk,
    ).exclude(
        appointment_status=AppointmentStatus.CANCELLED.value,
    ).exists()
    slot.is_available = (
        slot.is_active
        and not slot.is_leave
        and slot.doctor.doctor.is_active
        and not another_booking
    )
    slot.save(update_fields=["is_available", "updated_at"])
    return True


def release_expired_appointment_holds(*, now=None):
    now = now or timezone.now()
    appointment_ids = list(
        Appointment.objects.filter(
            is_active=True,
            appointment_status=AppointmentStatus.PENDING_PAYMENT.value,
            hold_expires_at__lte=now,
        ).values_list("id", flat=True)
    )
    released = 0
    for appointment_id in appointment_ids:
        if release_appointment_hold(
            appointment_id=appointment_id,
            only_if_expired=True,
            now=now,
        ):
            released += 1
    return released


def appointment_start_datetime(appointment):
    if not appointment.availability.date or not appointment.availability.start_time:
        return None
    start = datetime.combine(
        appointment.availability.date,
        appointment.availability.start_time,
    )
    return timezone.make_aware(start, get_current_timezone())


def _lock_appointment_payment(appointment_id):
    invoice_id = Invoice.objects.filter(
        appointment_id=appointment_id,
    ).values_list("id", flat=True).first()
    if not invoice_id:
        return None, None
    payment = Payment.objects.select_for_update().filter(
        invoice_id=invoice_id,
    ).order_by("-created_at").first()
    invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
    return invoice, payment


def _appointment_can_change(appointment, now):
    if appointment.appointment_status not in (
        AppointmentStatus.PENDING_PAYMENT.value,
        AppointmentStatus.SCHEDULED.value,
        AppointmentStatus.CONFIRMED.value,
    ):
        return False
    start = appointment_start_datetime(appointment)
    if start is None:
        return False
    cutoff = timedelta(
        hours=settings.APPOINTMENT_CANCELLATION_CUTOFF_HOURS,
    )
    return now < start - cutoff


@transaction.atomic
def cancel_patient_appointment(*, appointment_id, patient, now=None):
    now = now or timezone.now()
    if not Appointment.objects.filter(
        pk=appointment_id,
        patient=patient,
    ).exists():
        return None

    invoice, payment = _lock_appointment_payment(appointment_id)
    availability_id = Appointment.objects.filter(
        pk=appointment_id,
        patient=patient,
    ).values_list("availability_id", flat=True).first()
    slot = Availability.objects.select_for_update().select_related(
        "doctor",
        "doctor__doctor",
    ).get(pk=availability_id)
    appointment = Appointment.objects.select_for_update().select_related(
        "availability",
    ).get(pk=appointment_id, patient=patient)

    if not _appointment_can_change(appointment, now):
        raise AppointmentActionConflict(
            "This appointment is no longer cancellable. Cancellations must be made before the cutoff."
        )
    if (
        appointment.appointment_status == AppointmentStatus.PENDING_PAYMENT.value
        and appointment.hold_expires_at
        and appointment.hold_expires_at <= now
    ):
        raise AppointmentActionConflict("The appointment payment hold has expired.")

    refund_requested = bool(
        invoice
        and (
            invoice.is_paid
            or (payment and payment.status == PaymentStatus.SUCCESS.value)
        )
    )
    if payment and payment.status == PaymentStatus.PENDING.value:
        payment.status = PaymentStatus.FAILED.value
        payment.save(update_fields=["status", "updated_at"])
    if refund_requested and not appointment.refund_requested:
        appointment.refund_requested = True
        appointment.refund_requested_at = now

    appointment.appointment_status = AppointmentStatus.CANCELLED.value
    appointment.save(update_fields=[
        "appointment_status",
        "refund_requested",
        "refund_requested_at",
        "updated_at",
    ])
    another_booking = Appointment.objects.filter(
        availability=slot,
        is_active=True,
    ).exclude(
        pk=appointment.pk,
    ).exclude(
        appointment_status=AppointmentStatus.CANCELLED.value,
    ).exists()
    on_leave = slot.is_leave or Availability.objects.filter(
        doctor=slot.doctor,
        date=slot.date,
        is_active=True,
        is_leave=True,
    ).exists()
    slot.is_available = (
        slot.is_active
        and not on_leave
        and slot.doctor.doctor.is_active
        and not another_booking
    )
    slot.save(update_fields=["is_available", "updated_at"])
    return {"refund_requested": refund_requested}


@transaction.atomic
def reschedule_patient_appointment(
    *,
    appointment_id,
    patient,
    new_availability_id,
    now=None,
):
    now = now or timezone.now()
    appointment_ref = Appointment.objects.filter(
        pk=appointment_id,
        patient=patient,
    ).values("availability_id").first()
    if not appointment_ref:
        return None
    old_availability_id = appointment_ref["availability_id"]
    if old_availability_id == new_availability_id:
        raise AppointmentActionConflict("Choose a different appointment slot.")

    invoice, payment = _lock_appointment_payment(appointment_id)
    slots = {
        slot.pk: slot
        for slot in Availability.objects.select_for_update().select_related(
            "doctor",
            "doctor__doctor",
        ).filter(
            pk__in=[old_availability_id, new_availability_id],
        ).order_by("pk")
    }
    if old_availability_id not in slots or new_availability_id not in slots:
        raise AppointmentSlotConflict("The selected appointment slot is unavailable.")
    old_slot = slots[old_availability_id]
    new_slot = slots[new_availability_id]
    appointment = Appointment.objects.select_for_update().select_related(
        "availability",
    ).get(pk=appointment_id, patient=patient)

    if appointment.availability_id != old_availability_id:
        raise AppointmentActionConflict("The appointment has changed. Refresh and try again.")
    if not _appointment_can_change(appointment, now):
        raise AppointmentActionConflict(
            "This appointment is no longer eligible for rescheduling."
        )
    if appointment.appointment_status == AppointmentStatus.PENDING_PAYMENT.value:
        raise AppointmentActionConflict(
            "Complete or cancel the appointment payment before rescheduling."
        )
    if payment and payment.status == PaymentStatus.PENDING.value:
        raise AppointmentActionConflict(
            "This appointment payment is still pending."
        )
    if new_slot.doctor_id != appointment.doctor_id:
        raise AppointmentSlotConflict("Choose an available slot with the same doctor.")

    today = localdate(now)
    if (
        new_slot.date < today
        or (
            new_slot.date == today
            and new_slot.start_time
            and new_slot.start_time <= timezone.localtime(now).time()
        )
        or not new_slot.is_active
        or not new_slot.is_available
        or new_slot.is_leave
        or not new_slot.start_time
        or not new_slot.end_time
        or not new_slot.doctor.doctor.is_active
        or Availability.objects.filter(
            doctor=new_slot.doctor,
            date=new_slot.date,
            is_active=True,
            is_leave=True,
        ).exists()
        or Appointment.objects.filter(
            availability=new_slot,
            is_active=True,
        ).exclude(appointment_status=AppointmentStatus.CANCELLED.value).exists()
    ):
        raise AppointmentSlotConflict()

    new_slot.is_available = False
    new_slot.save(update_fields=["is_available", "updated_at"])
    appointment.availability = new_slot
    appointment.save(update_fields=["availability", "updated_at"])
    old_slot.is_available = (
        old_slot.is_active
        and not old_slot.is_leave
        and old_slot.doctor.doctor.is_active
        and not Availability.objects.filter(
            doctor=old_slot.doctor,
            date=old_slot.date,
            is_active=True,
            is_leave=True,
        ).exists()
        and not Appointment.objects.filter(
            availability=old_slot,
            is_active=True,
        ).exclude(
            pk=appointment.pk,
        ).exclude(
            appointment_status=AppointmentStatus.CANCELLED.value,
        ).exists()
    )
    old_slot.save(update_fields=["is_available", "updated_at"])
    return appointment
