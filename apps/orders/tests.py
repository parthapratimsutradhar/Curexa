import hashlib
import hmac
import json
from datetime import datetime, time, timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

import razorpay
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import PatientProfile, User
from apps.core.constants.default_values import OrderStatus, PaymentMethod, PaymentStatus
from apps.medistore.models import Category, Inventory, Medicine, PrescriptionUpload
from apps.medistore.services import cart_services
from apps.orders.models import Invoice, Order, Payment
from apps.orders.models.order_item_model import OrderItem
from rest_framework_simplejwt.tokens import AccessToken


@override_settings(RAZORPAY_WEBHOOK_SECRET="webhook-test-secret")
class OrderCheckoutAndPaymentApiTests(APITestCase):
    def setUp(self):
        self.storage_directory = TemporaryDirectory()
        self.file_field = PrescriptionUpload._meta.get_field("file")
        self.original_storage = self.file_field.storage
        self.file_field.storage = FileSystemStorage(location=self.storage_directory.name)

        self.user = User.objects.create_user(
            email="checkout-patient@example.com",
            first_name="Checkout",
            last_name="Patient",
            password="test-password",
        )
        self.patient = PatientProfile.objects.create(
            patient=self.user,
            street="21 Checkout Street",
            city="Pune",
            state="Maharashtra",
            pin_code="411001",
            country="India",
            phone_number="9876543210",
        )
        self.category = Category.objects.create(name="Checkout category", slug="checkout-category")
        self.medicine = Medicine.objects.create(
            SKU="CHECKOUT-001",
            name="Checkout medicine",
            cost_price="5.00",
            retail_price="10.00",
            category=self.category,
            dosage_strength="10 mg",
        )
        Inventory.objects.create(medicine=self.medicine, quantity=8, stock_alert_level=1)
        self.rx_medicine = Medicine.objects.create(
            SKU="CHECKOUT-RX-001",
            name="Prescription medicine",
            cost_price="8.00",
            retail_price="20.00",
            category=self.category,
            dosage_strength="20 mg",
            is_prescription_required=True,
        )
        Inventory.objects.create(medicine=self.rx_medicine, quantity=5, stock_alert_level=1)
        self.client.force_authenticate(self.user)
        self.checkout_url = reverse("order_checkout")
        self.verify_url = reverse("verify_razorpay")

    def tearDown(self):
        self.file_field.storage = self.original_storage
        self.storage_directory.cleanup()
        super().tearDown()

    def start_checkout(self, medicine=None, prescription_id=None):
        cart_services.add_item(self.patient, medicine or self.medicine, 1)
        payload = {"prescription_id": str(prescription_id)} if prescription_id else {}
        with patch(
            "apps.orders.services.payment_service.client.order.create",
            return_value={"id": "order_checkout_mock"},
        ) as create_order:
            response = self.client.post(self.checkout_url, payload, format="json")
        return response, create_order

    def send_captured_webhook(self, payment, signature=None, event="payment.captured"):
        payload = json.dumps({
            "event": event,
            "payload": {
                "payment": {
                    "entity": {
                        "id": "payment_captured_mock",
                        "order_id": payment.transaction_id,
                        "amount": int(payment.amount * 100),
                        "currency": "INR",
                    }
                }
            },
        }, separators=(",", ":")).encode("utf-8")
        digest = hmac.new(
            b"webhook-test-secret",
            payload,
            hashlib.sha256,
        ).hexdigest()
        return self.client.post(
            reverse("razorpay_webhook"),
            payload,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=signature or digest,
        )

    def test_checkout_endpoint_requires_authentication(self):
        response = APIClient().post(self.checkout_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_empty_cart_checkout_returns_validation_error(self):
        response = self.client.post(self.checkout_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"], "Cart is empty.")
        self.assertEqual(Order.objects.count(), 0)

    def test_checkout_without_delivery_details_is_rejected(self):
        self.patient.street = ""
        self.patient.city = ""
        self.patient.phone_number = ""
        self.patient.save(update_fields=["street", "city", "phone_number"])
        cart_services.add_item(self.patient, self.medicine, 1)

        with patch("apps.orders.services.payment_service.client.order.create") as create_order:
            response = self.client.post(self.checkout_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("delivery address", response.data["error"].lower())
        create_order.assert_not_called()
        self.assertEqual(Order.objects.count(), 0)

    def test_checkout_rejects_another_patients_address_id(self):
        other_user = User.objects.create_user(
            email="foreign-address@example.com",
            first_name="Foreign",
            last_name="Address",
            password="test-password",
        )
        other_patient = PatientProfile.objects.create(
            patient=other_user,
            street="1 Other Street",
            city="Delhi",
            state="Delhi",
            pin_code="110001",
            country="India",
            phone_number="9999999999",
        )
        cart_services.add_item(self.patient, self.medicine, 1)

        with patch("apps.orders.services.payment_service.client.order.create") as create_order:
            response = self.client.post(
                self.checkout_url,
                {"address_id": str(other_patient.id)},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        create_order.assert_not_called()
        self.assertEqual(Order.objects.count(), 0)

    def test_checkout_gates_prescription_medicines(self):
        cart_services.add_item(self.patient, self.rx_medicine, 1)

        response = self.client.post(self.checkout_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("prescription", response.data["error"].lower())
        self.assertTrue(cart_services.get_cart_item(self.patient).exists())
        self.assertEqual(Order.objects.count(), 0)

    def test_checkout_rejects_another_patients_prescription(self):
        other_user = User.objects.create_user(
            email="foreign-prescription@example.com",
            first_name="Foreign",
            last_name="Patient",
            password="test-password",
        )
        other_patient = PatientProfile.objects.create(patient=other_user)
        upload = PrescriptionUpload.objects.create(
            patient=other_patient,
            file=SimpleUploadedFile("foreign.pdf", b"%PDF-1.4\nforeign", content_type="application/pdf"),
        )
        cart_services.add_item(self.patient, self.rx_medicine, 1)

        response = self.client.post(
            self.checkout_url,
            {"prescription_id": str(upload.id)},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(Order.objects.count(), 0)

    def test_checkout_creates_order_and_keeps_cart_until_payment_is_verified(self):
        upload = PrescriptionUpload.objects.create(
            patient=self.patient,
            file=SimpleUploadedFile("valid.pdf", b"%PDF-1.4\nvalid", content_type="application/pdf"),
            status=PrescriptionUpload.Status.APPROVED,
        )
        response, create_order = self.start_checkout(self.rx_medicine, upload.id)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        create_order.assert_called_once()
        self.assertEqual(response.data["data"]["payment"]["order_id"], str(Order.objects.get().id))
        order = Order.objects.get()
        self.assertEqual(order.prescription_id, upload.id)
        self.assertEqual(order.delivery_address_snapshot, "21 Checkout Street\nPune, Maharashtra\n411001\nIndia")
        self.assertEqual(order.delivery_phone_snapshot, "9876543210")
        self.assertEqual(order.fk_order_invoices_order_id.billing_address, order.delivery_address_snapshot)
        self.assertTrue(cart_services.get_cart_item(self.patient).exists())

    def test_delivery_snapshot_is_not_changed_by_later_profile_edits(self):
        response, _ = self.start_checkout()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        order = Order.objects.get()
        invoice = order.fk_order_invoices_order_id
        self.patient.street = "Edited profile street"
        self.patient.phone_number = "9000000000"
        self.patient.save(update_fields=["street", "phone_number"])

        order.refresh_from_db()
        invoice.refresh_from_db()
        self.assertEqual(order.delivery_address_snapshot, "21 Checkout Street\nPune, Maharashtra\n411001\nIndia")
        self.assertEqual(order.delivery_phone_snapshot, "9876543210")
        self.assertEqual(invoice.billing_address, order.delivery_address_snapshot)

    def test_payment_verification_endpoint_requires_authentication(self):
        response = APIClient().post(self.verify_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_payment_verification_success_marks_invoice_and_clears_purchased_cart_items(self):
        checkout, _ = self.start_checkout()
        self.assertEqual(checkout.status_code, status.HTTP_200_OK)
        payment = Payment.objects.get(transaction_id="order_checkout_mock")
        invoice = payment.invoice
        order = invoice.order

        with patch("apps.orders.views.payment_view.client.utility.verify_payment_signature") as verify:
            response = self.client.post(
                self.verify_url,
                {
                    "razorpay_order_id": payment.transaction_id,
                    "razorpay_payment_id": "payment_mock",
                    "razorpay_signature": "signature_mock",
                    "amount": 1,
                },
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "success")
        self.assertEqual(response.data["order_id"], str(order.id))
        self.assertEqual(response.data["order_url"], reverse("order_details", kwargs={"pk": order.id}))
        verify.assert_called_once()
        payment.refresh_from_db()
        invoice.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(payment.status, PaymentStatus.SUCCESS.value)
        self.assertTrue(invoice.is_paid)
        self.assertEqual(order.order_status, OrderStatus.PROCESSING.value)
        self.assertTrue(order.inventory_deducted)
        self.assertEqual(Inventory.objects.get(medicine=self.medicine).quantity, 7)
        self.assertFalse(cart_services.get_cart_item(self.patient).exists())

    def test_bad_payment_signature_does_not_clear_cart_or_mark_invoice_paid(self):
        checkout, _ = self.start_checkout()
        self.assertEqual(checkout.status_code, status.HTTP_200_OK)
        payment = Payment.objects.get(transaction_id="order_checkout_mock")
        invoice = payment.invoice

        with patch(
            "apps.orders.views.payment_view.client.utility.verify_payment_signature",
            side_effect=razorpay.errors.SignatureVerificationError("bad signature"),
        ):
            response = self.client.post(
                self.verify_url,
                {
                    "razorpay_order_id": payment.transaction_id,
                    "razorpay_payment_id": "payment_bad",
                    "razorpay_signature": "signature_bad",
                },
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        payment.refresh_from_db()
        invoice.refresh_from_db()
        self.assertEqual(payment.status, PaymentStatus.PENDING.value)
        self.assertFalse(invoice.is_paid)
        self.assertEqual(Inventory.objects.get(medicine=self.medicine).quantity, 8)
        self.assertTrue(cart_services.get_cart_item(self.patient).exists())

    def test_payment_record_is_hidden_from_another_patient(self):
        checkout, _ = self.start_checkout()
        self.assertEqual(checkout.status_code, status.HTTP_200_OK)
        payment = Payment.objects.get(transaction_id="order_checkout_mock")
        other_user = User.objects.create_user(
            email="other-checkout-patient@example.com",
            first_name="Other",
            last_name="Patient",
            password="test-password",
        )
        PatientProfile.objects.create(patient=other_user)
        self.client.force_authenticate(other_user)

        with patch("apps.orders.views.payment_view.client.utility.verify_payment_signature") as verify:
            response = self.client.post(
                self.verify_url,
                {
                    "razorpay_order_id": payment.transaction_id,
                    "razorpay_payment_id": "payment_mock",
                    "razorpay_signature": "signature_mock",
                },
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        verify.assert_not_called()

    def test_duplicate_webhook_completes_payment_and_deducts_stock_once(self):
        checkout, _ = self.start_checkout()
        self.assertEqual(checkout.status_code, status.HTTP_200_OK)
        payment = Payment.objects.get(transaction_id="order_checkout_mock")

        first = self.send_captured_webhook(payment)
        duplicate = self.send_captured_webhook(payment)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(Inventory.objects.get(medicine=self.medicine).quantity, 7)
        payment.refresh_from_db()
        self.assertEqual(payment.status, PaymentStatus.SUCCESS.value)
        self.assertFalse(cart_services.get_cart_item(self.patient).exists())

    def test_webhook_before_verify_is_idempotent(self):
        checkout, _ = self.start_checkout()
        self.assertEqual(checkout.status_code, status.HTTP_200_OK)
        payment = Payment.objects.get(transaction_id="order_checkout_mock")
        webhook = self.send_captured_webhook(payment)

        with patch("apps.orders.views.payment_view.client.utility.verify_payment_signature") as verify:
            response = self.client.post(
                self.verify_url,
                {
                    "razorpay_order_id": payment.transaction_id,
                    "razorpay_payment_id": "payment_captured_mock",
                    "razorpay_signature": "signature_mock",
                },
                format="json",
            )

        self.assertEqual(webhook.status_code, 200)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["already_verified"])
        verify.assert_called_once()
        self.assertEqual(Inventory.objects.get(medicine=self.medicine).quantity, 7)
        self.assertFalse(cart_services.get_cart_item(self.patient).exists())

    def test_verify_before_webhook_is_idempotent(self):
        checkout, _ = self.start_checkout()
        self.assertEqual(checkout.status_code, status.HTTP_200_OK)
        payment = Payment.objects.get(transaction_id="order_checkout_mock")
        with patch("apps.orders.views.payment_view.client.utility.verify_payment_signature"):
            verified = self.client.post(
                self.verify_url,
                {
                    "razorpay_order_id": payment.transaction_id,
                    "razorpay_payment_id": "payment_captured_mock",
                    "razorpay_signature": "signature_mock",
                },
                format="json",
            )

        webhook = self.send_captured_webhook(payment)

        self.assertEqual(verified.status_code, status.HTTP_200_OK)
        self.assertEqual(webhook.status_code, 200)
        self.assertEqual(Inventory.objects.get(medicine=self.medicine).quantity, 7)
        self.assertFalse(cart_services.get_cart_item(self.patient).exists())

    def test_webhook_rejects_bad_signature_without_completing_payment(self):
        checkout, _ = self.start_checkout()
        self.assertEqual(checkout.status_code, status.HTTP_200_OK)
        payment = Payment.objects.get(transaction_id="order_checkout_mock")

        response = self.send_captured_webhook(payment, signature="invalid")

        self.assertEqual(response.status_code, 400)
        payment.refresh_from_db()
        self.assertEqual(payment.status, PaymentStatus.PENDING.value)
        self.assertEqual(Inventory.objects.get(medicine=self.medicine).quantity, 8)
        self.assertTrue(cart_services.get_cart_item(self.patient).exists())

    def test_webhook_ignores_unknown_events(self):
        checkout, _ = self.start_checkout()
        self.assertEqual(checkout.status_code, status.HTTP_200_OK)
        payment = Payment.objects.get(transaction_id="order_checkout_mock")

        response = self.send_captured_webhook(payment, event="order.paid")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ignored"})
        payment.refresh_from_db()
        self.assertEqual(payment.status, PaymentStatus.PENDING.value)

    def test_payment_capture_with_insufficient_stock_flags_order_without_overselling(self):
        checkout, _ = self.start_checkout()
        self.assertEqual(checkout.status_code, status.HTTP_200_OK)
        payment = Payment.objects.get(transaction_id="order_checkout_mock")
        order = payment.invoice.order
        Inventory.objects.filter(medicine=self.medicine).update(quantity=0)

        response = self.send_captured_webhook(payment)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["stock_issue"])
        self.assertIn("stock could not be reserved", response.json()["message"])
        payment.refresh_from_db()
        order.refresh_from_db()
        payment.invoice.refresh_from_db()
        self.assertEqual(payment.status, PaymentStatus.SUCCESS.value)
        self.assertTrue(payment.invoice.is_paid)
        self.assertEqual(order.order_status, OrderStatus.STOCK_ISSUE.value)
        self.assertFalse(order.inventory_deducted)
        self.assertEqual(Inventory.objects.get(medicine=self.medicine).quantity, 0)
        self.assertTrue(cart_services.get_cart_item(self.patient).exists())

    def test_paid_order_cancellation_restores_stock_only_once(self):
        checkout, _ = self.start_checkout()
        self.assertEqual(checkout.status_code, status.HTTP_200_OK)
        payment = Payment.objects.get(transaction_id="order_checkout_mock")
        with patch("apps.orders.views.payment_view.client.utility.verify_payment_signature"):
            verified = self.client.post(
                self.verify_url,
                {
                    "razorpay_order_id": payment.transaction_id,
                    "razorpay_payment_id": "payment_captured_mock",
                    "razorpay_signature": "signature_mock",
                },
                format="json",
            )
        self.assertEqual(verified.status_code, status.HTTP_200_OK)
        order = payment.invoice.order
        cancel_url = reverse("api-order-cancel", kwargs={"pk": order.id})

        cancelled = self.client.post(cancel_url, {}, format="json")
        repeated = self.client.post(cancel_url, {}, format="json")

        self.assertEqual(cancelled.status_code, status.HTTP_200_OK)
        self.assertTrue(cancelled.data["refund_requested"])
        self.assertIn("support", cancelled.data["message"].lower())
        self.assertEqual(repeated.status_code, status.HTTP_409_CONFLICT)
        order.refresh_from_db()
        self.assertEqual(order.order_status, OrderStatus.CANCELLED.value)
        self.assertFalse(order.inventory_deducted)
        self.assertEqual(Inventory.objects.get(medicine=self.medicine).quantity, 8)

    def test_pending_payment_order_cannot_be_cancelled(self):
        checkout, _ = self.start_checkout()
        self.assertEqual(checkout.status_code, status.HTTP_200_OK)
        order = Order.objects.get()

        response = self.client.post(
            reverse("api-order-cancel", kwargs={"pk": order.id}),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Inventory.objects.get(medicine=self.medicine).quantity, 8)


class PatientOrderListPageTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(
            email="order-page-patient@example.com",
            first_name="Order",
            last_name="Patient",
            password="test-password",
        )
        self.client.cookies["access_token"] = str(AccessToken.for_user(user))

    def test_order_filters_use_custom_select_and_calendar_controls(self):
        response = self.client.get(reverse("orders"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="orderStatus"')
        self.assertContains(response, 'data-cx-datepicker')
        self.assertContains(response, 'data-display-format="dd-mm-yyyy"')
        self.assertContains(response, "css/custom_select.css")
        self.assertContains(response, "js/custom_select.js")
        self.assertContains(response, "js/admin/components.js")
        self.assertNotContains(response, 'type="date"')


class PatientOrderListApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="order-list-patient@example.com",
            first_name="Order",
            last_name="Patient",
            password="test-password",
        )
        self.patient = PatientProfile.objects.create(patient=self.user)
        self.other_user = User.objects.create_user(
            email="other-order-list-patient@example.com",
            first_name="Other",
            last_name="Patient",
            password="test-password",
        )
        self.other_patient = PatientProfile.objects.create(patient=self.other_user)
        self.category = Category.objects.create(name="Order list category", slug="order-list-category")
        self.medicine = Medicine.objects.create(
            SKU="ORDER-LIST-001",
            name="Vitamin C tablets",
            cost_price="5.00",
            retail_price="12.50",
            category=self.category,
            dosage_strength="500 mg",
        )
        self.url = reverse("api-patient-orders")
        self.client.force_authenticate(self.user)

    def create_order(self, patient=None, order_status=OrderStatus.PENDING_PAYMENT.value):
        return Order.objects.create(
            patient=patient or self.patient,
            order_status=order_status,
        )

    def set_order_date(self, order, value):
        Order.objects.filter(pk=order.pk).update(order_date=value)

    def test_orders_list_requires_authentication(self):
        response = APIClient().get(self.url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list_is_patient_scoped_and_paginated_newest_first(self):
        today = timezone.localdate()
        orders = []
        for days_ago in range(12):
            order = self.create_order()
            self.set_order_date(
                order,
                timezone.make_aware(datetime.combine(today - timedelta(days=days_ago), time(hour=12))),
            )
            orders.append(order)
        foreign_order = self.create_order(patient=self.other_patient)
        self.set_order_date(
            foreign_order,
            timezone.make_aware(datetime.combine(today + timedelta(days=1), time(hour=12))),
        )

        response = self.client.get(self.url, {"page_size": 5})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 12)
        self.assertEqual(len(response.data["results"]), 5)
        self.assertIsNotNone(response.data["next"])
        self.assertEqual(response.data["results"][0]["id"], str(orders[0].id))
        self.assertNotIn(str(foreign_order.id), [item["id"] for item in response.data["results"]])

    def test_status_date_and_search_filters_match_order_id_or_medicine(self):
        today = timezone.localdate()
        current_order = self.create_order(order_status=OrderStatus.DELIVERED.value)
        self.set_order_date(
            current_order,
            timezone.make_aware(datetime.combine(today, time(hour=12))),
        )
        OrderItem.objects.create(
            order=current_order,
            medicine=self.medicine,
            quantity=2,
            unit_price="12.50",
        )
        older_order = self.create_order(order_status=OrderStatus.DELIVERED.value)
        self.set_order_date(
            older_order,
            timezone.make_aware(datetime.combine(today - timedelta(days=2), time(hour=12))),
        )

        filtered = self.client.get(self.url, {
            "status": OrderStatus.DELIVERED.value,
            "date_from": today.isoformat(),
            "date_to": today.isoformat(),
            "search": "vitamin c",
        })
        searched_by_id = self.client.get(self.url, {"search": str(current_order.id)[:8]})

        self.assertEqual(filtered.status_code, status.HTTP_200_OK)
        self.assertEqual(filtered.data["count"], 1)
        self.assertEqual(filtered.data["results"][0]["id"], str(current_order.id))
        self.assertEqual(filtered.data["results"][0]["item_count"], 2)
        self.assertEqual(filtered.data["results"][0]["total_amount"], "25.00")
        self.assertEqual(searched_by_id.data["count"], 1)
        self.assertEqual(searched_by_id.data["results"][0]["id"], str(current_order.id))

    def test_invalid_order_filters_return_validation_errors(self):
        invalid_status = self.client.get(self.url, {"status": "in-progress"})
        invalid_date = self.client.get(self.url, {"date_from": "not-a-date"})
        reversed_dates = self.client.get(self.url, {
            "date_from": "2025-02-02",
            "date_to": "2025-02-01",
        })

        self.assertEqual(invalid_status.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(invalid_date.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(reversed_dates.status_code, status.HTTP_400_BAD_REQUEST)


class PatientOrderDetailApiTests(APITestCase):
    def setUp(self):
        self.storage_directory = TemporaryDirectory()
        self.file_field = PrescriptionUpload._meta.get_field("file")
        self.original_storage = self.file_field.storage
        self.file_field.storage = FileSystemStorage(location=self.storage_directory.name)

        self.user = User.objects.create_user(
            email="order-detail-patient@example.com",
            first_name="Order",
            last_name="Detail",
            password="test-password",
        )
        self.patient = PatientProfile.objects.create(patient=self.user)
        self.other_user = User.objects.create_user(
            email="other-order-detail@example.com",
            first_name="Other",
            last_name="Patient",
            password="test-password",
        )
        self.other_patient = PatientProfile.objects.create(patient=self.other_user)
        self.category = Category.objects.create(name="Order detail category", slug="order-detail-category")
        self.medicine = Medicine.objects.create(
            SKU="ORDER-DETAIL-001",
            name="Detail medicine",
            cost_price="5.00",
            retail_price="12.50",
            category=self.category,
            dosage_strength="500 mg",
        )
        self.inventory = Inventory.objects.create(
            medicine=self.medicine,
            quantity=10,
            stock_alert_level=1,
        )
        self.order = Order.objects.create(
            patient=self.patient,
            order_status=OrderStatus.PROCESSING.value,
        )
        OrderItem.objects.create(
            order=self.order,
            medicine=self.medicine,
            quantity=2,
            unit_price="12.50",
        )
        self.invoice = Invoice.objects.create(
            patient=self.patient,
            order=self.order,
            invoice_number="INV-DETAIL-001",
            billing_address="12 Example Street\nDelhi",
            subtotal="25.00",
            tax_amount="3.00",
            discount_amount="0.00",
            total_amount="28.00",
            is_paid=True,
        )
        self.payment = Payment.objects.create(
            transaction_id="order-detail-payment",
            invoice=self.invoice,
            amount="28.00",
            payment_method=PaymentMethod.RAZORPAY.value,
            status=PaymentStatus.SUCCESS.value,
        )
        self.client.force_authenticate(self.user)
        self.detail_url = reverse("api-patient-order-detail", kwargs={"pk": self.order.id})
        self.invoice_url = reverse("order_invoice", kwargs={"pk": self.order.id})

    def tearDown(self):
        self.file_field.storage = self.original_storage
        self.storage_directory.cleanup()
        super().tearDown()

    def test_detail_requires_authentication_and_hides_another_patients_order(self):
        anonymous = APIClient().get(self.detail_url)
        self.client.force_authenticate(self.other_user)
        foreign = self.client.get(self.detail_url)

        self.assertEqual(anonymous.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(foreign.status_code, status.HTTP_404_NOT_FOUND)

    def test_detail_returns_invoice_items_payment_prescription_and_ordered_timeline(self):
        upload = PrescriptionUpload.objects.create(
            patient=self.patient,
            file=SimpleUploadedFile("order-rx.pdf", b"%PDF-1.4\nprivate", content_type="application/pdf"),
        )
        self.order.prescription = upload
        self.order.save(update_fields=["prescription", "updated_at"])
        self.order.order_status = OrderStatus.SHIPPED.value
        self.order.save(update_fields=["order_status", "updated_at"])
        self.order.order_status = OrderStatus.DELIVERED.value
        self.order.save(update_fields=["order_status", "updated_at"])

        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], str(self.order.id))
        self.assertEqual(response.data["subtotal"], "25.00")
        self.assertEqual(response.data["tax_amount"], "3.00")
        self.assertEqual(response.data["total_amount"], "28.00")
        self.assertEqual(response.data["payment"]["status"], "SUCCESS")
        self.assertEqual(response.data["payment"]["method"], "Razorpay")
        self.assertEqual(response.data["delivery_address"], "12 Example Street\nDelhi")
        self.assertEqual(response.data["items"][0]["line_total"], "25.00")
        self.assertEqual(response.data["items"][0]["quantity"], 2)
        self.assertEqual(response.data["invoice"]["number"], self.invoice.invoice_number)
        self.assertEqual(
            response.data["prescription"]["file_url"],
            reverse("api-prescription-file", kwargs={"upload_id": upload.id}),
        )
        self.assertNotIn("file", response.data["prescription"])
        self.assertEqual(
            [entry["status"] for entry in response.data["timeline"]],
            [OrderStatus.PROCESSING.value, OrderStatus.SHIPPED.value, OrderStatus.DELIVERED.value],
        )
        self.assertFalse(response.data["can_cancel"])
        self.assertTrue(response.data["can_reorder"])

    def test_reorder_adds_available_items_and_reports_unavailable_and_out_of_stock(self):
        inactive = Medicine.objects.create(
            SKU="ORDER-DETAIL-INACTIVE",
            name="Inactive medicine",
            cost_price="3.00",
            retail_price="7.00",
            category=self.category,
            dosage_strength="10 mg",
            is_active=False,
        )
        out_of_stock = Medicine.objects.create(
            SKU="ORDER-DETAIL-OOS",
            name="Out of stock medicine",
            cost_price="4.00",
            retail_price="8.00",
            category=self.category,
            dosage_strength="10 mg",
        )
        Inventory.objects.create(medicine=inactive, quantity=5, stock_alert_level=1)
        Inventory.objects.create(medicine=out_of_stock, quantity=1, stock_alert_level=1)
        OrderItem.objects.create(
            order=self.order,
            medicine=inactive,
            quantity=1,
            unit_price="7.00",
        )
        OrderItem.objects.create(
            order=self.order,
            medicine=out_of_stock,
            quantity=2,
            unit_price="8.00",
        )
        self.order.order_status = OrderStatus.DELIVERED.value
        self.order.save(update_fields=["order_status", "updated_at"])
        reorder_url = reverse("api-order-reorder", kwargs={"pk": self.order.id})

        response = self.client.post(reorder_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item["name"] for item in response.data["added"]], ["Detail medicine"])
        self.assertEqual([item["name"] for item in response.data["unavailable"]], ["Inactive medicine"])
        self.assertEqual([item["name"] for item in response.data["out_of_stock"]], ["Out of stock medicine"])
        self.assertEqual(response.data["cart"]["total_items"], 2)

    def test_reorder_rejects_invalid_status_and_hides_foreign_orders(self):
        reorder_url = reverse("api-order-reorder", kwargs={"pk": self.order.id})
        invalid_status = self.client.post(reorder_url, {}, format="json")

        foreign_order = Order.objects.create(
            patient=self.other_patient,
            order_status=OrderStatus.DELIVERED.value,
        )
        foreign_reorder = self.client.post(
            reverse("api-order-reorder", kwargs={"pk": foreign_order.id}),
            {},
            format="json",
        )
        foreign_cancel = self.client.post(
            reverse("api-order-cancel", kwargs={"pk": foreign_order.id}),
            {},
            format="json",
        )

        self.assertEqual(invalid_status.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(foreign_reorder.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(foreign_cancel.status_code, status.HTTP_404_NOT_FOUND)

    def test_invoice_is_a_private_pdf_with_uuid_route_and_owner_check(self):
        anonymous_response = APIClient().get(self.invoice_url)
        access_token = AccessToken.for_user(self.user)
        response = self.client.get(
            self.invoice_url,
            HTTP_AUTHORIZATION=f"Bearer {access_token}",
        )
        foreign_token = AccessToken.for_user(self.other_user)
        foreign_response = self.client.get(
            self.invoice_url,
            HTTP_AUTHORIZATION=f"Bearer {foreign_token}",
        )

        self.assertEqual(anonymous_response.status_code, 302)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("attachment; filename=", response["Content-Disposition"])
        self.assertIn(self.invoice.invoice_number, response["Content-Disposition"])
        self.assertTrue(response.content.startswith(b"%PDF-"))
        self.assertEqual(foreign_response.status_code, status.HTTP_404_NOT_FOUND)


class OrdersPageNavigationTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="orders-navigation@example.com",
            first_name="Orders",
            last_name="Navigation",
            password="test-password",
        )
        self.patient = PatientProfile.objects.create(patient=self.user)
        self.order = Order.objects.create(
            patient=self.patient,
            order_status=OrderStatus.DELIVERED.value,
        )
        self.client = Client()
        self.client.cookies["access_token"] = str(AccessToken.for_user(self.user))

    def test_my_orders_and_checkout_detail_routes_resolve_with_active_navigation(self):
        orders_response = self.client.get(reverse("orders"))
        detail_url = reverse("order_details", kwargs={"pk": self.order.id})
        detail_response = self.client.get(detail_url)

        self.assertEqual(orders_response.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        for response in (orders_response, detail_response):
            self.assertContains(
                response,
                'class="dropdown-item active" href="/orders/" aria-current="page"',
            )
            self.assertContains(response, "My Orders")

    def test_orders_page_redirects_when_access_token_user_no_longer_exists(self):
        self.user.delete()

        response = self.client.get(reverse("orders"))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/login/?next=/orders/")
