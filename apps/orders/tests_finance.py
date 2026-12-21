from django.test import Client
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import PatientProfile, User
from apps.core.constants.default_values import OrderStatus, Role
from apps.orders.models import Order, OrderStatusHistory


class FinanceOrdersAttentionFilterTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="finance-orders-admin@example.com",
            first_name="Finance",
            last_name="Admin",
            password="test-password",
            role=Role.ADMIN.value,
        )
        self.patient_user = User.objects.create_user(
            email="finance-orders-patient@example.com",
            first_name="Finance",
            last_name="Patient",
            password="test-password",
        )
        self.patient = PatientProfile.objects.create(patient=self.patient_user)
        self.refund_order = Order.objects.create(
            patient=self.patient,
            order_status=OrderStatus.CANCELLED.value,
        )
        OrderStatusHistory.objects.create(
            order=self.refund_order,
            status=OrderStatus.CANCELLED.value,
            note="Patient requested cancellation after payment; refund is handled by support.",
        )
        self.stock_issue_order = Order.objects.create(
            patient=self.patient,
            order_status=OrderStatus.STOCK_ISSUE.value,
        )
        self.client = Client()
        self.client.force_login(self.admin)
        self.url = reverse("finance_orders")

    def test_staff_can_filter_and_see_refund_requested_and_stock_issue_orders(self):
        refunds = self.client.get(self.url, {"status": "refund_requested"})
        stock = self.client.get(self.url, {"status": str(OrderStatus.STOCK_ISSUE.value)})

        self.assertEqual(refunds.status_code, status.HTTP_200_OK)
        self.assertEqual(list(refunds.context["orders"]), [self.refund_order])
        self.assertContains(refunds, "Refund requested")
        self.assertEqual(stock.status_code, status.HTTP_200_OK)
        self.assertEqual(list(stock.context["orders"]), [self.stock_issue_order])
        self.assertContains(stock, "Stock needs review")
