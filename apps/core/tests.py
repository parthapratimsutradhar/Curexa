from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import PatientProfile, User
from apps.core.chatbot.chatbot_service import get_doctors_by_department
from apps.core.constants.default_values import Role
from apps.doctors.models import Department, DoctorProfile, Specialization


class EmergencyMedicalCardTests(TestCase):
    def setUp(self):
        self.patient_user = User.objects.create_user(
            email="emergency-card@example.test",
            first_name="Tara",
            last_name="Patel",
            password="Strong-test-password-2026",
        )
        PatientProfile.objects.create(
            patient=self.patient_user,
            blood_group="B+",
            allergies="Latex",
            chronic_conditions="Asthma",
            medications="Rescue inhaler",
            emergency_contacts="Neel Patel: 9876501234",
            phone_number="9876501234",
        )

    def test_public_emergency_page_shows_help_without_exposing_profile_data(self):
        response = self.client.get(reverse("emergency_care"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Call 112")
        self.assertNotContains(response, "Tara Patel")
        self.assertNotContains(response, "Latex")

    def test_patient_sees_only_their_own_read_only_medical_card(self):
        other_user = User.objects.create_user(
            email="other-emergency@example.test",
            first_name="Ravi",
            last_name="Shah",
            password="Strong-test-password-2026",
        )
        PatientProfile.objects.create(
            patient=other_user,
            blood_group="O-",
            allergies="Peanuts",
        )
        self.client.cookies["access_token"] = str(AccessToken.for_user(self.patient_user))

        response = self.client.get(reverse("emergency_care"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tara Patel")
        self.assertContains(response, "B+")
        self.assertContains(response, "Latex")
        self.assertContains(response, "Neel Patel: 9876501234")
        self.assertNotContains(response, "Ravi Shah")
        self.assertNotContains(response, "Peanuts")

    def test_jwt_patient_is_shown_in_shared_navbar_on_public_pages(self):
        self.client.cookies["access_token"] = str(AccessToken.for_user(self.patient_user))

        for route_name in ("home", "about", "emergency_care"):
            with self.subTest(route_name=route_name):
                response = self.client.get(reverse(route_name))

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Tara")
                self.assertNotContains(response, 'href="/login/"')

    def test_anonymous_user_sees_login_in_shared_navbar(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/login/"')

    def test_django_session_user_remains_shown_in_shared_navbar(self):
        self.client.force_login(self.patient_user)

        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tara")
        self.assertNotContains(response, 'href="/login/"')

    def test_doctor_account_does_not_receive_a_patient_medical_card(self):
        doctor = User.objects.create_user(
            email="emergency-doctor@example.test",
            first_name="Doctor",
            last_name="Account",
            password="Strong-test-password-2026",
            role=Role.DOCTOR.value,
        )
        self.client.cookies["access_token"] = str(AccessToken.for_user(doctor))

        response = self.client.get(reverse("emergency_care"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Call 112")
        self.assertNotContains(response, "Tara Patel")
        self.assertNotContains(response, "Latex")


class ChatbotEndpointTests(TestCase):
    def test_not_found_route_uses_shared_layout_and_returns_404(self):
        response = self.client.get(
            reverse("not_found_page", kwargs={"path": "missing/page"})
        )

        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "enduser/not_found.html")
        self.assertContains(response, "Browse medicines", status_code=404)
        self.assertContains(response, "Emergency help", status_code=404)

    def test_chat_page_renders_shared_ui_and_sets_csrf_cookie(self):
        response = self.client.get(reverse("chat_page"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "enduser/chatbot/chatbot.html")
        self.assertIn("csrftoken", response.cookies)
        self.assertContains(response, "This assistant cannot diagnose illness")
        self.assertContains(response, "js/enduser/chatbot.js")

    @patch(
        "apps.core.chatbot.chatbot_view.diagnose_structured",
        return_value={"severity": "routine", "condition": "Example"},
    )
    def test_chat_api_returns_structured_rule_engine_result(self, diagnose):
        response = self.client.post(
            reverse("chat_api"),
            data='{"message":"headache for one day"}',
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"reply": {"severity": "routine", "condition": "Example"}},
        )
        diagnose.assert_called_once_with("headache for one day")

    def test_chat_api_rejects_bad_json_and_invalid_message_shapes(self):
        for body in ("{", "[]", "{}", '{"message":"   "}', '{"message":42}'):
            with self.subTest(body=body):
                response = self.client.post(
                    reverse("chat_api"),
                    data=body,
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)

    def test_chat_api_rejects_oversized_messages_and_non_post_methods(self):
        too_long = self.client.post(
            reverse("chat_api"),
            data='{"message":"' + ("x" * 501) + '"}',
            content_type="application/json",
        )
        get_response = self.client.get(reverse("chat_api"))

        self.assertEqual(too_long.status_code, 400)
        self.assertEqual(get_response.status_code, 405)

    @patch("apps.core.chatbot.chatbot_service.is_doctor_available_today", return_value=True)
    def test_chatbot_doctor_suggestions_exclude_private_contact_fields(self, _available):
        doctor_user = User.objects.create_user(
            email="chat-doctor@example.test",
            first_name="Sana",
            last_name="Doctor",
            password="Strong-test-password-2026",
            role=Role.DOCTOR.value,
        )
        department = Department.objects.create(name="Cardiology")
        specialization = Specialization.objects.create(
            name="Heart care",
            department=department,
        )
        doctor = DoctorProfile.objects.create(
            doctor=doctor_user,
            specialization=specialization,
            experience_years=8,
            license_number="LIC-CHAT-1",
            consultation_fee="500.00",
            clinic_address="Private clinic address",
            contact_number="9876543210",
        )

        suggestions = get_doctors_by_department("Cardiology")

        self.assertEqual(len(suggestions), 1)
        self.assertEqual(suggestions[0]["id"], str(doctor.id))
        self.assertNotIn("contact_number", suggestions[0])
        self.assertNotIn("clinic_address", suggestions[0])
        self.assertNotIn("profile_picture", suggestions[0])
