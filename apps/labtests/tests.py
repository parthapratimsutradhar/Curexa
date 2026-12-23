import hashlib
import hmac
import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import PatientProfile, User
from apps.core.constants.default_values import PaymentStatus, TestBookingStatus
from apps.labtests.models import (
    LabCollectionSlot,
    LabTestReport,
    MedicalTest,
    TestBooking,
    TestCategory,
)
from apps.labtests.services.booking_services import (
    LabBookingError,
    create_lab_booking,
)
from apps.orders.models import Invoice, Payment


@override_settings(
    RAZORPAY_WEBHOOK_SECRET="lab-webhook-test-secret",
    LAB_TEST_SLOT_CAPACITY=4,
)
class LabTestApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="lab-patient@example.test",
            first_name="Lab",
            last_name="Patient",
            password="test-password",
        )
        self.patient = PatientProfile.objects.create(
            patient=self.user,
            house_number="12",
            street="Lab Street",
            city="Pune",
            state="Maharashtra",
            pin_code="411001",
            country="India",
            phone_number="9876543210",
        )
        self.category = TestCategory.objects.create(
            name="Lab Blood",
            slug="lab-blood",
            description="Blood panel tests",
        )
        self.test_one = MedicalTest.objects.create(
            name="Complete Blood Count",
            category=self.category,
            price="450.00",
        )
        self.test_two = MedicalTest.objects.create(
            name="Lipid Panel",
            category=self.category,
            price="650.00",
        )
        self.client.force_authenticate(self.user)
        self.booking_url = reverse("api-lab-book")
        self.history_url = reverse("api-lab-history")
        self.booking_date = timezone.localdate() + timedelta(days=1)

    def create_booking(self, test_ids=None, collection_type="CENTER", slot="10:00"):
        with patch(
            "apps.orders.services.payment_service.client.order.create",
            return_value={"id": "lab_order_mock"},
        ):
            return self.client.post(
                self.booking_url,
                {
                    "test_ids": test_ids or [str(self.test_one.id)],
                    "date": self.booking_date.isoformat(),
                    "time": slot,
                    "collection_type": collection_type,
                },
                format="json",
            )

    def create_group(self, patient=None, status_value=TestBookingStatus.BOOKED.value, date=None, start_time="10:00", test=None):
        patient = patient or self.patient
        test = test or self.test_one
        booking_date = date or self.booking_date
        slot, _ = LabCollectionSlot.objects.get_or_create(
            booking_date=booking_date,
            start_time=start_time,
        )
        group_id = uuid.uuid4()
        booking = TestBooking.objects.create(
            patient=patient,
            test=test,
            booking_date=booking_date,
            booking_group=group_id,
            slot=slot,
            status=status_value,
            collection_type="CENTER",
            total_price=test.price,
        )
        invoice = Invoice.objects.create(
            patient=patient,
            test_booking=booking,
            invoice_number="INV-" + uuid.uuid4().hex[:8].upper(),
            subtotal=test.price,
            total_amount=test.price,
        )
        return group_id, booking, invoice

    def webhook(self, payment, signature=None, event="payment.captured"):
        payload = json.dumps({
            "event": event,
            "payload": {
                "payment": {
                    "entity": {
                        "id": "lab_payment_mock",
                        "order_id": payment.transaction_id,
                        "amount": int(payment.amount * 100),
                        "currency": "INR",
                    }
                }
            },
        }, separators=(",", ":")).encode("utf-8")
        digest = hmac.new(
            b"lab-webhook-test-secret",
            payload,
            hashlib.sha256,
        ).hexdigest()
        return self.client.post(
            reverse("razorpay_webhook"),
            payload,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=signature or digest,
        )

    def test_catalog_supports_search_category_sort_and_pagination(self):
        response = self.client.get(
            reverse("api-lab-tests"),
            {"search": "Lipid", "category": "lab-blood", "sort": "price_high", "page_size": 1},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["name"], "Lipid Panel")
        self.assertEqual(response.data["categories"][0]["slug"], "lab-blood")

    def test_booking_requires_authentication_and_validates_home_collection(self):
        anonymous = APIClient().post(
            self.booking_url,
            {
                "test_ids": [str(self.test_one.id)],
                "date": self.booking_date.isoformat(),
                "time": "10:00",
                "collection_type": "CENTER",
            },
            format="json",
        )
        self.assertEqual(anonymous.status_code, status.HTTP_401_UNAUTHORIZED)

        self.patient.street = ""
        self.patient.save(update_fields=["street"])
        response = self.create_booking(collection_type="HOME")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("profile address", response.data["detail"])
        self.assertEqual(TestBooking.objects.count(), 0)

    def test_history_requires_authentication(self):
        response = APIClient().get(self.history_url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_booking_creates_one_group_and_invoice_for_multiple_tests(self):
        response = self.create_booking(
            test_ids=[str(self.test_one.id), str(self.test_two.id)]
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        group_id = response.data["booking_id"]
        rows = list(TestBooking.objects.filter(booking_group=group_id))
        invoice = Invoice.objects.get(test_booking__booking_group=group_id)
        payment = Payment.objects.get(invoice=invoice)
        self.assertEqual(len(rows), 2)
        self.assertEqual({row.status for row in rows}, {TestBookingStatus.PENDING.value})
        self.assertEqual({row.slot.start_time.strftime("%H:%M") for row in rows}, {"10:00"})
        self.assertEqual(invoice.total_amount, 1100)
        self.assertEqual(payment.amount, 1100)
        self.assertEqual(response.data["payment"]["razorpay_order_id"], "lab_order_mock")
        self.assertIsNotNone(rows[0].hold_expires_at)

    def test_razorpay_order_notes_are_json_serializable(self):
        with patch(
            "apps.orders.services.payment_service.client.order.create",
            return_value={"id": "lab_order_serialization_mock"},
        ) as create_order:
            result = create_lab_booking(
                patient=self.patient,
                test_ids=[str(self.test_one.id)],
                date_value=self.booking_date.isoformat(),
                time_value="10:00",
                collection_type="CENTER",
            )

        order_payload = create_order.call_args.args[0]
        json.dumps(order_payload)
        self.assertEqual(order_payload["notes"]["target_type"], "test_booking")
        self.assertIsInstance(order_payload["notes"]["target_id"], str)
        self.assertEqual(result["payment"]["razorpay_order_id"], "lab_order_serialization_mock")

    def test_home_collection_address_is_snapshotted(self):
        created = self.create_booking(collection_type="HOME")
        group_id = created.data["booking_id"]
        original_address = TestBooking.objects.filter(
            booking_group=group_id,
        ).first().collection_address_snapshot
        self.patient.street = "Changed after booking"
        self.patient.save(update_fields=["street"])

        history = self.client.get(self.history_url)

        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertIn("Lab Street", original_address)
        self.assertEqual(history.data["results"][0]["collection_address"], original_address)

    def test_booking_rejects_past_slot_and_full_capacity(self):
        past_date = timezone.localdate() - timedelta(days=1)
        past = self.client.post(
            self.booking_url,
            {
                "test_ids": [str(self.test_one.id)],
                "date": past_date.isoformat(),
                "time": "10:00",
                "collection_type": "CENTER",
            },
            format="json",
        )
        self.assertEqual(past.status_code, status.HTTP_400_BAD_REQUEST)

        slot, _ = LabCollectionSlot.objects.get_or_create(
            booking_date=self.booking_date,
            start_time="10:00",
            defaults={"capacity": 1},
        )
        slot.capacity = 1
        slot.save(update_fields=["capacity"])
        other_user = User.objects.create_user(
            email="lab-slot-owner@example.test",
            password="test-password",
        )
        other_patient = PatientProfile.objects.create(patient=other_user)
        TestBooking.objects.create(
            patient=other_patient,
            test=self.test_two,
            booking_date=self.booking_date,
            booking_group=uuid.uuid4(),
            slot=slot,
            status=TestBookingStatus.BOOKED.value,
            total_price=self.test_two.price,
        )

        response = self.create_booking()

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("just booked", response.data["detail"])

    def test_history_is_patient_scoped_status_filtered_and_paginated(self):
        first_group, _, _ = self.create_group()
        second_group, _, _ = self.create_group(
            date=self.booking_date + timedelta(days=1),
            start_time="11:00",
        )
        other_user = User.objects.create_user(
            email="lab-history-other@example.test",
            password="test-password",
        )
        other_patient = PatientProfile.objects.create(patient=other_user)
        self.create_group(
            patient=other_patient,
            date=self.booking_date + timedelta(days=2),
        )

        response = self.client.get(self.history_url, {"page_size": 1})
        booked = self.client.get(self.history_url, {"status": "booked"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(response.data["results"][0]["id"], str(second_group))
        self.assertNotEqual(response.data["results"][0]["id"], str(first_group))
        self.assertEqual(booked.data["count"], 2)
        self.assertEqual(
            self.client.get(self.history_url, {"status": "invalid"}).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_cancel_paid_booking_records_refund_and_repeat_cancel_conflicts(self):
        group_id, booking, invoice = self.create_group()
        invoice.is_paid = True
        invoice.save(update_fields=["is_paid"])
        url = reverse("api-lab-cancel", kwargs={"booking_group": group_id})

        response = self.client.post(url, {}, format="json")
        repeated = self.client.post(url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["refund_requested"])
        self.assertIn("support", response.data["message"])
        self.assertEqual(repeated.status_code, status.HTTP_409_CONFLICT)
        booking.refresh_from_db()
        self.assertEqual(booking.status, TestBookingStatus.CANCELLED.value)
        self.assertTrue(booking.refund_requested)

    def test_completed_lab_booking_cannot_be_cancelled(self):
        group_id, _, _ = self.create_group(
            status_value=TestBookingStatus.COMPLETED.value
        )

        response = self.client.post(
            reverse("api-lab-cancel", kwargs={"booking_group": group_id}),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_cancel_and_reschedule_hide_another_patients_booking(self):
        group_id, _, _ = self.create_group()
        foreign_user = User.objects.create_user(
            email="lab-foreign-booking@example.test",
            password="test-password",
        )
        PatientProfile.objects.create(patient=foreign_user)
        self.client.force_authenticate(foreign_user)

        cancel = self.client.post(
            reverse("api-lab-cancel", kwargs={"booking_group": group_id}),
            {},
            format="json",
        )
        reschedule = self.client.post(
            reverse("api-lab-reschedule", kwargs={"booking_group": group_id}),
            {"date": (self.booking_date + timedelta(days=1)).isoformat(), "time": "11:00"},
            format="json",
        )

        self.assertEqual(cancel.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(reschedule.status_code, status.HTTP_404_NOT_FOUND)

    def test_reschedule_conflict_keeps_original_slot_and_success_updates_group(self):
        group_id, booking, _ = self.create_group()
        full_slot, _ = LabCollectionSlot.objects.get_or_create(
            booking_date=self.booking_date + timedelta(days=1),
            start_time="11:00",
            defaults={"capacity": 1},
        )
        full_slot.capacity = 1
        full_slot.save(update_fields=["capacity"])
        foreign_user = User.objects.create_user(
            email="lab-slot-full@example.test",
            password="test-password",
        )
        foreign_patient = PatientProfile.objects.create(patient=foreign_user)
        TestBooking.objects.create(
            patient=foreign_patient,
            test=self.test_two,
            booking_date=full_slot.booking_date,
            booking_group=uuid.uuid4(),
            slot=full_slot,
            status=TestBookingStatus.BOOKED.value,
            total_price=self.test_two.price,
        )
        url = reverse("api-lab-reschedule", kwargs={"booking_group": group_id})
        full = self.client.post(
            url,
            {"date": full_slot.booking_date.isoformat(), "time": "11:00"},
            format="json",
        )
        booking.refresh_from_db()
        self.assertEqual(full.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(booking.slot.start_time.strftime("%H:%M"), "10:00")

        moved_date = self.booking_date + timedelta(days=2)
        moved = self.client.post(
            url,
            {"date": moved_date.isoformat(), "time": "12:00"},
            format="json",
        )
        booking.refresh_from_db()
        self.assertEqual(moved.status_code, status.HTTP_200_OK)
        self.assertEqual(booking.booking_date, moved_date)
        self.assertEqual(booking.slot.start_time.strftime("%H:%M"), "12:00")

    def test_report_download_is_private_and_returns_pdf(self):
        group_id, booking, _ = self.create_group(
            status_value=TestBookingStatus.BOOKED.value
        )
        storage_directory = TemporaryDirectory()
        file_field = LabTestReport._meta.get_field("file")
        original_storage = file_field.storage
        file_field.storage = FileSystemStorage(location=storage_directory.name)
        try:
            staff = User.objects.create_user(
                email="lab-report-staff@example.test",
                password="test-password",
            )
            staff.is_staff = True
            staff.save(update_fields=["is_staff"])
            self.client.force_authenticate(staff)
            upload_response = self.client.post(
                reverse("api-lab-report-upload", kwargs={"booking_group": group_id}),
                {"file": SimpleUploadedFile(
                    "result.pdf",
                    b"%PDF-1.4\nlab-result",
                    content_type="application/pdf",
                )},
                format="multipart",
            )
            self.assertEqual(upload_response.status_code, status.HTTP_201_CREATED)
            booking.refresh_from_db()
            self.assertEqual(booking.status, TestBookingStatus.COMPLETED.value)
            token_client = Client()
            token_client.cookies["access_token"] = str(AccessToken.for_user(self.user))
            response = token_client.get(
                reverse("labtest_report", kwargs={"booking_group": group_id})
            )
            content = b"".join(response.streaming_content)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "application/pdf")
            self.assertIn("attachment", response["Content-Disposition"])
            self.assertTrue(content.startswith(b"%PDF-"))

            other_user = User.objects.create_user(
                email="lab-report-other@example.test",
                password="test-password",
            )
            PatientProfile.objects.create(patient=other_user)
            token_client.cookies["access_token"] = str(AccessToken.for_user(other_user))
            foreign = token_client.get(
                reverse("labtest_report", kwargs={"booking_group": group_id})
            )
            self.assertEqual(foreign.status_code, 404)

            unauthenticated = Client().get(
                reverse("labtest_report", kwargs={"booking_group": group_id})
            )
            self.assertEqual(unauthenticated.status_code, 302)
        finally:
            file_field.storage = original_storage
            storage_directory.cleanup()

    def test_staff_report_upload_rejects_non_pdf_and_oversize_files(self):
        group_id, _, _ = self.create_group()
        self.client.force_authenticate(self.user)
        patient_upload = self.client.post(
            reverse("api-lab-report-upload", kwargs={"booking_group": group_id}),
            {"file": SimpleUploadedFile(
                "patient.pdf",
                b"%PDF-1.4\nforbidden",
                content_type="application/pdf",
            )},
            format="multipart",
        )
        self.assertEqual(patient_upload.status_code, status.HTTP_403_FORBIDDEN)

        staff = User.objects.create_user(
            email="lab-report-validation@example.test",
            password="test-password",
        )
        staff.is_staff = True
        staff.save(update_fields=["is_staff"])
        self.client.force_authenticate(staff)
        url = reverse("api-lab-report-upload", kwargs={"booking_group": group_id})

        invalid_type = self.client.post(
            url,
            {"file": SimpleUploadedFile("result.txt", b"not a pdf", content_type="text/plain")},
            format="multipart",
        )
        invalid_content = self.client.post(
            url,
            {"file": SimpleUploadedFile(
                "invalid.pdf",
                b"not a pdf",
                content_type="application/pdf",
            )},
            format="multipart",
        )
        too_large = self.client.post(
            url,
            {"file": SimpleUploadedFile(
                "large.pdf",
                b"%PDF-" + b"x" * (10 * 1024 * 1024 + 1),
                content_type="application/pdf",
            )},
            format="multipart",
        )

        self.assertEqual(invalid_type.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(invalid_content.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(too_large.status_code, status.HTTP_400_BAD_REQUEST)

    def test_verify_then_webhook_completes_the_group_once(self):
        checkout = self.create_booking()
        payment = Payment.objects.get(
            transaction_id=checkout.data["payment"]["razorpay_order_id"]
        )
        group_id = checkout.data["booking_id"]

        with patch("apps.orders.views.payment_view.client.utility.verify_payment_signature"):
            verified = self.client.post(
                reverse("verify_razorpay"),
                {
                    "razorpay_order_id": payment.transaction_id,
                    "razorpay_payment_id": "lab_payment_mock",
                    "razorpay_signature": "signature",
                },
                format="json",
            )
        webhook = self.webhook(payment)
        repeated = self.webhook(payment)

        self.assertEqual(verified.status_code, status.HTTP_200_OK)
        self.assertEqual(verified.data["lab_booking_id"], group_id)
        self.assertEqual(verified.data["lab_history_url"], reverse("labtests_history"))
        self.assertEqual(webhook.status_code, 200)
        self.assertEqual(repeated.status_code, 200)
        self.assertTrue(repeated.json()["already_processed"])
        self.assertEqual(
            set(TestBooking.objects.filter(booking_group=group_id).values_list("status", flat=True)),
            {TestBookingStatus.BOOKED.value},
        )
        payment.refresh_from_db()
        self.assertEqual(payment.status, PaymentStatus.SUCCESS.value)
        self.assertTrue(payment.invoice.is_paid)

    def test_webhook_before_verify_and_bad_signature(self):
        checkout = self.create_booking()
        payment = Payment.objects.get(
            transaction_id=checkout.data["payment"]["razorpay_order_id"]
        )
        group_id = checkout.data["booking_id"]
        invalid = self.webhook(payment, signature="invalid")
        self.assertEqual(invalid.status_code, 400)
        payment.refresh_from_db()
        self.assertEqual(payment.status, PaymentStatus.PENDING.value)

        webhook = self.webhook(payment)
        with patch("apps.orders.views.payment_view.client.utility.verify_payment_signature"):
            verified = self.client.post(
                reverse("verify_razorpay"),
                {
                    "razorpay_order_id": payment.transaction_id,
                    "razorpay_payment_id": "lab_payment_mock",
                    "razorpay_signature": "signature",
                },
                format="json",
            )

        self.assertEqual(webhook.status_code, 200)
        self.assertEqual(verified.status_code, status.HTTP_200_OK)
        self.assertTrue(verified.data["already_verified"])
        self.assertEqual(
            TestBooking.objects.get(booking_group=group_id).status,
            TestBookingStatus.BOOKED.value,
        )

    def test_expired_hold_is_released_and_late_capture_records_refund(self):
        checkout = self.create_booking()
        payment = Payment.objects.get(
            transaction_id=checkout.data["payment"]["razorpay_order_id"]
        )
        group_id = checkout.data["booking_id"]
        TestBooking.objects.filter(booking_group=group_id).update(
            hold_expires_at=timezone.now() - timedelta(seconds=1)
        )

        history = self.client.get(self.history_url)
        payment.refresh_from_db()
        self.assertEqual(payment.status, PaymentStatus.PENDING.value)
        self.assertEqual(history.data["results"][0]["status"], TestBookingStatus.CANCELLED.value)

        webhook = self.webhook(payment)

        self.assertEqual(webhook.status_code, 200)
        rows = TestBooking.objects.filter(booking_group=group_id)
        self.assertEqual(set(rows.values_list("status", flat=True)), {TestBookingStatus.CANCELLED.value})
        self.assertTrue(all(rows.values_list("refund_requested", flat=True)))
        self.assertTrue(Invoice.objects.get(test_booking__booking_group=group_id).is_paid)

    def test_retry_payment_returns_the_existing_pending_order(self):
        checkout = self.create_booking()
        group_id = checkout.data["booking_id"]
        response = self.client.post(
            reverse("api-lab-retry-payment", kwargs={"booking_group": group_id}),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["payment"]["razorpay_order_id"],
            checkout.data["payment"]["razorpay_order_id"],
        )


class LabBookingSlotConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def test_concurrent_requests_cannot_overbook_a_single_slot(self):
        category = TestCategory.objects.create(name="Concurrency Lab")
        medical_test = MedicalTest.objects.create(
            name="Concurrent Panel",
            category=category,
            price="100.00",
        )
        booking_date = timezone.localdate() + timedelta(days=2)
        LabCollectionSlot.objects.create(
            booking_date=booking_date,
            start_time="10:00",
            capacity=1,
        )
        patients = []
        for index in range(2):
            user = User.objects.create_user(
                email=f"lab-race-{index}@example.test",
                password="test-password",
            )
            patients.append(PatientProfile.objects.create(patient=user))
        barrier = threading.Barrier(2)

        def reserve(patient):
            from django.db import close_old_connections

            close_old_connections()
            barrier.wait(timeout=10)
            try:
                return create_lab_booking(
                    patient=patient,
                    test_ids=[str(medical_test.id)],
                    date_value=booking_date.isoformat(),
                    time_value="10:00",
                    collection_type="CENTER",
                )
            except LabBookingError as error:
                return error.status_code
            finally:
                close_old_connections()

        with patch(
            "apps.orders.services.payment_service.client.order.create",
            return_value={"id": "lab_race_order"},
        ):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(reserve, patients))

        self.assertEqual(sum(isinstance(result, dict) for result in results), 1)
        self.assertEqual(results.count(409), 1)
        self.assertEqual(
            TestBooking.objects.filter(
                slot__booking_date=booking_date,
                slot__start_time="10:00",
            ).values("booking_group").distinct().count(),
            1,
        )
