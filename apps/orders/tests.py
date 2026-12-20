from tempfile import TemporaryDirectory
from unittest.mock import patch

import razorpay
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import PatientProfile, User
from apps.core.constants.default_values import PaymentStatus
from apps.medistore.models import Category, Inventory, Medicine, PrescriptionUpload
from apps.medistore.services import cart_services
from apps.orders.models import Invoice, Order, Payment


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
        self.patient = PatientProfile.objects.create(patient=self.user)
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

    def test_checkout_endpoint_requires_authentication(self):
        response = APIClient().post(self.checkout_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_empty_cart_checkout_returns_validation_error(self):
        response = self.client.post(self.checkout_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"], "Cart is empty.")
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
        )
        response, create_order = self.start_checkout(self.rx_medicine, upload.id)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        create_order.assert_called_once()
        self.assertEqual(response.data["data"]["payment"]["order_id"], str(Order.objects.get().id))
        order = Order.objects.get()
        self.assertEqual(order.prescription_id, upload.id)
        self.assertTrue(cart_services.get_cart_item(self.patient).exists())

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
        self.assertEqual(payment.status, PaymentStatus.SUCCESS.value)
        self.assertTrue(invoice.is_paid)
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
