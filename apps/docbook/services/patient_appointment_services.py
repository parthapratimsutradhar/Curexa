from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.timezone import localdate

from apps.core.constants.default_values import AppointmentStatus, PaymentStatus
from apps.docbook.exceptions import AppointmentSlotConflict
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
