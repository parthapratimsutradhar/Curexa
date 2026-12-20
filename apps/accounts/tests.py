from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.test import override_settings

from apps.accounts.models import User
from apps.core.constants.default_values import Role


class GoogleLoginRoleTests(TestCase):
    def setUp(self):
        self.doctor = User.objects.create_user(
            email="google-doctor@example.test",
            first_name="Google",
            last_name="Doctor",
            password="Strong-test-password-2026",
            role=Role.DOCTOR.value,
        )

    @patch("apps.accounts.views.profile_view.id_token.verify_oauth2_token")
    def test_google_login_rejects_non_patient_account_with_guidance(
        self, verify_google_token
    ):
        verify_google_token.return_value = {
            "email": self.doctor.email,
            "email_verified": True,
            "name": self.doctor.get_full_name(),
        }

        response = self.client.post(
            reverse("auth-google"),
            {"credential": "verified-google-credential"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["detail"],
            "This Google account is not registered as a patient. "
            "Please use the sign-in page for your account type.",
        )


class DoctorLoginTests(TestCase):
    def setUp(self):
        self.doctor = User.objects.create_user(
            email="doctor@example.test",
            first_name="Test",
            last_name="Doctor",
            password="Strong-test-password-2026",
            role=Role.DOCTOR.value,
        )
        self.url = reverse("doctor_login")

    def test_doctor_can_sign_in_with_email(self):
        response = self.client.post(
            self.url,
            {
                "emailId": self.doctor.email,
                "password": "Strong-test-password-2026",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["redirect_url"],
            reverse("doctor_appointment_management"),
        )
        self.assertIn("access_token", response.cookies)
        self.assertEqual(
            str(self.client.session["_auth_user_id"]),
            str(self.doctor.pk),
        )

    def test_doctor_can_sign_in_with_public_id(self):
        response = self.client.post(
            self.url,
            {
                "emailId": self.doctor.public_id,
                "password": "Strong-test-password-2026",
            },
        )

        self.assertEqual(response.status_code, 200)

    def test_non_doctor_and_invalid_password_are_rejected(self):
        patient = User.objects.create_user(
            email="patient@example.test",
            first_name="Test",
            last_name="Patient",
            password="Strong-test-password-2026",
            role=Role.PATIENT.value,
        )

        for identifier, password in (
            (patient.email, "Strong-test-password-2026"),
            (self.doctor.email, "incorrect-password"),
        ):
            with self.subTest(identifier=identifier):
                response = self.client.post(
                    self.url,
                    {"emailId": identifier, "password": password},
                )
                self.assertEqual(response.status_code, 401)


class PersonalPageGuardTests(TestCase):
    def test_profile_requires_login_with_next(self):
        response = self.client.get(reverse("patient_profile"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/?next=/profile/", response.headers["Location"])

    def test_appointments_require_login_with_next(self):
        response = self.client.get(reverse("appointments"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/?next=/appointments/", response.headers["Location"])


class PatientResolveCookieTests(TestCase):
    def test_jwt_cookies_are_not_secure_only_on_http(self):
        response = self.client.post(
            reverse("patient-resolve"),
            {"email": "resolve-cookie@example.test"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.cookies["access_token"]["secure"])
        self.assertFalse(response.cookies["refresh_token"]["secure"])


class LoginPageGoogleConfigTests(TestCase):
    @override_settings(DEBUG=True, GOOGLE_CLIENT_ID="not-configured-for-localhost")
    def test_google_sign_in_is_not_loaded_in_debug_mode(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["GOOGLE_CLIENT_ID"], "")


class VerifyOtpPageTests(TestCase):
    def test_get_renders_verification_page_with_contact(self):
        response = self.client.get(
            reverse("verify_otp"),
            {"contact": "patient@example.test"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "patient@example.test")
        self.assertTemplateUsed(response, "auth/verify_otp.html")

    def test_post_rejects_missing_contact_or_code(self):
        response = self.client.post(reverse("verify_otp"), {"contact": ""})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["message"], "Missing fields")

    @patch("apps.accounts.views.auth_view.verify_otp_code", return_value=(True, None))
    def test_post_reports_valid_code(self, verify_otp_code):
        response = self.client.post(
            reverse("verify_otp"),
            {"contact": "patient@example.test", "otp": "123456"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "success")
        verify_otp_code.assert_called_once_with(
            "patient@example.test",
            "123456",
            purpose="login",
        )
