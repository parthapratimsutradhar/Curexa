import uuid
from io import BytesIO
from unittest.mock import patch
from google.auth.exceptions import TransportError

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from django.test import override_settings
from PIL import Image

from apps.accounts.models import PatientProfile, User
from apps.accounts.patient_login_proof import (
    PATIENT_LOGIN_SESSION_KEY,
    sign_patient_login_proof,
)
from apps.core.constants.default_values import Role
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken


@override_settings(DEBUG=True, GOOGLE_CLIENT_ID="test-google-client-id")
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

    @patch("apps.accounts.views.profile_view.id_token.verify_oauth2_token")
    def test_google_login_creates_patient_and_sets_secure_cookies(
        self, verify_google_token
    ):
        verify_google_token.return_value = {
            "email": "new-patient@example.test",
            "email_verified": True,
            "name": "New Patient",
            "picture": "https://example.test/avatar.png",
        }

        for is_secure in (False, True):
            with self.subTest(is_secure=is_secure):
                response = self.client.post(
                    reverse("auth-google"),
                    {"credential": " verified-google-credential "},
                    content_type="application/json",
                    secure=is_secure,
                )

                self.assertEqual(response.status_code, 200)
                user = User.objects.get(email="new-patient@example.test")
                self.assertEqual(user.role, Role.PATIENT.value)
                self.assertFalse(user.has_usable_password())
                self.assertTrue(
                    PatientProfile.objects.filter(patient=user).exists()
                )
                for name in ("access_token", "refresh_token"):
                    cookie = response.cookies[name]
                    self.assertEqual(bool(cookie["secure"]), is_secure)
                    self.assertTrue(cookie["httponly"])
                    self.assertEqual(cookie["samesite"], "Lax")

        self.assertEqual(verify_google_token.call_count, 2)
        self.assertEqual(
            verify_google_token.call_args.args[0],
            "verified-google-credential",
        )
        self.assertEqual(
            verify_google_token.call_args.args[2],
            "test-google-client-id",
        )

    @override_settings(DEBUG=False)
    @patch("apps.accounts.views.profile_view.id_token.verify_oauth2_token")
    def test_google_login_cookies_are_secure_in_production(
        self, verify_google_token
    ):
        verify_google_token.return_value = {
            "email": "secure-patient@example.test",
            "email_verified": True,
            "name": "Secure Patient",
        }

        response = self.client.post(
            reverse("auth-google"),
            {"credential": "verified-google-credential"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.cookies["access_token"]["secure"])
        self.assertTrue(response.cookies["refresh_token"]["secure"])

    @patch(
        "apps.accounts.views.profile_view.id_token.verify_oauth2_token",
        side_effect=ValueError("invalid token"),
    )
    def test_google_login_rejects_invalid_token(self, verify_google_token):
        response = self.client.post(
            reverse("auth-google"),
            {"credential": "invalid-token"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"], "Invalid Google token")
        verify_google_token.assert_called_once()

    @patch(
        "apps.accounts.views.profile_view.id_token.verify_oauth2_token",
        side_effect=TransportError("Google is unreachable"),
    )
    def test_google_login_reports_verification_service_unavailable(
        self, verify_google_token
    ):
        response = self.client.post(
            reverse("auth-google"),
            {"credential": "verified-google-credential"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 503)
        self.assertIn("temporarily unavailable", response.json()["detail"])
        verify_google_token.assert_called_once()

    @override_settings(GOOGLE_CLIENT_ID="")
    @patch("apps.accounts.views.profile_view.id_token.verify_oauth2_token")
    def test_google_login_fails_clearly_without_client_configuration(
        self, verify_google_token
    ):
        response = self.client.post(
            reverse("auth-google"),
            {"credential": "verified-google-credential"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["detail"],
            "Google sign-in is not configured.",
        )
        verify_google_token.assert_not_called()

    @patch("apps.accounts.views.profile_view.id_token.verify_oauth2_token")
    def test_google_login_requires_verified_email_and_email_claim(
        self, verify_google_token
    ):
        verify_google_token.return_value = {
            "email": "unverified@example.test",
            "email_verified": False,
        }
        unverified = self.client.post(
            reverse("auth-google"),
            {"credential": "verified-google-credential"},
            content_type="application/json",
        )
        self.assertEqual(unverified.status_code, 400)

        verify_google_token.return_value = {"email_verified": True}
        missing_email = self.client.post(
            reverse("auth-google"),
            {"credential": "verified-google-credential"},
            content_type="application/json",
        )
        self.assertEqual(missing_email.status_code, 400)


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
        self.assertIn("doctor_access_token", response.cookies)
        self.assertIn("doctor_refresh_token", response.cookies)
        self.assertNotIn("access_token", response.cookies)
        self.assertNotIn("refresh_token", response.cookies)
        for cookie_name in ("doctor_access_token", "doctor_refresh_token"):
            cookie = response.cookies[cookie_name]
            self.assertTrue(cookie["httponly"])
            self.assertEqual(cookie["samesite"], "Lax")
            self.assertEqual(cookie["path"], "/")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_doctor_tokens_use_a_24_hour_sliding_refresh_window(self):
        response = self.client.post(
            self.url,
            {
                "emailId": self.doctor.email,
                "password": "Strong-test-password-2026",
            },
        )

        self.assertEqual(response.status_code, 200)
        refresh_cookie = response.cookies["doctor_refresh_token"]
        refresh = RefreshToken(refresh_cookie.value)
        self.assertEqual(refresh["exp"] - refresh["iat"], 24 * 60 * 60)
        self.assertEqual(int(refresh_cookie["max-age"]), 24 * 60 * 60)

        self.client.cookies["doctor_refresh_token"] = refresh_cookie.value
        refresh_response = self.client.post(
            reverse("doctor_token_refresh"),
            data="{}",
            content_type="application/json",
        )

        self.assertEqual(refresh_response.status_code, 200)
        rotated_cookie = refresh_response.cookies["doctor_refresh_token"]
        rotated_refresh = RefreshToken(rotated_cookie.value)
        self.assertEqual(
            rotated_refresh["exp"] - rotated_refresh["iat"],
            24 * 60 * 60,
        )
        self.assertEqual(int(rotated_cookie["max-age"]), 24 * 60 * 60)

    def test_doctor_login_explains_session_expiry_without_fake_remember_checkbox(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "24 hours of inactivity")
        self.assertNotContains(response, "Remember me")

    def test_doctor_login_rejects_external_next_redirect(self):
        response = self.client.get(self.url, {"next": "//example.com"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["redirect_url"],
            reverse("doctor_appointment_management"),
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
        self.assertIn("doctor_access_token", response.cookies)
        self.assertIn("doctor_refresh_token", response.cookies)

    def test_doctor_login_preserves_patient_cookies_and_admin_session(self):
        admin = User.objects.create_user(
            email="doctor-login-admin@example.test",
            password="Strong-test-password-2026",
            role=Role.ADMIN.value,
        )
        self.client.force_login(admin)
        patient = User.objects.create_user(
            email="doctor-login-patient@example.test",
            password="Strong-test-password-2026",
            role=Role.PATIENT.value,
        )
        patient_refresh = RefreshToken.for_user(patient)
        patient_access = str(patient_refresh.access_token)
        self.client.cookies["access_token"] = patient_access
        self.client.cookies["refresh_token"] = str(patient_refresh)

        response = self.client.post(
            self.url,
            {
                "emailId": self.doctor.email,
                "password": "Strong-test-password-2026",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            str(self.client.session["_auth_user_id"]), str(admin.pk)
        )
        self.assertEqual(
            self.client.cookies["access_token"].value,
            patient_access,
        )
        self.assertEqual(
            self.client.cookies["refresh_token"].value, str(patient_refresh)
        )
        self.assertIn("doctor_access_token", response.cookies)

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

    def test_edit_profile_requires_login_with_next(self):
        response = self.client.get(reverse("profile_edit"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/?next=/profile/edit/", response.headers["Location"])

    def test_appointments_require_login_with_next(self):
        response = self.client.get(reverse("appointments"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/?next=/appointments/", response.headers["Location"])


class PatientProfilePageTests(TestCase):
    def setUp(self):
        self.patient_user = User.objects.create_user(
            email="profile-page@example.test",
            first_name="Asha",
            middle_name="Devi",
            last_name="Rao",
            password="Strong-test-password-2026",
        )
        self.patient = PatientProfile.objects.create(
            patient=self.patient_user,
            blood_group="O+",
            allergies="Pollen",
            chronic_conditions="Asthma",
            medications="Inhaler as prescribed",
            emergency_contacts="Mira Rao: 9876543210",
            phone_number="9876543210",
            street="Lake Road",
            city="Pune",
            state="Maharashtra",
            pin_code="411001",
            country="India",
        )
        self.client.cookies["access_token"] = str(AccessToken.for_user(self.patient_user))

    def test_profile_shows_the_authenticated_patient_data_not_demo_details(self):
        response = self.client.get(reverse("patient_profile"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Asha Devi Rao")
        self.assertContains(response, "profile-page@example.test")
        self.assertContains(response, "Pollen")
        self.assertContains(response, "Mira Rao: 9876543210")
        self.assertNotContains(response, "John Smith")
        self.assertNotContains(response, "Lisinopril")

    def test_profile_and_edit_page_use_default_photo_when_none_is_saved(self):
        for url_name in ("patient_profile", "profile_edit"):
            with self.subTest(page=url_name):
                response = self.client.get(reverse(url_name))

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "/static/images/default_pic.jpg")
                self.assertContains(response, 'alt="Default profile photo"')

    def test_profile_displays_existing_cloudinary_picture_url(self):
        picture_url = (
            "https://res.cloudinary.com/curexa/image/upload/"
            "v1/patients/profile-picture.jpg"
        )
        self.patient.profile_picture = picture_url
        self.patient.save(update_fields=["profile_picture"])

        response = self.client.get(reverse("patient_profile"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, picture_url)
        self.assertContains(response, 'class="cx-profile-avatar"')

    def test_profile_displays_only_the_patient_identified_by_the_token(self):
        other_user = User.objects.create_user(
            email="other-profile@example.test",
            first_name="Nila",
            last_name="Shah",
            password="Strong-test-password-2026",
        )
        PatientProfile.objects.create(
            patient=other_user,
            blood_group="A+",
            allergies="No known allergies",
        )
        self.client.cookies["access_token"] = str(AccessToken.for_user(other_user))

        response = self.client.get(reverse("patient_profile"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Nila Shah")
        self.assertContains(response, "No known allergies")
        self.assertNotContains(response, "Asha Devi Rao")
        self.assertNotContains(response, "Pollen")

    def test_edit_profile_persists_validated_patient_and_medical_fields(self):
        response = self.client.post(
            reverse("profile_edit"),
            {
                "first_name": "Asha",
                "middle_name": "Devi",
                "last_name": "Rao",
                "dob": "1992-06-02",
                "gender": "2",
                "blood_group": "A+",
                "phone_number": "9876543210",
                "allergies": "Pollen, dust",
                "chronic_conditions": "Asthma",
                "medications": "Inhaler as prescribed",
                "emergency_contacts": "Mira Rao: 9876543210",
                "height_cm": "160",
                "weight_kg": "58",
                "street": "New Lake Road",
                "city": "Pune",
                "state": "Maharashtra",
                "pin_code": "411001",
                "country": "India",
            },
        )

        self.assertRedirects(response, reverse("patient_profile"))
        self.patient.refresh_from_db()
        self.patient_user.refresh_from_db()
        self.assertEqual(self.patient_user.get_full_name(), "Asha Devi Rao")
        self.assertEqual(self.patient.blood_group, "A+")
        self.assertEqual(self.patient.allergies, "Pollen, dust")
        self.assertEqual(self.patient.height_cm, 160)
        self.assertEqual(self.patient.weight_kg, 58)
        self.assertEqual(self.patient.street, "New Lake Road")

    @patch("apps.accounts.forms.cloudinary_upload_files")
    def test_profile_photo_upload_is_saved_with_cloudinary_url(self, upload_photo):
        image_buffer = BytesIO()
        Image.new("RGB", (1, 1), color=(15, 98, 117)).save(image_buffer, format="PNG")
        image = SimpleUploadedFile(
            "profile-photo.png",
            image_buffer.getvalue(),
            content_type="image/png",
        )
        picture_url = (
            "https://res.cloudinary.com/curexa/image/upload/"
            "v1/patients/profile_pictures/"
            f"profile-photo-{'x' * 100}.png"
        )
        self.assertGreater(len(picture_url), 100)
        upload_photo.return_value = [picture_url]

        response = self.client.post(
            reverse("profile_edit"),
            {
                "first_name": "Asha",
                "middle_name": "Devi",
                "last_name": "Rao",
                "profile_picture": image,
            },
        )

        self.assertRedirects(response, reverse("patient_profile"))
        upload_photo.assert_called_once()
        self.assertEqual(
            upload_photo.call_args.kwargs["folder_name"],
            "patients/profile_pictures",
        )
        self.assertEqual(upload_photo.call_args.args[0][0].name, "profile-photo.png")
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.profile_picture.name, picture_url)

    def test_profile_photo_can_be_removed(self):
        picture_url = (
            "https://res.cloudinary.com/curexa/image/upload/"
            "v1/patients/profile_pictures/profile-to-remove.jpg"
        )
        self.patient.profile_picture = picture_url
        self.patient.save(update_fields=["profile_picture"])

        edit_response = self.client.get(reverse("profile_edit"))
        self.assertContains(edit_response, 'id="removeProfilePhoto"')

        response = self.client.post(
            reverse("profile_edit"),
            {
                "first_name": "Asha",
                "middle_name": "Devi",
                "last_name": "Rao",
                "remove_profile_picture": "true",
            },
        )

        self.assertRedirects(response, reverse("patient_profile"))
        self.patient.refresh_from_db()
        self.assertFalse(self.patient.profile_picture)
        self.assertEqual(self.patient.profile_picture_url, "")

        profile_response = self.client.get(reverse("patient_profile"))
        self.assertContains(profile_response, "/static/images/default_pic.jpg")

    def test_invalid_future_dob_does_not_partially_update_profile(self):
        response = self.client.post(
            reverse("profile_edit"),
            {
                "first_name": "Changed",
                "middle_name": "",
                "last_name": "Name",
                "dob": "2099-01-01",
                "gender": "",
                "blood_group": "",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Date of birth cannot be in the future.", status_code=400)
        self.patient_user.refresh_from_db()
        self.patient.refresh_from_db()
        self.assertEqual(self.patient_user.first_name, "Asha")
        self.assertEqual(self.patient.blood_group, "O+")


class PatientResolveCookieTests(TestCase):
    def test_patient_resolve_rejects_unverified_email(self):
        response = self.client.post(
            reverse("patient-resolve"),
            {"email": "unverified@example.test"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertNotIn("access_token", response.cookies)
        self.assertFalse(User.objects.filter(email="unverified@example.test").exists())

    @patch(
        "apps.accounts.views.auth_view.verify_otp_code",
        return_value=(True, None),
    )
    @override_settings(DEBUG=True)
    def test_successful_otp_verification_allows_patient_token_issuance(
        self, verify_otp_code
    ):
        verify_response = self.client.post(
            reverse("verify_otp"),
            {"contact": "resolve-cookie@example.test", "otp": "123456"},
        )
        self.assertEqual(verify_response.status_code, 200)

        response = self.client.post(
            reverse("patient-resolve"),
            {"email": "resolve-cookie@example.test"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.cookies["access_token"]["secure"])
        self.assertFalse(response.cookies["refresh_token"]["secure"])
        verify_otp_code.assert_called_once_with(
            "resolve-cookie@example.test", "123456", purpose="login"
        )

        repeated_response = self.client.post(
            reverse("patient-resolve"),
            {"email": "resolve-cookie@example.test"},
            content_type="application/json",
        )
        self.assertEqual(repeated_response.status_code, 403)

    def test_patient_resolve_cannot_issue_tokens_for_staff_accounts(self):
        doctor = User.objects.create_user(
            email="resolve-doctor@example.test",
            password="Strong-test-password-2026",
            role=Role.DOCTOR.value,
        )
        session = self.client.session
        session[PATIENT_LOGIN_SESSION_KEY] = sign_patient_login_proof(doctor.email)
        session.save()

        response = self.client.post(
            reverse("patient-resolve"),
            {"email": doctor.email},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertNotIn("access_token", response.cookies)

    @override_settings(DEBUG=True)
    def test_debug_mode_does_not_allow_non_superuser_admin_user_creation(self):
        patient = User.objects.create_user(
            email="admin-api-patient@example.test",
            password="Strong-test-password-2026",
        )
        anonymous_response = self.client.get(reverse("admin-users-list"))
        self.assertEqual(anonymous_response.status_code, 403)

        self.client.cookies["access_token"] = str(AccessToken.for_user(patient))

        response = self.client.post(
            reverse("admin-users-list"),
            {
                "email": "attacker-created-admin@example.test",
                "password": "Strong-test-password-2026",
                "role": Role.ADMIN.value,
            },
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            User.objects.filter(email="attacker-created-admin@example.test").exists()
        )


class CookieAuthenticationSecurityTests(TestCase):
    def setUp(self):
        self.patient = User.objects.create_user(
            email="csrf-patient@example.test",
            password="Strong-test-password-2026",
        )

    def test_cookie_jwt_api_rejects_cross_origin_state_change(self):
        client = Client(enforce_csrf_checks=True)
        client.get(reverse("login"))
        csrf_token = client.cookies["csrftoken"].value
        client.cookies["access_token"] = str(AccessToken.for_user(self.patient))

        response = client.post(
            reverse("api-appointment-cancel", kwargs={"pk": uuid.uuid4()}),
            data="{}",
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_ORIGIN="http://attacker.testserver",
        )

        self.assertEqual(response.status_code, 403)

    def test_refresh_endpoint_reads_and_rotates_refresh_cookie(self):
        client = Client()
        refresh_token = RefreshToken.for_user(self.patient)
        client.cookies["refresh_token"] = str(refresh_token)

        response = client.post(
            reverse("token_refresh"),
            data="{}",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("access_token", response.cookies)
        self.assertIn("refresh_token", response.cookies)
        self.assertTrue(response.cookies["access_token"]["httponly"])
        self.assertTrue(response.cookies["refresh_token"]["httponly"])
        self.assertNotEqual(
            response.cookies["refresh_token"].value, str(refresh_token)
        )
        self.assertEqual(response.json(), {"detail": "Token refreshed."})

    def test_refresh_endpoint_rejects_request_without_csrf_proof(self):
        client = Client(enforce_csrf_checks=True)
        client.cookies["refresh_token"] = str(RefreshToken.for_user(self.patient))

        response = client.post(
            reverse("token_refresh"),
            data="{}",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)


class LoginPageGoogleConfigTests(TestCase):
    @override_settings(DEBUG=True, GOOGLE_CLIENT_ID="local-client-id")
    def test_google_sdk_is_available_in_debug_mode_when_client_is_configured(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["GOOGLE_CLIENT_ID"], "local-client-id")
        self.assertContains(response, "https://accounts.google.com/gsi/client")
        self.assertContains(response, "js/enduser/google_signin.js")
        self.assertContains(response, 'data-google-one-tap="true"')

    @override_settings(DEBUG=True, GOOGLE_CLIENT_ID="")
    def test_google_sdk_is_not_loaded_without_client_configuration(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["GOOGLE_CLIENT_ID"], "")
        self.assertNotContains(response, "https://accounts.google.com/gsi/client")
        self.assertNotContains(response, 'id="googleSignInSection"')
        self.assertNotContains(response, "js/enduser/google_signin.js")


class HomeGoogleSignInTests(TestCase):
    @override_settings(GOOGLE_CLIENT_ID="home-client-id")
    def test_home_offers_google_sign_in_and_one_tap_when_configured(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-google-client-id="home-client-id"')
        self.assertContains(response, 'id="googleBtnContainer"')
        self.assertContains(response, "https://accounts.google.com/gsi/client")
        self.assertContains(response, "js/enduser/google_signin.js")

    @override_settings(GOOGLE_CLIENT_ID="")
    def test_home_does_not_render_google_sign_in_without_configuration(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="googleBtnContainer"')
        self.assertNotContains(response, "https://accounts.google.com/gsi/client")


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
