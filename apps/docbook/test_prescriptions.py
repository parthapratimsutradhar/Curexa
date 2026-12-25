from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.timezone import localdate
from rest_framework.test import APIClient

from apps.accounts.models import PatientProfile, User
from apps.core.constants.default_values import AppointmentStatus, Role
from apps.docbook.models import Prescription, PrescriptionItem
from apps.docbook.tests import AppointmentTestSetupMixin
from apps.doctors.models import DoctorProfile
from apps.medistore.models import CartItem, Category, Inventory, Medicine
from apps.medistore.services import cart_services
from apps.orders.models import Order


class PatientPrescriptionAPITests(AppointmentTestSetupMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.category = Category.objects.create(
            name="Prescription API category",
            slug="prescription-api-category",
        )
        self.medicine = self.create_medicine("PRESCRIPTION-API-001", "Cardio medicine", 3)

    def create_medicine(self, sku, name, stock):
        medicine = Medicine.objects.create(
            SKU=sku,
            name=name,
            cost_price=Decimal("5.00"),
            retail_price=Decimal("12.00"),
            category=self.category,
            dosage_strength="10 mg",
            is_prescription_required=True,
        )
        Inventory.objects.create(medicine=medicine, quantity=stock, stock_alert_level=1)
        return medicine

    def create_prescription(self, *, patient=None, medicine=None, valid_until=None):
        patient = patient or self.patient
        slot = self.create_slot(
            date=localdate() + timedelta(days=5 + Prescription.objects.count()),
        )
        appointment = self.create_appointment(
            patient=patient,
            slot=slot,
            appointment_status=AppointmentStatus.COMPLETED.value,
        )
        prescription = Prescription.objects.create(
            appointment=appointment,
            doctor=self.doctor,
            patient=patient,
            notes="Take as directed.",
            valid_until=valid_until or localdate() + timedelta(days=30),
        )
        PrescriptionItem.objects.create(
            prescription=prescription,
            medicine=medicine or self.medicine,
            quantity=5,
            dosage="1-0-1",
            duration="5 days",
            notes="After meals.",
        )
        return prescription

    def test_list_authentication_ownership_filters_and_pagination(self):
        first = self.create_prescription()
        second = self.create_prescription()
        other_user = User.objects.create_user(
            email="prescription-other-patient@example.test",
            first_name="Other",
            last_name="Patient",
            password="test-password",
        )
        other_patient = PatientProfile.objects.create(patient=other_user)
        other = self.create_prescription(patient=other_patient)

        unauthenticated = APIClient().get("/api/prescriptions/")
        response = self.client.get("/api/prescriptions/", {"page_size": 1})
        filtered = self.client.get(
            "/api/prescriptions/",
            {
                "search": "Cardio medicine",
                "date_from": timezone.localtime(first.created_at).date().isoformat(),
            },
        )

        self.assertEqual(unauthenticated.status_code, 401)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertIsNotNone(response.data["next"])
        self.assertEqual(filtered.data["count"], 2)
        self.assertNotIn(str(other.id), [item["id"] for item in response.data["results"]])
        self.assertNotEqual(first.id, second.id)

    def test_detail_and_pdf_enforce_ownership_and_pdf_signature(self):
        prescription = self.create_prescription()
        other_user = User.objects.create_user(
            email="prescription-detail-other@example.test",
            first_name="Other",
            last_name="Patient",
            password="test-password",
        )
        other_patient = PatientProfile.objects.create(patient=other_user)
        foreign = self.create_prescription(patient=other_patient)

        detail = self.client.get(f"/api/prescriptions/{prescription.id}/")
        foreign_detail = self.client.get(f"/api/prescriptions/{foreign.id}/")
        pdf = self.client.get(f"/prescriptions/{prescription.id}/pdf/")
        foreign_pdf = self.client.get(f"/prescriptions/{foreign.id}/pdf/")

        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data["items"][0]["medicine_id"], str(self.medicine.id))
        self.assertEqual(foreign_detail.status_code, 404)
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertIn("attachment; filename=", pdf["Content-Disposition"])
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertEqual(foreign_pdf.status_code, 404)
        appointment_link = detail.data["appointment_url"]
        appointment_response = self.client.get(
            "/api/appointments/mine/",
            {
                "status": "completed",
                "appointment_id": str(prescription.appointment_id),
            },
        )
        self.assertIn(f"appointment_id={prescription.appointment_id}", appointment_link)
        self.assertEqual(
            appointment_response.data["results"][0]["prescription_id"],
            str(prescription.id),
        )

    def test_order_medicines_rejects_another_patients_prescription(self):
        other_user = User.objects.create_user(
            email="prescription-order-other@example.test",
            first_name="Other",
            last_name="Patient",
            password="test-password",
        )
        other_patient = PatientProfile.objects.create(patient=other_user)
        foreign = self.create_prescription(patient=other_patient)

        response = self.client.post(
            f"/api/prescriptions/{foreign.id}/order-medicines/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(CartItem.objects.filter(cart__owner=self.patient).exists())

    def test_order_medicines_uses_explicit_fk_adds_to_existing_cart_without_guessing(self):
        prescription = self.create_prescription()
        cart_services.add_item(self.patient, self.medicine, 1)

        response = self.client.post(
            f"/api/prescriptions/{prescription.id}/order-medicines/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["added"][0]["medicine_id"], str(self.medicine.id))
        self.assertEqual(response.data["added"][0]["quantity_added"], 1)
        self.assertEqual(response.data["needs_confirmation"], [])
        self.assertEqual(response.data["unmatched"], [])
        self.assertEqual(
            CartItem.objects.get(cart__owner=self.patient, medicine=self.medicine).quantity,
            2,
        )

    def test_order_medicines_reports_out_of_stock_and_unavailable_without_fuzzy_guessing(self):
        out_of_stock = self.create_medicine("PRESCRIPTION-API-002", "No stock medicine", 0)
        unavailable = self.create_medicine("PRESCRIPTION-API-003", "Inactive medicine", 5)
        unavailable.is_active = False
        unavailable.save(update_fields=["is_active"])
        prescription = self.create_prescription(medicine=out_of_stock)
        PrescriptionItem.objects.create(
            prescription=prescription,
            medicine=unavailable,
            dosage="Once daily",
        )

        response = self.client.post(
            f"/api/prescriptions/{prescription.id}/order-medicines/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["out_of_stock"][0]["medicine_id"], str(out_of_stock.id))
        self.assertEqual(response.data["unavailable"][0]["medicine_id"], str(unavailable.id))
        self.assertEqual(response.data["needs_confirmation"], [])
        self.assertEqual(response.data["unmatched"], [])
        self.assertFalse(CartItem.objects.filter(cart__owner=self.patient).exists())

    def prepare_checkout(self):
        self.patient.street = "21 Checkout Street"
        self.patient.city = "Pune"
        self.patient.state = "Maharashtra"
        self.patient.pin_code = "411001"
        self.patient.country = "India"
        self.patient.phone_number = "9876543210"
        self.patient.save()
        cart_services.add_item(self.patient, self.medicine, 1)

    def test_expired_doctor_prescription_cannot_satisfy_checkout(self):
        self.prepare_checkout()
        prescription = self.create_prescription(valid_until=localdate() - timedelta(days=1))

        response = self.client.post(
            reverse("order_checkout"),
            {"doctor_prescription_id": str(prescription.id)},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("expired", response.data["error"].lower())
        self.assertEqual(Order.objects.count(), 0)

    def test_other_patients_doctor_prescription_cannot_be_attached_at_checkout(self):
        self.prepare_checkout()
        other_user = User.objects.create_user(
            email="checkout-prescription-other@example.test",
            first_name="Other",
            last_name="Patient",
            password="test-password",
        )
        other_patient = PatientProfile.objects.create(patient=other_user)
        prescription = self.create_prescription(patient=other_patient)

        response = self.client.post(
            reverse("order_checkout"),
            {"doctor_prescription_id": str(prescription.id)},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(Order.objects.count(), 0)

    def test_valid_doctor_prescription_satisfies_checkout_and_links_to_order(self):
        self.prepare_checkout()
        prescription = self.create_prescription()

        with patch(
            "apps.orders.services.payment_service.client.order.create",
            return_value={"id": "rzp-doctor-prescription"},
        ):
            response = self.client.post(
                reverse("order_checkout"),
                {"doctor_prescription_id": str(prescription.id)},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        order = Order.objects.get(patient=self.patient)
        self.assertEqual(order.doctor_prescription_id, prescription.id)
        details = self.client.get(f"/api/orders/{order.id}/")
        self.assertEqual(details.status_code, 200)
        self.assertEqual(
            details.data["doctor_prescription"]["id"],
            str(prescription.id),
        )

    def test_doctor_issued_prescriptions_require_and_persist_validity_date(self):
        appointment = self.create_appointment()
        doctor_client = APIClient()
        doctor_client.force_authenticate(self.doctor_user)
        payload = {
            "appointment_id": str(appointment.id),
            "diagnosis": "Routine follow-up",
            "items": [{
                "medicine_id": str(self.medicine.id),
                "quantity": 1,
                "dosage": "Once daily",
                "duration": "7 days",
            }],
        }

        missing_date = doctor_client.post(
            reverse("doctor_prescription_create_api"),
            payload,
            format="json",
        )
        payload["valid_until"] = (localdate() + timedelta(days=30)).isoformat()
        created = doctor_client.post(
            reverse("doctor_prescription_create_api"),
            payload,
            format="json",
        )

        self.assertEqual(missing_date.status_code, 400)
        self.assertEqual(created.status_code, 201)
        prescription = Prescription.objects.get(appointment=appointment)
        self.assertEqual(prescription.valid_until, localdate() + timedelta(days=30))

    def test_doctor_can_view_existing_prescription_before_editing(self):
        prescription = self.create_prescription()
        doctor_client = APIClient()
        doctor_client.force_authenticate(self.doctor_user)

        response = doctor_client.get(
            reverse(
                "doctor_appointment_prescription_api",
                kwargs={"appointment_id": prescription.appointment_id},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["exists"])
        self.assertEqual(response.data["id"], str(prescription.id))
        self.assertEqual(response.data["advice"], "Take as directed.")
        self.assertEqual(response.data["items"][0]["medicine_id"], str(self.medicine.id))
        self.assertEqual(response.data["items"][0]["dosage"], "1-0-1")

    def test_doctor_appointment_without_a_prescription_returns_create_state(self):
        appointment = self.create_appointment()
        doctor_client = APIClient()
        doctor_client.force_authenticate(self.doctor_user)

        response = doctor_client.get(
            reverse(
                "doctor_appointment_prescription_api",
                kwargs={"appointment_id": appointment.id},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"exists": False})

    def test_doctor_cannot_view_another_doctors_appointment_prescription(self):
        prescription = self.create_prescription()
        other_doctor_user = User.objects.create_user(
            email="other-prescription-doctor@example.test",
            role=Role.DOCTOR.value,
            password="test-password",
        )
        DoctorProfile.objects.create(
            doctor=other_doctor_user,
            experience_years=1,
            license_number="OTHER-PRESCRIPTION-DOCTOR",
        )
        other_doctor_client = APIClient()
        other_doctor_client.force_authenticate(other_doctor_user)

        response = other_doctor_client.get(
            reverse(
                "doctor_appointment_prescription_api",
                kwargs={"appointment_id": prescription.appointment_id},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_doctor_can_update_existing_prescription_without_creating_a_duplicate(self):
        prescription = self.create_prescription()
        doctor_client = APIClient()
        doctor_client.force_authenticate(self.doctor_user)
        payload = {
            "appointment_id": str(prescription.appointment_id),
            "valid_until": (localdate() + timedelta(days=45)).isoformat(),
            "diagnosis": "Updated diagnosis",
            "advice": "Updated advice",
            "items": [{
                "medicine_id": str(self.medicine.id),
                "quantity": 8,
                "dosage": "Twice daily",
                "duration": "10 days",
                "notes": "Take after meals.",
            }],
        }

        response = doctor_client.put(
            reverse(
                "doctor_appointment_prescription_api",
                kwargs={"appointment_id": prescription.appointment_id},
            ),
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        prescription.refresh_from_db()
        self.assertEqual(prescription.notes, "Diagnosis: Updated diagnosis\n\nAdvice: Updated advice")
        self.assertEqual(prescription.valid_until, localdate() + timedelta(days=45))
        self.assertEqual(Prescription.objects.filter(appointment=prescription.appointment).count(), 1)
        item = PrescriptionItem.objects.get(prescription=prescription)
        self.assertEqual(item.quantity, 8)
        self.assertEqual(item.dosage, "Twice daily")
