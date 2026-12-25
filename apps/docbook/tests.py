import hashlib
import hmac
import json
from io import StringIO
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, time
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import close_old_connections
from django.core.management import call_command
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.timezone import localdate
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import PatientProfile, User
from apps.core.constants.default_values import (
    AppointmentStatus,
    AppointmentType,
    PaymentMethod,
    PaymentStatus,
    Role,
)
from apps.docbook.models import Appointment, Availability, Prescription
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

    def create_slot(self, *, date=None, is_available=True, start_time=time(10, 0)):
        return Availability.objects.create(
            doctor=self.doctor,
            date=date or localdate() + timedelta(days=1),
            start_time=start_time,
            end_time=time(10, 30),
            is_available=is_available,
        )

    def create_appointment(
        self,
        *,
        appointment_status=AppointmentStatus.SCHEDULED.value,
        slot=None,
        patient=None,
        appointment_type=AppointmentType.CONSULTATION.value,
        join_url="",
    ):
        slot = slot or self.slot
        slot.is_available = False
        slot.save(update_fields=["is_available"])
        return Appointment.objects.create(
            appointment_type=appointment_type,
            availability=slot,
            appointment_status=appointment_status,
            patient=patient or self.patient,
            doctor=self.doctor,
            base_fee=Decimal("750.00"),
            join_url=join_url,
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


class AppointmentBookingPageTests(AppointmentTestSetupMixin, TestCase):
    def test_booking_page_uses_custom_controls_and_guided_steps(self):
        self.client.cookies["access_token"] = str(AccessToken.for_user(self.patient_user))

        response = self.client.get(reverse("appointment_book"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "css/custom_select.css")
        self.assertContains(response, "js/custom_select.js")
        self.assertContains(response, "css/enduser/appointment_booking.css")
        self.assertContains(response, 'data-booking-step="doctor"')
        self.assertContains(response, 'data-booking-step="slot"')
        self.assertContains(response, 'data-booking-step="review"')
        self.assertContains(response, 'id="changeBookingDoctor"')
        self.assertContains(response, 'id="slotHeading" tabindex="-1"')
        self.assertContains(response, 'id="appointmentCalendar"')
        self.assertNotContains(response, 'type="date"')
        self.assertNotContains(response, 'type="time"')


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

    def test_release_expired_holds_management_command_releases_holds(self):
        self.assertEqual(self.book().status_code, 201)
        appointment, _, payment = self.create_payment_for_appointment()
        appointment.hold_expires_at = timezone.now() - timedelta(seconds=1)
        appointment.save(update_fields=["hold_expires_at"])
        output = StringIO()

        call_command("release_expired_holds", stdout=output)

        appointment.refresh_from_db()
        payment.refresh_from_db()
        self.slot.refresh_from_db()
        self.assertIn("Released 1 expired appointment hold(s).", output.getvalue())
        self.assertEqual(
            appointment.appointment_status,
            AppointmentStatus.CANCELLED.value,
        )
        self.assertEqual(payment.status, PaymentStatus.FAILED.value)
        self.assertTrue(self.slot.is_available)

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


@override_settings(APPOINTMENT_CANCELLATION_CUTOFF_HOURS=2)
class PatientAppointmentManagementTests(AppointmentTestSetupMixin, TestCase):
    def setUp(self):
        super().setUp()

    def test_mine_requires_authentication_and_filters_tabs_and_paginates(self):
        first = self.create_appointment()
        second_slot = self.create_slot(date=localdate() + timedelta(days=2))
        second = self.create_appointment(
            appointment_status=AppointmentStatus.CONFIRMED.value,
            slot=second_slot,
        )
        completed_slot = self.create_slot(date=localdate() + timedelta(days=3))
        self.create_appointment(
            appointment_status=AppointmentStatus.COMPLETED.value,
            slot=completed_slot,
        )
        cancelled_slot = self.create_slot(date=localdate() + timedelta(days=4))
        self.create_appointment(
            appointment_status=AppointmentStatus.CANCELLED.value,
            slot=cancelled_slot,
        )
        another_user = User.objects.create_user(
            email="not-in-my-appointments@example.test",
            first_name="Another",
            last_name="Patient",
            password="test-password",
        )
        other_patient = PatientProfile.objects.create(patient=another_user)
        other_slot = self.create_slot(date=localdate() + timedelta(days=5))
        other_appointment = self.create_appointment(
            appointment_status=AppointmentStatus.CONFIRMED.value,
            slot=other_slot,
            patient=other_patient,
        )

        unauthenticated = APIClient().get("/api/appointments/mine/")
        upcoming = self.client.get(
            "/api/appointments/mine/",
            {"status": "upcoming", "page_size": 1},
        )
        completed = self.client.get(
            "/api/appointments/mine/",
            {"status": "completed"},
        )
        cancelled = self.client.get(
            "/api/appointments/mine/",
            {"status": "cancelled"},
        )

        self.assertEqual(unauthenticated.status_code, 401)
        self.assertEqual(upcoming.status_code, 200)
        self.assertEqual(upcoming.data["count"], 2)
        self.assertEqual(upcoming.data["results"][0]["id"], str(first.id))
        self.assertNotIn(
            str(other_appointment.id),
            [item["id"] for item in upcoming.data["results"]],
        )
        self.assertIsNotNone(upcoming.data["next"])
        self.assertEqual(completed.data["count"], 1)
        self.assertEqual(
            completed.data["results"][0]["status"],
            AppointmentStatus.COMPLETED.value,
        )
        self.assertEqual(cancelled.data["count"], 1)
        self.assertEqual(
            cancelled.data["results"][0]["status"],
            AppointmentStatus.CANCELLED.value,
        )

    def test_completed_appointment_includes_only_its_patient_prescription_id(self):
        appointment = self.create_appointment(
            appointment_status=AppointmentStatus.COMPLETED.value,
        )
        prescription = Prescription.objects.create(
            appointment=appointment,
            doctor=self.doctor,
            patient=self.patient,
            notes="Follow-up",
        )

        response = self.client.get(
            "/api/appointments/mine/",
            {"status": "completed"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["results"][0]["prescription_id"],
            str(prescription.id),
        )

    def test_join_url_is_returned_only_for_video_appointments_with_a_url(self):
        without_url = self.create_appointment(
            appointment_type=AppointmentType.VIDEO_CONSULTATION.value,
        )
        linked_slot = self.create_slot(date=localdate() + timedelta(days=2))
        with_url = self.create_appointment(
            appointment_status=AppointmentStatus.CONFIRMED.value,
            slot=linked_slot,
            appointment_type=AppointmentType.VIDEO_CONSULTATION.value,
            join_url="https://video.example.test/appointment",
        )
        response = self.client.get("/api/appointments/mine/")
        results = {item["id"]: item for item in response.data["results"]}

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("join_url", results[str(without_url.id)])
        self.assertEqual(
            results[str(with_url.id)]["join_url"],
            "https://video.example.test/appointment",
        )

    def test_patient_can_cancel_once_and_repeat_cancel_conflicts(self):
        appointment = self.create_appointment(
            appointment_status=AppointmentStatus.CONFIRMED.value,
        )

        cancelled = self.client.post(
            f"/api/appointments/{appointment.id}/cancel/",
            {},
            format="json",
        )
        repeated = self.client.post(
            f"/api/appointments/{appointment.id}/cancel/",
            {},
            format="json",
        )

        appointment.refresh_from_db()
        self.slot.refresh_from_db()
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(repeated.status_code, 409)
        self.assertEqual(appointment.appointment_status, AppointmentStatus.CANCELLED.value)
        self.assertTrue(self.slot.is_available)
        self.assertFalse(appointment.refund_requested)

    def test_paid_cancellation_records_a_support_refund_request(self):
        appointment = self.create_appointment(
            appointment_status=AppointmentStatus.CONFIRMED.value,
        )
        _, invoice, payment = self.create_payment_for_appointment()
        payment.status = PaymentStatus.SUCCESS.value
        payment.save(update_fields=["status"])
        invoice.is_paid = True
        invoice.save(update_fields=["is_paid"])

        response = self.client.post(
            f"/api/appointments/{appointment.id}/cancel/",
            {},
            format="json",
        )

        appointment.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["refund_requested"])
        self.assertIn("Refund handled by support", response.data["detail"])
        self.assertTrue(appointment.refund_requested)
        self.assertIsNotNone(appointment.refund_requested_at)

    def test_past_cutoff_or_completed_appointments_cannot_be_cancelled(self):
        appointment_start = timezone.localtime() + timedelta(hours=1)
        near_slot = Availability.objects.create(
            doctor=self.doctor,
            date=appointment_start.date(),
            start_time=appointment_start.time().replace(second=0, microsecond=0),
            end_time=(appointment_start + timedelta(minutes=30)).time().replace(second=0, microsecond=0),
            is_available=False,
        )
        near = self.create_appointment(
            appointment_status=AppointmentStatus.CONFIRMED.value,
            slot=near_slot,
        )
        completed_slot = self.create_slot(date=localdate() + timedelta(days=2))
        completed = self.create_appointment(
            appointment_status=AppointmentStatus.COMPLETED.value,
            slot=completed_slot,
        )

        near_response = self.client.post(
            f"/api/appointments/{near.id}/cancel/",
            {},
            format="json",
        )
        completed_response = self.client.post(
            f"/api/appointments/{completed.id}/cancel/",
            {},
            format="json",
        )

        near.refresh_from_db()
        self.assertEqual(near_response.status_code, 409)
        self.assertEqual(completed_response.status_code, 409)
        self.assertEqual(near.appointment_status, AppointmentStatus.CONFIRMED.value)

    def test_other_patient_cannot_cancel_or_reschedule_appointment(self):
        appointment = self.create_appointment(
            appointment_status=AppointmentStatus.CONFIRMED.value,
        )
        other_user = User.objects.create_user(
            email="other-management-patient@example.test",
            first_name="Other",
            last_name="Patient",
            password="test-password",
        )
        PatientProfile.objects.create(patient=other_user)
        other_client = APIClient()
        other_client.force_authenticate(other_user)
        new_slot = self.create_slot(date=localdate() + timedelta(days=2))

        cancelled = other_client.post(
            f"/api/appointments/{appointment.id}/cancel/",
            {},
            format="json",
        )
        rescheduled = other_client.post(
            f"/api/appointments/{appointment.id}/reschedule/",
            {"availability_id": str(new_slot.id)},
            format="json",
        )

        appointment.refresh_from_db()
        self.assertEqual(cancelled.status_code, 404)
        self.assertEqual(rescheduled.status_code, 404)
        self.assertEqual(appointment.appointment_status, AppointmentStatus.CONFIRMED.value)

    def test_cancel_and_reschedule_require_authentication(self):
        appointment = self.create_appointment(
            appointment_status=AppointmentStatus.CONFIRMED.value,
        )
        new_slot = self.create_slot(date=localdate() + timedelta(days=2))
        unauthenticated = APIClient()

        cancelled = unauthenticated.post(
            f"/api/appointments/{appointment.id}/cancel/",
            {},
            format="json",
        )
        rescheduled = unauthenticated.post(
            f"/api/appointments/{appointment.id}/reschedule/",
            {"availability_id": str(new_slot.id)},
            format="json",
        )

        self.assertEqual(cancelled.status_code, 401)
        self.assertEqual(rescheduled.status_code, 401)

    def test_reschedule_swaps_slots_without_creating_another_payment(self):
        appointment = self.create_appointment(
            appointment_status=AppointmentStatus.CONFIRMED.value,
        )
        _, invoice, payment = self.create_payment_for_appointment()
        payment.status = PaymentStatus.SUCCESS.value
        payment.save(update_fields=["status"])
        invoice.is_paid = True
        invoice.save(update_fields=["is_paid"])
        new_slot = self.create_slot(date=localdate() + timedelta(days=2))
        payment_count = Payment.objects.count()

        response = self.client.post(
            f"/api/appointments/{appointment.id}/reschedule/",
            {"availability_id": str(new_slot.id)},
            format="json",
        )

        appointment.refresh_from_db()
        self.slot.refresh_from_db()
        new_slot.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(appointment.availability_id, new_slot.id)
        self.assertTrue(self.slot.is_available)
        self.assertFalse(new_slot.is_available)
        self.assertEqual(Payment.objects.count(), payment_count)

    def test_reschedule_rejects_another_doctors_slot(self):
        appointment = self.create_appointment(
            appointment_status=AppointmentStatus.CONFIRMED.value,
        )
        other_user = User.objects.create_user(
            email="reschedule-other-doctor@example.test",
            first_name="Other",
            last_name="Doctor",
            password="test-password",
            role=Role.DOCTOR.value,
        )
        other_doctor = DoctorProfile.objects.create(
            doctor=other_user,
            experience_years=4,
            license_number="RESCHEDULE-OTHER-DOCTOR",
            consultation_fee=Decimal("650.00"),
        )
        other_slot = Availability.objects.create(
            doctor=other_doctor,
            date=localdate() + timedelta(days=2),
            start_time=time(11, 0),
            end_time=time(11, 30),
        )

        response = self.client.post(
            f"/api/appointments/{appointment.id}/reschedule/",
            {"availability_id": str(other_slot.id)},
            format="json",
        )

        appointment.refresh_from_db()
        self.slot.refresh_from_db()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(appointment.availability_id, self.slot.id)
        self.assertFalse(self.slot.is_available)
        self.assertTrue(other_slot.is_available)

    def test_pending_payment_appointment_cannot_be_rescheduled(self):
        appointment = self.create_appointment(
            appointment_status=AppointmentStatus.PENDING_PAYMENT.value,
        )
        self.create_payment_for_appointment()
        new_slot = self.create_slot(date=localdate() + timedelta(days=2))

        response = self.client.post(
            f"/api/appointments/{appointment.id}/reschedule/",
            {"availability_id": str(new_slot.id)},
            format="json",
        )

        appointment.refresh_from_db()
        self.slot.refresh_from_db()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(appointment.availability_id, self.slot.id)
        self.assertFalse(self.slot.is_available)

    def test_taken_reschedule_slot_preserves_original_booking(self):
        appointment = self.create_appointment(
            appointment_status=AppointmentStatus.CONFIRMED.value,
        )
        new_slot = self.create_slot(
            date=localdate() + timedelta(days=2),
            is_available=False,
        )
        self.create_appointment(
            appointment_status=AppointmentStatus.CONFIRMED.value,
            slot=new_slot,
        )

        response = self.client.post(
            f"/api/appointments/{appointment.id}/reschedule/",
            {"availability_id": str(new_slot.id)},
            format="json",
        )

        appointment.refresh_from_db()
        self.slot.refresh_from_db()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(appointment.availability_id, self.slot.id)
        self.assertFalse(self.slot.is_available)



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
