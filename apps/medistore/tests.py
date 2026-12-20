from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import PatientProfile, User
from apps.medistore.models import Category, Inventory, Medicine


class MedicineCatalogAndCartApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="catalog-patient@example.com",
            first_name="Catalog",
            last_name="Patient",
            password="test-password",
        )
        self.patient = PatientProfile.objects.create(patient=self.user)
        self.category = Category.objects.create(name="Pain relief", slug="pain-relief")
        self.medicine = Medicine.objects.create(
            SKU="CATALOG-001",
            name="Sample Paracetamol",
            cost_price="5.00",
            retail_price="8.00",
            category=self.category,
            dosage_strength="500 mg",
            salt_composition="Paracetamol",
            manufacturer="Curexa",
        )
        Inventory.objects.create(medicine=self.medicine, quantity=6, stock_alert_level=1)

    def test_catalog_supports_search_category_and_ordering(self):
        response = self.client.get(
            reverse("medicine-list"),
            {"search": "Paracetamol", "category": str(self.category.id), "ordering": "retail_price"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], str(self.medicine.id))
        self.assertTrue(response.data["results"][0]["in_stock"])
        self.assertEqual(response.data["results"][0]["stock_status"], "IN_STOCK")

    def test_catalog_rejects_malformed_category_filter(self):
        response = self.client.get(reverse("medicine-list"), {"category": "not-a-uuid"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("category", response.data)

    def test_cart_add_requires_authentication(self):
        response = APIClient().post(
            reverse("api-cart-items"),
            {"medicine_id": str(self.medicine.id), "quantity": 1},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_authenticated_cart_add_uses_uuid_and_returns_server_totals(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            reverse("api-cart-items"),
            {"medicine_id": str(self.medicine.id), "quantity": 2},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["total_items"], 2)
        self.assertEqual(str(response.data["subtotal"]), "16.00")
        self.assertEqual(str(response.data["total_price"]), "17.92")

    def test_cart_add_rejects_quantity_above_inventory(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            reverse("api-cart-items"),
            {"medicine_id": str(self.medicine.id), "quantity": 7},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_medicine_detail_displays_server_stock_and_prescription_notice(self):
        response = self.client.get(
            reverse("medicine_details"),
            {"id": str(self.medicine.id)},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, f'data-stock-quantity="{6}"')
        self.assertContains(response, "No prescription required")
        self.assertContains(response, "Buy now")
