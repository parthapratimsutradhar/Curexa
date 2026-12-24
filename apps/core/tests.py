import json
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
        self.assertContains(response, "follow the dispatcher's instructions.")
        self.assertContains(response, "What to share when you call")
        self.assertContains(response, "Your location")
        self.assertContains(response, "Known health details")
        self.assertNotContains(response, "Quick guidance")
        self.assertNotContains(response, "data-first-aid")
        self.assertEqual(response.content.decode().count("dispatcher"), 1)
        self.assertNotContains(response, 'class="cx-emergency-fab"')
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

    def test_admin_session_alone_is_not_shown_as_patient_in_shared_navbar(self):
        admin = User.objects.create_user(
            email="navbar-admin@example.test",
            first_name="Admin",
            last_name="Account",
            password="Strong-test-password-2026",
            role=Role.ADMIN.value,
        )
        self.client.force_login(admin)

        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/login/"')
        self.assertNotContains(response, "Admin Account")

    def test_patient_cookie_keeps_patient_navbar_when_admin_session_exists(self):
        admin = User.objects.create_user(
            email="navbar-session-admin@example.test",
            first_name="Admin",
            last_name="Account",
            password="Strong-test-password-2026",
            role=Role.ADMIN.value,
        )
        self.client.force_login(admin)
        self.client.cookies["access_token"] = str(
            AccessToken.for_user(self.patient_user)
        )

        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tara")
        self.assertNotContains(response, "Admin Account")
        self.assertNotContains(response, 'href="/login/"')

    def test_doctor_account_does_not_receive_a_patient_medical_card(self):
        doctor = User.objects.create_user(
            email="emergency-doctor@example.test",
            first_name="Doctor",
            last_name="Account",
            password="Strong-test-password-2026",
            role=Role.DOCTOR.value,
        )
        self.client.cookies["doctor_access_token"] = str(
            AccessToken.for_user(doctor)
        )

        response = self.client.get(reverse("emergency_care"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Call 112")
        self.assertNotContains(response, "Tara Patel")
        self.assertNotContains(response, "Latex")
        self.assertContains(response, 'href="/login/"')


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
        self.assertContains(response, "This assistant can't diagnose or replace a clinician.")
        self.assertContains(response, "Try a starting point")
        self.assertContains(response, 'id="chatInput"')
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
        diagnose.assert_called_once_with("headache for one day", history=[])

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_chat_api_uses_history_and_specific_headache_details(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data=(
                '{"message":"my head hurt in middle part of it, it happens sometimes a month. '
                'moderate, eye pain to open", "history":["I have a headache"]}'
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply"]
        self.assertEqual(reply["rule_id"], "routine_headache_eye_discomfort")
        self.assertEqual(reply["severity"], "routine")
        self.assertIn("feels moderate", reply["advice"])
        self.assertIn("about monthly", reply["advice"])
        self.assertIn("opening your eyes causes pain", reply["advice"])
        self.assertTrue(any("vision" in question.lower() for question in reply["followup_questions"]))
        self.assertFalse(any("how severe" in question.lower() for question in reply["followup_questions"]))
        self.assertFalse(any("how often" in question.lower() for question in reply["followup_questions"]))

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_chat_api_does_not_repeat_headache_questions_the_user_answered(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data=json.dumps(
                {
                    "message": "same as last time",
                    "history": [
                        "I have a headache",
                        "My head hurt in the middle, about once a month, moderate, and eye pain to open",
                        "No vision changes or red eye. Bright light does not worsen it. It lasts two hours and is not getting worse.",
                    ],
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply"]
        self.assertEqual(reply["rule_id"], "routine_headache_eye_discomfort")
        self.assertEqual(reply["followup_questions"], [])

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_chat_api_recognizes_colloquial_head_and_eye_pain(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data=json.dumps({"message": "My head hurts and my eyes hurt to open"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["reply"]["rule_id"],
            "routine_headache_eye_discomfort",
        )

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_headache_red_flags_override_routine_eye_guidance(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data=json.dumps(
                {
                    "message": "I have a sudden severe headache with vision loss and eye pain",
                    "history": ["I have a headache"],
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply"]
        self.assertEqual(reply["rule_id"], "emergency_severe_headache_neuro")
        self.assertEqual(reply["severity"], "emergency")

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_red_eye_language_gets_specific_routine_guidance(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data=json.dumps({"message": "I have redness in my eye"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply"]
        self.assertEqual(reply["rule_id"], "routine_conjunctivitis_like")
        self.assertEqual(reply["severity"], "routine")
        self.assertEqual(reply["condition"], "Eye irritation or redness (cause unclear)")

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_red_eye_followups_advance_when_duration_and_pain_are_reported(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data=json.dumps(
                {
                    "message": "It has been 3 days, mild, no significant pain",
                    "history": ["I have redness in my eye"],
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply"]
        self.assertEqual(reply["rule_id"], "routine_conjunctivitis_like")
        self.assertIn("3 days", reply["advice"])
        self.assertIn("mild", reply["advice"])
        self.assertFalse(
            any("significant eye pain" in question.lower() for question in reply["followup_questions"])
        )

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_red_eye_with_blurred_vision_escalates_and_acknowledges_reported_details(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data=json.dumps(
                {
                    "message": "yes light vision is somewhat blur now no no discarge only right eye",
                    "history": [
                        "i have redness in my eye",
                        "redness in the eye and eye strain, 3 day's mild no",
                    ],
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply"]
        self.assertEqual(reply["rule_id"], "urgent_red_eye_warning_signs")
        self.assertEqual(reply["severity"], "urgent")
        self.assertIn("right eye", reply["advice"])
        self.assertIn("3 days", reply["advice"])
        self.assertIn("blurred vision", reply["advice"])
        self.assertIn("no discharge", reply["advice"])
        self.assertIn("same-day assessment", reply["advice"])
        self.assertEqual(reply["followup_questions"], [])

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_red_eye_with_vision_loss_is_emergency(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data=json.dumps(
                {
                    "message": "My eye is red and I suddenly can't see",
                    "history": ["redness in the eye and eye strain, 3 day's mild no"],
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply"]
        self.assertEqual(reply["rule_id"], "emergency_red_eye_vision_loss")
        self.assertEqual(reply["severity"], "emergency")

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_negated_eye_warning_signs_remain_routine(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data=json.dumps(
                {
                    "message": "No blurred vision, no light sensitivity, only mild redness",
                    "history": ["I have redness in my eye"],
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reply"]["severity"], "routine")

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_single_headache_uses_specific_questions_instead_of_generic_fallback(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data='{"message":"I have a headache"}',
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply"]
        self.assertEqual(reply["rule_id"], "routine_headache_unspecified")
        self.assertEqual(reply["severity"], "routine")
        self.assertNotEqual(reply["condition"], "Symptoms need more details")
        self.assertTrue(any("worst headache" in question.lower() for question in reply["followup_questions"]))

    def test_chat_api_rejects_bad_json_and_invalid_message_shapes(self):
        for body in ("{", "[]", "{}", '{"message":"   "}', '{"message":42}'):
            with self.subTest(body=body):
                response = self.client.post(
                    reverse("chat_api"),
                    data=body,
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)

    def test_chat_api_rejects_invalid_history(self):
        invalid_histories = ("previous message", [42], ["x"] * 7)

        for history in invalid_histories:
            with self.subTest(history=history):
                response = self.client.post(
                    reverse("chat_api"),
                    data=json.dumps({"message": "headache", "history": history}),
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_chat_api_recognizes_plain_language_urinary_symptom(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data=json.dumps({"message": "It burns when I urinate"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply"]
        self.assertEqual(reply["rule_id"], "urgent_uti_like")
        self.assertEqual(reply["severity"], "urgent")

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_allergy_match_outweighs_itchy_eye_only_match(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data=json.dumps({"message": "I keep sneezing with itchy eyes and a runny nose"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply"]
        self.assertEqual(reply["rule_id"], "routine_allergic_rhinitis")
        self.assertEqual(reply["severity"], "self_care")

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_back_neurologic_red_flags_are_not_mislabeled_as_stroke(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data=json.dumps(
                {"message": "I have back pain with numbness in the groin and leg weakness"}
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply"]
        self.assertEqual(reply["rule_id"], "urgent_back_red_flags")
        self.assertEqual(reply["severity"], "urgent")

    @patch("apps.core.chatbot.chatbot_service.get_doctors_by_department", return_value=[])
    def test_classic_stroke_signs_still_escalate_as_emergency(self, _doctors):
        response = self.client.post(
            reverse("chat_api"),
            data=json.dumps({"message": "My face is drooping and my speech is slurred"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply"]
        self.assertEqual(reply["rule_id"], "emergency_stroke_possible")
        self.assertEqual(reply["severity"], "emergency")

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
