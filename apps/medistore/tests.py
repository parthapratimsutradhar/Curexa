import uuid
from tempfile import TemporaryDirectory

from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import PatientProfile, User
from apps.medistore.models import (
    Category,
    Inventory,
    Medicine,
    PrescriptionOCRJob,
    PrescriptionUpload,
)
from apps.medistore.services.prescription_recognition_service import (
    extract_prescription_text,
    process_prescription,
)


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

    def test_public_catalog_loads_custom_select_and_catalog_styles(self):
        response = self.client.get(reverse("medicines_list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, "css/custom_select.css")
        self.assertContains(response, "js/custom_select.js")
        self.assertContains(response, "css/enduser/medicine_catalog.css")
        self.assertContains(response, 'id="medicineCategory"')
        self.assertContains(response, 'id="medicinePrescription"')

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

    def test_medicine_detail_renders_safety_data_as_readable_statuses(self):
        self.medicine.safety_info = {
            "pregnancy": {"status": "caution", "note": "Ask your doctor before use."},
            "breastfeeding": {"status": "avoid", "note": ""},
            "important_warning": "Read the label before use.",
        }
        self.medicine.save(update_fields=["safety_info"])

        response = self.client.get(
            reverse("medicine_details"),
            {"id": str(self.medicine.id)},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, "Ask your doctor before use.")
        self.assertContains(response, "Read the label before use.")
        self.assertContains(response, "Breastfeeding")
        self.assertContains(response, "Avoid")
        self.assertNotContains(response, "{&#x27;status&#x27;")

    def test_cart_update_remove_and_totals_use_server_response(self):
        self.client.force_authenticate(self.user)
        added = self.client.post(
            reverse("api-cart-items"),
            {"medicine_id": str(self.medicine.id), "quantity": 2},
            format="json",
        )
        item_id = added.data["items"][0]["cart_item_id"]
        item_url = reverse("api-cart-item", kwargs={"item_id": item_id})

        updated = self.client.patch(item_url, {"quantity": 3}, format="json")
        self.assertEqual(updated.status_code, status.HTTP_200_OK)
        self.assertEqual(updated.data["total_items"], 3)
        self.assertEqual(str(updated.data["subtotal"]), "24.00")
        self.assertEqual(str(updated.data["total_price"]), "26.88")

        removed = self.client.delete(item_url)
        self.assertEqual(removed.status_code, status.HTTP_200_OK)
        self.assertEqual(removed.data["items"], [])
        self.assertEqual(removed.data["total_items"], 0)
        self.assertEqual(str(removed.data["total_price"]), "0.00")

    def test_cart_item_update_and_remove_are_owner_scoped(self):
        self.client.force_authenticate(self.user)
        added = self.client.post(
            reverse("api-cart-items"),
            {"medicine_id": str(self.medicine.id), "quantity": 1},
            format="json",
        )
        item_id = added.data["items"][0]["cart_item_id"]
        item_url = reverse("api-cart-item", kwargs={"item_id": item_id})
        other_user = User.objects.create_user(
            email="other-cart-patient@example.com",
            first_name="Other",
            last_name="Patient",
            password="test-password",
        )
        PatientProfile.objects.create(patient=other_user)
        self.client.force_authenticate(other_user)

        updated = self.client.patch(item_url, {"quantity": 2}, format="json")
        removed = self.client.delete(item_url)

        self.assertEqual(updated.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(removed.status_code, status.HTTP_404_NOT_FOUND)


class PrescriptionUploadApiTests(APITestCase):
    def setUp(self):
        self.storage_directory = TemporaryDirectory()
        self.file_field = PrescriptionUpload._meta.get_field("file")
        self.original_storage = self.file_field.storage
        self.file_field.storage = FileSystemStorage(location=self.storage_directory.name)
        self.user = User.objects.create_user(
            email="prescription-patient@example.com",
            first_name="Prescription",
            last_name="Patient",
            password="test-password",
        )
        self.patient = PatientProfile.objects.create(patient=self.user)
        self.client.force_authenticate(self.user)
        self.url = reverse("api-prescriptions")

    def tearDown(self):
        self.file_field.storage = self.original_storage
        self.storage_directory.cleanup()
        super().tearDown()

    def test_prescription_endpoints_require_authentication(self):
        anonymous = APIClient()
        upload_id = uuid.uuid4()

        self.assertEqual(anonymous.get(self.url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(
            anonymous.get(reverse("api-prescription-file", kwargs={"upload_id": upload_id})).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            anonymous.delete(reverse("api-prescription-detail", kwargs={"upload_id": upload_id})).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_upload_rejects_unsupported_file_type(self):
        upload = SimpleUploadedFile("script.exe", b"MZinvalid", content_type="application/octet-stream")

        response = self.client.post(self.url, {"file": upload}, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("file", response.data)

    def test_upload_rejects_files_over_five_megabytes(self):
        content = b"%PDF-1.4\n" + (b"x" * (16 * 1024 * 1024))
        upload = SimpleUploadedFile("large.pdf", content, content_type="application/pdf")

        response = self.client.post(self.url, {"file": upload}, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("file", response.data)

    def test_upload_validates_signature_and_allows_owner_to_view_file(self):
        mismatched = SimpleUploadedFile("wrong.pdf", b"not a pdf", content_type="application/pdf")
        invalid_response = self.client.post(self.url, {"file": mismatched}, format="multipart")
        self.assertEqual(invalid_response.status_code, status.HTTP_400_BAD_REQUEST)

        content = b"\x89PNG\r\n\x1a\nprescription content"
        upload = SimpleUploadedFile("valid.png", content, content_type="image/png")
        response = self.client.post(self.url, {"file": upload}, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["status"], PrescriptionUpload.Status.PENDING)
        self.assertNotIn("file", response.data)
        self.assertEqual(self.client.get(self.url).data[0]["id"], response.data["id"])
        file_response = self.client.get(
            reverse("api-prescription-file", kwargs={"upload_id": response.data["id"]})
        )
        self.assertEqual(file_response.status_code, status.HTTP_200_OK)
        self.assertEqual(b"".join(file_response.streaming_content), content)

        deleted = self.client.delete(
            reverse("api-prescription-detail", kwargs={"upload_id": response.data["id"]})
        )
        self.assertEqual(deleted.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(PrescriptionUpload.objects.filter(pk=response.data["id"]).exists())

    def test_another_patient_cannot_view_or_delete_prescription_file(self):
        upload = SimpleUploadedFile("private.png", b"\x89PNG\r\n\x1a\nprivate", content_type="image/png")
        created = self.client.post(self.url, {"file": upload}, format="multipart")
        upload_id = created.data["id"]
        other_user = User.objects.create_user(
            email="other-prescription-patient@example.com",
            first_name="Another",
            last_name="Patient",
            password="test-password",
        )
        PatientProfile.objects.create(patient=other_user)
        self.client.force_authenticate(other_user)

        file_response = self.client.get(
            reverse("api-prescription-file", kwargs={"upload_id": upload_id})
        )
        delete_response = self.client.delete(
            reverse("api-prescription-detail", kwargs={"upload_id": upload_id})
        )

        self.assertEqual(file_response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(delete_response.status_code, status.HTTP_404_NOT_FOUND)


class PrescriptionRecognitionExtractionTests(TestCase):
    @override_settings(PRESCRIPTION_OCR_ENABLED=False)
    def test_disabled_ocr_never_starts_successful_processing(self):
        user = User.objects.create_user(
            email="ocr-disabled@example.test",
            first_name="OCR",
            last_name="Disabled",
            password="test-password",
        )
        patient = PatientProfile.objects.create(patient=user)
        upload = PrescriptionUpload.objects.create(
            patient=patient,
            file=SimpleUploadedFile(
                "ocr-disabled.png",
                b"\x89PNG\r\n\x1a\nocr-disabled",
                content_type="image/png",
            ),
        )
        job = PrescriptionOCRJob.objects.create(upload=upload)

        result = process_prescription(upload, job)

        self.assertEqual(result.status, PrescriptionOCRJob.Status.CANCELLED)
        self.assertEqual(result.error_code, "OCR_DISABLED")

    def test_common_abbreviations_and_missing_fields_are_unambiguous(self):
        extracted = extract_prescription_text(
            "Tab Amoxicillin 500 mg 1 tablet TDS PC for 5 days"
        )

        self.assertEqual(extracted["strength"], "500 mg")
        self.assertIn("TDS", extracted["frequency"])
        self.assertEqual(extracted["food_instruction"], "after food")
        self.assertEqual(extracted["duration"], "5 days")
        self.assertIsNone(extracted["quantity"])
        self.assertIn("three times daily", extracted["schedule"][0])

    def test_od_is_not_silently_resolved_outside_context(self):
        extracted = extract_prescription_text("Tab Levothyroxine 25 mcg OD")

        self.assertIn("OD", extracted["frequency"])
        self.assertIn("once daily", extracted["schedule"])

    def test_sos_and_missing_duration_remain_explicit(self):
        extracted = extract_prescription_text("Inj Paracetamol 1 ml SOS")

        self.assertTrue(extracted["sos"])
        self.assertIsNone(extracted["duration"])
