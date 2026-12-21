import hashlib
import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, time
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import close_old_connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from django.utils.timezone import localdate
from rest_framework.test import APIClient

from apps.accounts.models import PatientProfile, User
from apps.core.constants.default_values import (
    AppointmentStatus,
    PaymentMethod,
    PaymentStatus,
    Role,
)
from apps.docbook.models import Appointment, Availability
from apps.doctors.models import Department, DoctorProfile, Specialization
from apps.orders.models import Invoice, Payment


class AppointmentTestSetupMixin:
    def setUp(self):
        self.patient_user = User.objects.create_user(
            email="appointment-patient@example.test",
            first_name="Appointment",
            last_name="Patient",
            password="test-password",
        )
        self.patient = PatientProfile.objects.create(patient=self.patient_user)
        self.doctor_user = User.objects.create_user(
            email="appointment-doctor@example.test",
            first_name="Appointment",
            last_name="Doctor",
            password="test-password",
            role=Role.DOCTOR.value,
        )
        self.doctor = DoctorProfile.objects.create(
            doctor=self.doctor_user,
            experience_years=5,
            license_number="APPOINTMENT-DOCTOR",
            consultation_fee=Decimal("750.00"),
        )
        self.slot = self.create_slot()
        self.client = APIClient()
        self.client.force_authenticate(self.patient_user)
        self.booking_url = "/api/appointments/book/"

    def create_slot(self, *, date=None, is_available=True):
        return Availability.objects.create(
            doctor=self.doctor,
            date=date or localdate() + timedelta(days=1),
            start_time=time(10, 0),
            end_time=time(10, 30),
            is_available=is_available,
        )

    def book(self, availability=None):
        with patch(
            "apps.docbook.views.appointment_view.appointment_services.appointment_checkout",
            return_value={"razorpay_order_id": "rzp-test-order"},
        ):
            return self.client.post(
                self.booking_url,
                {
                    "appointment_type": 4,
                    "availability": str((availability or self.slot).id),
                    "notes": "Consultation notes",
                },
                format="json",
            )

    def create_payment_for_appointment(self):
        appointment = Appointment.objects.get()
        invoice = Invoice.objects.create(
            patient=self.patient,
            appointment=appointment,
            invoice_number=f"INV-{uuid4().hex[:8].upper()}",
            subtotal=Decimal("750.00"),
            tax_amount=Decimal("90.00"),
            total_amount=Decimal("840.00"),
        )
        payment = Payment.objects.create(
            transaction_id=f"order_{uuid4().hex}",
            invoice=invoice,
            amount=invoice.total_amount,
            payment_method=PaymentMethod.RAZORPAY.value,
            status=PaymentStatus.PENDING.value,
        )
        return appointment, invoice, payment


@override_settings(APPOINTMENT_HOLD_MINUTES=10)
class PatientAppointmentBookingTests(AppointmentTestSetupMixin, TestCase):
    def test_booking_creates_a_ten_minute_pending_payment_hold(self):
        before = timezone.now()

        response = self.book()

        appointment = Appointment.objects.get()
        self.slot.refresh_from_db()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(appointment.appointment_status, AppointmentStatus.PENDING_PAYMENT.value)
        self.assertGreaterEqual(appointment.hold_expires_at, before + timedelta(minutes=9))
        self.assertLessEqual(appointment.hold_expires_at, before + timedelta(minutes=11))
        self.assertFalse(self.slot.is_available)

    def test_past_and_on_leave_slots_are_rejected(self):
        past_slot = self.create_slot(date=localdate() - timedelta(days=1))
        leave_slot = self.slot
        Availability.objects.create(
            doctor=self.doctor,
            date=leave_slot.date,
            start_time=None,
            end_time=None,
            is_available=False,
            is_leave=True,
        )

        self.assertEqual(self.book(past_slot).status_code, 409)
        self.assertEqual(self.book(leave_slot).status_code, 409)
        self.assertEqual(Appointment.objects.count(), 0)

    def test_unavailable_doctor_and_slot_are_rejected(self):
        self.doctor_user.is_active = False
        self.doctor_user.save(update_fields=["is_active"])

        self.assertEqual(self.book().status_code, 409)
        self.assertEqual(Appointment.objects.count(), 0)

        self.doctor_user.is_active = True
        self.doctor_user.save(update_fields=["is_active"])
        self.slot.is_available = False
        self.slot.save(update_fields=["is_available"])
        self.assertEqual(self.book().status_code, 409)
        self.slot.is_available = True
        self.slot.is_active = False
        self.slot.save(update_fields=["is_available", "is_active"])
        self.assertEqual(self.book().status_code, 409)

    def test_expired_hold_is_released_when_patient_reads_slots(self):
        self.assertEqual(self.book().status_code, 201)
        appointment = Appointment.objects.get()
        _, _, payment = self.create_payment_for_appointment()
        appointment.hold_expires_at = timezone.now() - timedelta(seconds=1)
        appointment.save(update_fields=["hold_expires_at"])

        response = self.client.get(
            "/api/availability/slots/",
            {"doctor_id": str(self.doctor.id), "date": self.slot.date.isoformat()},
        )

        appointment.refresh_from_db()
        self.slot.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(appointment.appointment_status, AppointmentStatus.CANCELLED.value)
        self.assertEqual(payment.status, PaymentStatus.FAILED.value)
        self.assertTrue(self.slot.is_available)
        self.assertTrue(response.data["results"][0]["is_available"])

    def test_patient_slot_api_requires_authentication(self):
        response = APIClient().get(
            "/api/availability/slots/",
            {"doctor_id": str(self.doctor.id), "date": self.slot.date.isoformat()},
        )

        self.assertEqual(response.status_code, 401)

    def test_patient_can_release_payment_hold_after_checkout_is_cancelled(self):
        self.assertEqual(self.book().status_code, 201)
        appointment = Appointment.objects.get()

        response = self.client.post(
            f"/api/appointments/{appointment.id}/payment-cancel/",
            {},
            format="json",
        )

        appointment.refresh_from_db()
        self.slot.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(appointment.appointment_status, AppointmentStatus.CANCELLED.value)
        self.assertTrue(self.slot.is_available)

    def test_another_patient_cannot_release_an_appointment_hold(self):
        self.assertEqual(self.book().status_code, 201)
        appointment = Appointment.objects.get()
        other_user = User.objects.create_user(
            email="another-appointment-patient@example.test",
            first_name="Another",
            last_name="Patient",
            password="test-password",
        )
        PatientProfile.objects.create(patient=other_user)
        other_client = APIClient()
        other_client.force_authenticate(other_user)

        response = other_client.post(
            f"/api/appointments/{appointment.id}/payment-cancel/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.slot.refresh_from_db()
        self.assertFalse(self.slot.is_available)

class PatientDoctorCatalogTests(AppointmentTestSetupMixin, TestCase):
    def setUp(self):
        super().setUp()
        department = Department.objects.create(name="Clinical Medicine")
        specialization = Specialization.objects.create(
            name="Cardiology",
            department=department,
        )
        self.doctor.specialization = specialization
        self.doctor.contact_number = "9876543210"
        self.doctor.license_number = "PRIVATE-LICENSE-123"
        self.doctor.save(update_fields=["specialization", "contact_number", "license_number"])

    def test_patient_catalog_filters_and_exposes_only_public_doctor_details(self):
        response = self.client.get(
            "/api/patient/doctors/",
            {
                "search": "Appointment Doctor Cardiology",
                "specialization": "Cardiology",
                "department": "Clinical Medicine",
                "page_size": 1,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["pages"], 1)
        result = response.data["results"][0]
        self.assertEqual(result["id"], str(self.doctor.id))
        self.assertEqual(result["specialization"], "Cardiology")
        self.assertEqual(result["department"], "Clinical Medicine")
        self.assertNotIn("email", result)
        self.assertNotIn("contact_number", result)
        self.assertNotIn("license_number", result)
        self.assertNotIn("clinic_address", result)
        prefilled = self.client.get(
            "/api/patient/doctors/",
            {"doctor_id": str(self.doctor.id)},
        )
        self.assertEqual(prefilled.status_code, 200)
        self.assertEqual(prefilled.data["results"][0]["id"], str(self.doctor.id))

    def test_patient_catalog_requires_authentication(self):
        response = APIClient().get("/api/patient/doctors/")

        self.assertEqual(response.status_code, 401)

    def test_patient_catalog_paginates_doctors(self):
        another_user = User.objects.create_user(
            email="second-appointment-doctor@example.test",
            first_name="Second",
            last_name="Doctor",
            password="test-password",
            role=Role.DOCTOR.value,
        )
        DoctorProfile.objects.create(
            doctor=another_user,
            experience_years=2,
            license_number="SECOND-PRIVATE-LICENSE",
            consultation_fee=Decimal("650.00"),
        )

        response = self.client.get("/api/patient/doctors/", {"page_size": 1})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(response.data["pages"], 2)
        self.assertIsNotNone(response.data["next"])


@override_settings(
    RAZORPAY_WEBHOOK_SECRET="appointment-webhook-test-secret",
    APPOINTMENT_HOLD_MINUTES=10,
)
class AppointmentPaymentCompletionTests(AppointmentTestSetupMixin, TestCase):
    def webhook(self, payment, *, signature_override=None):
        body = json.dumps({
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "order_id": payment.transaction_id,
                        "id": "pay_appointment_test",
                        "amount": int(payment.amount * 100),
                        "currency": "INR",
                    },
                },
            },
        }).encode("utf-8")
        signature = hmac.new(
            b"appointment-webhook-test-secret",
            body,
            hashlib.sha256,
        ).hexdigest()
        return self.client.post(
            "/webhooks/razorpay/",
            data=body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=signature_override or signature,
        )

    def verify(self, payment):
        with patch(
            "apps.orders.views.payment_view.client.utility.verify_payment_signature"
        ):
            return self.client.post(
                "/payment/verify-razorpay",
                {
                    "razorpay_order_id": payment.transaction_id,
                    "razorpay_payment_id": "pay_appointment_test",
                    "razorpay_signature": "test-signature",
                },
                format="json",
            )

    def test_verify_then_webhook_confirms_once(self):
        self.assertEqual(self.book().status_code, 201)
        appointment, invoice, payment = self.create_payment_for_appointment()

        verified = self.verify(payment)
        webhook = self.webhook(payment)

        appointment.refresh_from_db()
        payment.refresh_from_db()
        invoice.refresh_from_db()
        self.assertEqual(verified.status_code, 200)
        self.assertEqual(webhook.status_code, 200)
        self.assertEqual(appointment.appointment_status, AppointmentStatus.CONFIRMED.value)
        self.assertEqual(payment.status, PaymentStatus.SUCCESS.value)
        self.assertTrue(invoice.is_paid)

    def test_webhook_then_verify_confirms_once(self):
        self.assertEqual(self.book().status_code, 201)
        appointment, _, payment = self.create_payment_for_appointment()

        webhook = self.webhook(payment)
        verified = self.verify(payment)

        appointment.refresh_from_db()
        self.assertEqual(webhook.status_code, 200)
        self.assertEqual(verified.status_code, 200)
        self.assertEqual(appointment.appointment_status, AppointmentStatus.CONFIRMED.value)

    def test_duplicate_webhook_is_idempotent(self):
        self.assertEqual(self.book().status_code, 201)
        appointment, _, payment = self.create_payment_for_appointment()

        first = self.webhook(payment)
        second = self.webhook(payment)

        appointment.refresh_from_db()
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(appointment.appointment_status, AppointmentStatus.CONFIRMED.value)
        self.assertEqual(Payment.objects.filter(status=PaymentStatus.SUCCESS.value).count(), 1)

    def test_bad_webhook_signature_does_not_confirm_or_release(self):
        self.assertEqual(self.book().status_code, 201)
        appointment, _, payment = self.create_payment_for_appointment()

        response = self.webhook(payment, signature_override="invalid")

        appointment.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(appointment.appointment_status, AppointmentStatus.PENDING_PAYMENT.value)
        self.assertEqual(payment.status, PaymentStatus.PENDING.value)

    def test_payment_cancellation_releases_hold_and_late_capture_records_refund(self):
        self.assertEqual(self.book().status_code, 201)
        appointment, _, payment = self.create_payment_for_appointment()

        cancelled = self.client.post(
            f"/api/appointments/{appointment.id}/payment-cancel/",
            {},
            format="json",
        )
        captured = self.webhook(payment)

        appointment.refresh_from_db()
        self.slot.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(captured.status_code, 200)
        self.assertEqual(appointment.appointment_status, AppointmentStatus.CANCELLED.value)
        self.assertTrue(appointment.refund_requested)
        self.assertEqual(payment.status, PaymentStatus.SUCCESS.value)
        self.assertTrue(self.slot.is_available)


class AppointmentBookingRaceTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.patient_user = User.objects.create_user(
            email="appointment-race-patient@example.test",
            first_name="Race",
            last_name="Patient",
            password="test-password",
        )
        PatientProfile.objects.create(patient=self.patient_user)
        doctor_user = User.objects.create_user(
            email="appointment-race-doctor@example.test",
            first_name="Race",
            last_name="Doctor",
            password="test-password",
            role=Role.DOCTOR.value,
        )
        doctor = DoctorProfile.objects.create(
            doctor=doctor_user,
            experience_years=3,
            license_number="RACE-DOCTOR",
            consultation_fee=Decimal("500.00"),
        )
        self.slot = Availability.objects.create(
            doctor=doctor,
            date=localdate() + timedelta(days=1),
            start_time=time(11, 0),
            end_time=time(11, 30),
        )

    def test_two_concurrent_booking_requests_only_reserve_one_slot(self):
        barrier = Barrier(2)

        def book():
            close_old_connections()
            client = APIClient()
            user = User.objects.get(pk=self.patient_user.pk)
            client.force_authenticate(user)
            barrier.wait(timeout=10)
            with patch(
                "apps.docbook.views.appointment_view.appointment_services.appointment_checkout",
                return_value={"razorpay_order_id": "rzp-race-order"},
            ):
                response = client.post(
                    "/api/appointments/book/",
                    {
                        "appointment_type": 4,
                        "availability": str(self.slot.id),
                    },
                    format="json",
                )
            status_code = response.status_code
            close_old_connections()
            return status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: book(), range(2)))

        self.assertEqual(results.count(201), 1)
        self.assertEqual(results.count(409), 1)
        self.assertEqual(Appointment.objects.count(), 1)
