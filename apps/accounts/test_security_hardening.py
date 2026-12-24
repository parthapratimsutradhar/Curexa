from threading import Barrier
from unittest.mock import patch

from django.conf import settings
from django.core import signing
from django.db import OperationalError, connections
from django.test import TestCase, TransactionTestCase, Client
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework import serializers
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.accounts.patient_login_proof import (
    PATIENT_LOGIN_SESSION_KEY,
    PATIENT_LOGIN_PROOF_PURPOSE,
    PATIENT_LOGIN_PROOF_SALT,
    consume_patient_login_proof,
    sign_patient_login_proof,
)
from apps.core.constants.default_values import Role
from apps.core.utilities.otp_service import verify_otp_code
from django.core.cache import cache
from apps.doctors.models.doctorprofile_model import DoctorProfile
from apps.docbook.models.availability_model import Availability
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from concurrent.futures import ThreadPoolExecutor
from apps.accounts.serializers.patient_serializer import PatientResolveSerializer


class AdminUserPasswordUpdateTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            email="security-superuser@example.test",
            password="Initial-superuser-password",
        )
        self.target = User.objects.create_user(
            email="security-target@example.test",
            password="Initial-target-password",
            role=Role.ADMIN.value,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.superuser)

    def test_patch_password_is_hashed_and_authenticatable(self):
        response = self.client.patch(
            reverse("admin-users-detail", kwargs={"pk": self.target.pk}),
            {"password": "Replacement-target-password"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.target.refresh_from_db()
        self.assertTrue(self.target.check_password("Replacement-target-password"))
        self.assertFalse(self.target.password.startswith("Replacement-target-password"))

    def test_patch_cannot_assign_superuser_role(self):
        response = self.client.patch(
            reverse("admin-users-detail", kwargs={"pk": self.target.pk}),
            {"role": Role.SUPERUSER.value},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.target.refresh_from_db()
        self.assertNotEqual(self.target.role, Role.SUPERUSER.value)


class AdminPanelAuthorizationTests(TestCase):
    def setUp(self):
        self.patient = User.objects.create_user(
            email="security-patient@example.test",
            password="Patient-password",
            role=Role.PATIENT.value,
        )
        self.admin = User.objects.create_user(
            email="security-admin@example.test",
            password="Admin-password",
            role=Role.ADMIN.value,
        )
        self.admin.is_staff = True
        self.admin.save(update_fields=["is_staff"])

    def test_patient_cannot_access_patient_admin_route(self):
        self.client.force_login(self.patient)
        response = self.client.get(reverse("patient_list"))
        self.assertEqual(response.status_code, 403)

    def test_admin_can_access_patient_admin_route(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("patient_list"))
        self.assertEqual(response.status_code, 200)

    def test_patient_cannot_access_catalog_or_inventory_routes(self):
        self.client.force_login(self.patient)
        for route_name in ("category_list", "medicine_list", "inventory_list"):
            response = self.client.get(reverse(route_name))
            self.assertEqual(response.status_code, 403)


class AuthenticationRoleIsolationTests(TestCase):
    def setUp(self):
        self.patient = User.objects.create_user(
            email="role-patient@example.test",
            first_name="Pat",
            password="Patient-password",
            role=Role.PATIENT.value,
        )
        self.doctor = User.objects.create_user(
            email="role-doctor@example.test",
            first_name="Doc",
            password="Doctor-password",
            role=Role.DOCTOR.value,
        )
        self.admin = User.objects.create_user(
            email="role-admin@example.test",
            first_name="Admin",
            password="Admin-password",
            role=Role.ADMIN.value,
        )

    def test_public_navbar_shows_patient_menu_only_for_patient_jwt(self):
        for user in (None, self.admin, self.doctor):
            with self.subTest(user=user):
                client = Client()
                if user:
                    client.force_login(user)

                response = client.get(reverse("home"))

                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'id="enduserAccountMenuToggle"')
                self.assertContains(response, f'href="{reverse("login")}"')

        patient_client = Client()
        patient_client.cookies["access_token"] = str(AccessToken.for_user(self.patient))
        response = patient_client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="enduserAccountMenuToggle"')
        self.assertContains(response, "Welcome, Pat")

        mixed_client = Client()
        mixed_client.force_login(self.admin)
        mixed_client.cookies["access_token"] = str(AccessToken.for_user(self.patient))
        response = mixed_client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="enduserAccountMenuToggle"')
        self.assertContains(response, "Welcome, Pat")

    def test_non_patient_jwts_are_denied_patient_pages_and_apis(self):
        for user in (self.admin, self.doctor):
            with self.subTest(role=user.role):
                client = Client()
                client.cookies["access_token"] = str(AccessToken.for_user(user))
                page_response = client.get(reverse("patient_profile"))
                self.assertEqual(page_response.status_code, 403)

                api_client = APIClient()
                api_client.cookies["access_token"] = str(AccessToken.for_user(user))
                api_response = api_client.get(reverse("api-patient-doctors"))
                self.assertEqual(api_response.status_code, 403)

    def test_admin_session_alone_does_not_authenticate_patient_api(self):
        client = APIClient()
        client.force_login(self.admin)

        response = client.get(reverse("api-patient-doctors"))

        self.assertIn(response.status_code, (401, 403))

    def test_patient_jwt_can_access_patient_api(self):
        client = APIClient()
        client.cookies["access_token"] = str(AccessToken.for_user(self.patient))

        response = client.get(reverse("api-patient-doctors"))

        self.assertEqual(response.status_code, 200)


class OTPConcurrencyHardeningTests(TestCase):
    def tearDown(self):
        cache.clear()

    def test_only_one_concurrent_verification_claim_can_succeed(self):
        contact = "otp-race@example.test"
        cache.set("otp:otp-race@example.test:login", "123456", timeout=300)

        def verify():
            try:
                return verify_otp_code(contact, "123456", purpose="login")
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(lambda _: verify(), range(8)))

        self.assertEqual(sum(result[0] for result in results), 1)


class CookieDeletionAssertionsMixin:
    def assert_cookies_deleted(self, response, cookie_names):
        for cookie_name in cookie_names:
            self.assertIn(cookie_name, response.cookies)
            cookie = response.cookies[cookie_name]
            self.assertEqual(cookie["max-age"], 0)
            self.assertEqual(cookie["path"], "/")
            self.assertTrue(cookie["httponly"])
            self.assertEqual(cookie["samesite"], "Lax")


class CookieLogoutTests(CookieDeletionAssertionsMixin, TestCase):
    def setUp(self):
        self.patient = User.objects.create_user(
            email="security-logout@example.test",
            password="Logout-password",
            role=Role.PATIENT.value,
        )
        self.admin = User.objects.create_user(
            email="security-logout-admin@example.test",
            password="Logout-admin-password",
            role=Role.ADMIN.value,
        )
        self.doctor = User.objects.create_user(
            email="security-logout-doctor@example.test",
            password="Logout-doctor-password",
            role=Role.DOCTOR.value,
        )

    def test_anonymous_api_logout_clears_jwt_cookies(self):
        client = Client()
        response = client.post(reverse("auth-logout"), {})
        self.assertEqual(response.status_code, 200)
        self.assert_cookies_deleted(response, ("access_token", "refresh_token"))

    def test_patient_jwt_logout_preserves_admin_session_and_doctor_credentials(self):
        client = Client()
        client.force_login(self.admin)
        refresh = RefreshToken.for_user(self.patient)
        client.cookies["access_token"] = str(refresh.access_token)
        client.cookies["refresh_token"] = str(refresh)
        client.cookies["doctor_access_token"] = "doctor-access"
        client.cookies["doctor_refresh_token"] = "doctor-refresh"

        response = client.post(reverse("auth-logout"), {})

        self.assertEqual(response.status_code, 200)
        self.assert_cookies_deleted(response, ("access_token", "refresh_token"))
        self.assertEqual(str(client.session["_auth_user_id"]), str(self.admin.pk))
        self.assertNotIn("doctor_access_token", response.cookies)
        self.assertNotIn("doctor_refresh_token", response.cookies)
        with self.assertRaises(TokenError):
            TokenRefreshSerializer(data={"refresh": str(refresh)}).is_valid()

    def test_admin_logout_invalidates_only_admin_session(self):
        client = Client()
        client.force_login(self.admin)
        client.cookies["access_token"] = "patient-access"
        client.cookies["refresh_token"] = "patient-refresh"
        client.cookies["doctor_access_token"] = "doctor-access"
        client.cookies["doctor_refresh_token"] = "doctor-refresh"

        response = client.post(reverse("admin_logout"), {})

        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", client.session)
        self.assertNotIn("access_token", response.cookies)
        self.assertNotIn("refresh_token", response.cookies)
        self.assertNotIn("doctor_access_token", response.cookies)
        self.assertNotIn("doctor_refresh_token", response.cookies)

    def test_doctor_logout_revokes_doctor_refresh_and_preserves_other_roles(self):
        client = Client()
        client.force_login(self.admin)
        refresh = RefreshToken.for_user(self.doctor)
        client.cookies["access_token"] = "patient-access"
        client.cookies["refresh_token"] = "patient-refresh"
        client.cookies["doctor_access_token"] = str(refresh.access_token)
        client.cookies["doctor_refresh_token"] = str(refresh)

        response = client.post(reverse("doctor_logout"), {})

        self.assertEqual(response.status_code, 302)
        self.assert_cookies_deleted(
            response, ("doctor_access_token", "doctor_refresh_token")
        )
        self.assertEqual(str(client.session["_auth_user_id"]), str(self.admin.pk))
        self.assertNotIn("access_token", response.cookies)
        self.assertNotIn("refresh_token", response.cookies)
        with self.assertRaises(TokenError):
            TokenRefreshSerializer(data={"refresh": str(refresh)}).is_valid()

    def test_api_logout_remains_csrf_protected(self):
        client = Client(enforce_csrf_checks=True)

        response = client.post(reverse("auth-logout"), {})

        self.assertEqual(response.status_code, 403)

    def test_html_logout_get_is_not_state_changing(self):
        client = Client()
        client.force_login(self.patient)
        response = client.get(reverse("logout"))
        self.assertEqual(response.status_code, 405)


class GoogleLoginCSRFTests(TestCase):
    def test_google_login_rejects_request_without_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(
            reverse("auth-google"),
            {"credential": "dummy-google-credential"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

    def test_inactive_patient_cannot_be_resolved_as_new_patient_token_subject(self):
        inactive = User.objects.create_user(
            email="security-inactive@example.test",
            password="Inactive-password",
            role=Role.PATIENT.value,
        )
        inactive.is_active = False
        inactive.save(update_fields=["is_active"])

        serializer = PatientResolveSerializer(data={"email": inactive.email})
        self.assertTrue(serializer.is_valid())
        with self.assertRaises(serializers.ValidationError):
            serializer.save()


class DoctorAvailabilityOwnershipTests(TestCase):
    def setUp(self):
        self.doctor_a = User.objects.create_user(
            email="security-doctor-a@example.test",
            password="Doctor-a-password",
            role=Role.DOCTOR.value,
        )
        self.doctor_b = User.objects.create_user(
            email="security-doctor-b@example.test",
            password="Doctor-b-password",
            role=Role.DOCTOR.value,
        )
        self.profile_a = DoctorProfile.objects.create(
            doctor=self.doctor_a,
            experience_years=5,
            license_number="DOCTOR-A-LICENSE",
        )
        self.profile_b = DoctorProfile.objects.create(
            doctor=self.doctor_b,
            experience_years=5,
            license_number="DOCTOR-B-LICENSE",
        )
        self.client = APIClient()
        self.client.force_authenticate(self.doctor_a)

    def test_doctor_cannot_create_availability_for_another_profile(self):
        response = self.client.post(
            reverse("admin-availability-create"),
            {
                "doctor": str(self.profile_b.pk),
                "date": "2027-01-01",
                "start_time": "09:00:00",
                "end_time": "10:00:00",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            Availability.objects.filter(doctor=self.profile_b).exists()
        )


class StaffLogoutRevocationTests(CookieDeletionAssertionsMixin, TestCase):
    def setUp(self):
        self.doctor = User.objects.create_user(
            email="security-doctor-logout@example.test",
            password="Doctor-logout-password",
            role=Role.DOCTOR.value,
        )
        self.admin = User.objects.create_user(
            email="security-admin-logout@example.test",
            password="Admin-logout-password",
            role=Role.ADMIN.value,
        )

    def test_doctor_logout_blacklists_refresh_and_clears_cookies(self):
        client = Client()
        client.force_login(self.admin)
        refresh = RefreshToken.for_user(self.doctor)
        client.cookies["doctor_refresh_token"] = str(refresh)
        client.cookies["doctor_access_token"] = str(refresh.access_token)
        client.cookies["access_token"] = "patient-access"
        client.cookies["refresh_token"] = "patient-refresh"

        response = client.post(reverse("doctor_logout"))

        self.assertEqual(response.status_code, 302)
        self.assert_cookies_deleted(
            response, ("doctor_access_token", "doctor_refresh_token")
        )
        self.assertEqual(str(client.session["_auth_user_id"]), str(self.admin.pk))
        self.assertNotIn("access_token", response.cookies)
        self.assertNotIn("refresh_token", response.cookies)
        with self.assertRaises(TokenError):
            TokenRefreshSerializer(data={"refresh": str(refresh)}).is_valid()

    def test_admin_logout_clears_session_without_touching_role_jwt_cookies(self):
        client = Client()
        client.force_login(self.admin)
        client.cookies["access_token"] = "patient-access"
        client.cookies["refresh_token"] = "patient-refresh"
        client.cookies["doctor_access_token"] = "doctor-access"
        client.cookies["doctor_refresh_token"] = "doctor-refresh"

        response = client.post(reverse("admin_logout"))

        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", client.session)
        self.assertNotIn("access_token", response.cookies)
        self.assertNotIn("refresh_token", response.cookies)
        self.assertNotIn("doctor_access_token", response.cookies)
        self.assertNotIn("doctor_refresh_token", response.cookies)


class SimultaneousRoleAuthenticationTests(TestCase):
    def setUp(self):
        self.patient = User.objects.create_user(
            email="simultaneous-patient@example.test",
            password="Patient-password",
            role=Role.PATIENT.value,
        )
        self.admin = User.objects.create_user(
            email="simultaneous-admin@example.test",
            password="Admin-password",
            role=Role.ADMIN.value,
        )
        self.admin.is_staff = True
        self.admin.is_superuser = True
        self.admin.save(update_fields=["is_staff", "is_superuser"])
        self.doctor = User.objects.create_user(
            email="simultaneous-doctor@example.test",
            password="Doctor-password",
            role=Role.DOCTOR.value,
        )
        self.doctor_profile = DoctorProfile.objects.create(
            doctor=self.doctor,
            experience_years=5,
            license_number="SIMULTANEOUS-DOCTOR",
        )
        self.client = Client()

    def test_role_logins_refreshes_and_logouts_are_independent_in_one_browser(self):
        session = self.client.session
        session[PATIENT_LOGIN_SESSION_KEY] = sign_patient_login_proof(
            self.patient.email
        )
        session.save()

        patient_login = self.client.post(
            reverse("patient-resolve"),
            {"email": self.patient.email},
            content_type="application/json",
        )
        self.assertEqual(patient_login.status_code, 200)
        pre_admin_session_key = self.client.session.session_key

        admin_login = self.client.post(
            reverse("admin_login"),
            {
                "email": self.admin.email,
                "password": "Admin-password",
            },
        )
        self.assertEqual(admin_login.status_code, 302)
        self.assertEqual(
            str(self.client.session["_auth_user_id"]), str(self.admin.pk)
        )
        self.assertNotEqual(
            self.client.session.session_key, pre_admin_session_key
        )
        admin_session_key = self.client.session.session_key

        doctor_login = self.client.post(
            reverse("doctor_login"),
            {
                "emailId": self.doctor.email,
                "password": "Doctor-password",
            },
        )
        self.assertEqual(doctor_login.status_code, 200)
        self.assertEqual(
            str(self.client.session["_auth_user_id"]), str(self.admin.pk)
        )
        self.assertEqual(self.client.session.session_key, admin_session_key)
        self.assertIn("access_token", self.client.cookies)
        self.assertIn("refresh_token", self.client.cookies)
        self.assertIn("doctor_access_token", self.client.cookies)
        self.assertIn("doctor_refresh_token", self.client.cookies)

        patient_access = self.client.cookies["access_token"].value
        patient_refresh = self.client.cookies["refresh_token"].value
        doctor_access = self.client.cookies["doctor_access_token"].value

        self.assertEqual(
            self.client.get(reverse("patient_profile")).status_code, 200
        )
        patient_api = self.client.get(reverse("me"))
        self.assertEqual(patient_api.status_code, 200)
        self.assertEqual(patient_api.json()["role"], Role.PATIENT.value)
        self.assertEqual(
            self.client.get(reverse("admin_dashboard")).status_code, 200
        )
        self.assertEqual(
            self.client.get(reverse("admin-users-list")).status_code, 200
        )
        self.assertEqual(
            self.client.get(reverse("doctor_appointment_management")).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("doctor_appointments_api")).status_code, 200
        )

        doctor_refresh_response = self.client.post(
            reverse("doctor_token_refresh"),
            data="{}",
            content_type="application/json",
        )
        self.assertEqual(doctor_refresh_response.status_code, 200)
        self.assertEqual(self.client.cookies["access_token"].value, patient_access)
        self.assertEqual(self.client.cookies["refresh_token"].value, patient_refresh)
        self.assertNotEqual(
            self.client.cookies["doctor_access_token"].value, doctor_access
        )

        patient_refresh_response = self.client.post(
            reverse("token_refresh"),
            data="{}",
            content_type="application/json",
        )
        self.assertEqual(patient_refresh_response.status_code, 200)
        self.assertNotEqual(
            self.client.cookies["access_token"].value, patient_access
        )
        self.assertNotEqual(
            self.client.cookies["refresh_token"].value, patient_refresh
        )
        self.assertEqual(
            self.client.cookies["doctor_access_token"].value,
            doctor_refresh_response.cookies["doctor_access_token"].value,
        )

        doctor_logout = self.client.post(reverse("doctor_logout"))
        self.assertEqual(doctor_logout.status_code, 302)
        self.assertEqual(
            str(self.client.session["_auth_user_id"]), str(self.admin.pk)
        )
        self.assertEqual(
            self.client.get(reverse("doctor_appointment_management")).status_code,
            302,
        )
        self.assertEqual(self.client.get(reverse("patient_profile")).status_code, 200)
        self.assertEqual(
            self.client.get(reverse("admin_dashboard")).status_code, 200
        )

        patient_logout = self.client.post(reverse("auth-logout"), {})
        self.assertEqual(patient_logout.status_code, 200)
        self.assertEqual(
            str(self.client.session["_auth_user_id"]), str(self.admin.pk)
        )
        self.assertEqual(self.client.get(reverse("me")).status_code, 401)
        self.assertEqual(
            self.client.get(reverse("admin_dashboard")).status_code, 200
        )
        self.assertEqual(
            self.client.get(reverse("admin-users-list")).status_code, 200
        )

        admin_logout = self.client.post(reverse("admin_logout"))
        self.assertEqual(admin_logout.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(
            self.client.get(reverse("admin_dashboard")).status_code, 302
        )
        self.assertEqual(
            self.client.get(reverse("doctor_appointment_management")).status_code,
            302,
        )
        self.assertEqual(self.client.get(reverse("patient_profile")).status_code, 302)
        self.assertEqual(self.client.get(reverse("me")).status_code, 401)

    def test_patient_otp_login_preserves_an_existing_admin_session(self):
        self.client.force_login(self.admin)
        admin_session_key = self.client.session.session_key

        with patch(
            "apps.accounts.views.auth_view.verify_otp_code",
            return_value=(True, None),
        ):
            otp_response = self.client.post(
                reverse("verify_otp"),
                {"contact": self.patient.email, "otp": "123456"},
            )
        self.assertEqual(otp_response.status_code, 200)
        self.assertEqual(
            str(self.client.session["_auth_user_id"]), str(self.admin.pk)
        )
        self.assertNotEqual(self.client.session.session_key, admin_session_key)

        patient_login = self.client.post(
            reverse("patient-resolve"),
            {"email": self.patient.email},
            content_type="application/json",
        )

        self.assertEqual(patient_login.status_code, 200)
        self.assertEqual(
            str(self.client.session["_auth_user_id"]), str(self.admin.pk)
        )
        self.assertEqual(self.client.get(reverse("me")).status_code, 200)
        self.assertEqual(
            self.client.get(reverse("admin_dashboard")).status_code, 200
        )

    def test_patient_api_rejects_admin_session_and_doctor_jwts(self):
        self.client.force_login(self.admin)
        admin_session_response = self.client.get(reverse("me"))
        self.assertEqual(admin_session_response.status_code, 401)

        self.client.logout()
        doctor_header_response = self.client.get(
            reverse("me"),
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.doctor)}",
        )
        self.assertEqual(doctor_header_response.status_code, 403)

        self.client.cookies["doctor_access_token"] = str(
            AccessToken.for_user(self.doctor)
        )
        doctor_cookie_response = self.client.get(reverse("me"))
        self.assertEqual(doctor_cookie_response.status_code, 401)

    def test_patient_session_cannot_access_admin_api(self):
        self.client.force_login(self.patient)

        response = self.client.get(reverse("admin-users-list"))

        self.assertEqual(response.status_code, 403)

    def test_staff_admin_session_does_not_satisfy_superuser_permission(self):
        staff_admin = User.objects.create_user(
            email="simultaneous-staff-admin@example.test",
            password="Staff-admin-password",
            role=Role.ADMIN.value,
        )
        staff_admin.is_staff = True
        staff_admin.save(update_fields=["is_staff"])
        self.client.force_login(staff_admin)

        response = self.client.get(reverse("admin-users-list"))

        self.assertEqual(response.status_code, 403)

    def test_doctor_refresh_rejects_patient_refresh_cookie(self):
        patient_refresh = RefreshToken.for_user(self.patient)
        self.client.cookies["doctor_refresh_token"] = str(patient_refresh)

        response = self.client.post(
            reverse("doctor_token_refresh"),
            data="{}",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 401)

    def test_doctor_refresh_requires_csrf_for_cookie_authentication(self):
        client = Client(enforce_csrf_checks=True)
        client.get(reverse("doctor_login"))
        client.cookies["doctor_refresh_token"] = str(
            RefreshToken.for_user(self.doctor)
        )

        response = client.post(
            reverse("doctor_token_refresh"),
            data="{}",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)


class PatientLoginProofConsumptionTests(TransactionTestCase):
    def setUp(self):
        self.patient = User.objects.create_user(
            email="proof-consumption@example.test",
            password="Patient-password",
            role=Role.PATIENT.value,
        )

    def test_proof_is_identity_and_purpose_bound_and_consumed_once(self):
        proof = sign_patient_login_proof(self.patient.email)
        claims = signing.loads(proof, salt=PATIENT_LOGIN_PROOF_SALT)
        self.assertEqual(claims["purpose"], PATIENT_LOGIN_PROOF_PURPOSE)

        self.assertFalse(
            consume_patient_login_proof(proof, "another-patient@example.test")
        )
        self.assertTrue(consume_patient_login_proof(proof, self.patient.email))
        self.assertFalse(consume_patient_login_proof(proof, self.patient.email))

        wrong_purpose_proof = signing.dumps(
            {
                "email": self.patient.email.casefold(),
                "purpose": "password_reset",
                "proof_id": "purpose-isolated-proof",
            },
            salt=PATIENT_LOGIN_PROOF_SALT,
        )
        self.assertFalse(
            consume_patient_login_proof(
                wrong_purpose_proof,
                self.patient.email,
            )
        )

    def test_concurrent_resolve_requests_with_same_session_consume_once(self):
        proof = sign_patient_login_proof(self.patient.email)
        session = Client().session
        session[PATIENT_LOGIN_SESSION_KEY] = proof
        session.save()
        session_key = session.session_key

        clients = [Client(), Client()]
        for client in clients:
            client.cookies[settings.SESSION_COOKIE_NAME] = session_key

        barrier = Barrier(2)
        consume = consume_patient_login_proof

        def wait_then_consume(raw_proof, email):
            try:
                barrier.wait(timeout=10)
                return consume(raw_proof, email)
            finally:
                connections.close_all()

        with patch(
            "apps.accounts.views.profile_view.consume_patient_login_proof",
            side_effect=wait_then_consume,
        ):
            with ThreadPoolExecutor(max_workers=2) as executor:
                responses = list(
                    executor.map(
                        lambda client: client.post(
                            reverse("patient-resolve"),
                            {"email": self.patient.email},
                            content_type="application/json",
                        ),
                        clients,
                    )
                )

        statuses = [response.status_code for response in responses]
        self.assertEqual(statuses.count(200), 1)
        self.assertEqual(
            sum(status in (403, 503) for status in statuses),
            1,
        )

    def test_claim_storage_failure_returns_service_unavailable(self):
        client = Client()
        session = client.session
        session[PATIENT_LOGIN_SESSION_KEY] = sign_patient_login_proof(
            self.patient.email
        )
        session.save()

        with patch(
            "apps.accounts.patient_login_proof.PatientLoginProofClaim.objects.create",
            side_effect=OperationalError("claim store unavailable"),
        ):
            response = client.post(
                reverse("patient-resolve"),
                {"email": self.patient.email},
                content_type="application/json",
            )

        self.assertEqual(response.status_code, 503)
        self.assertNotIn("access_token", response.cookies)


class AdminAPISessionCSRFTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            email="admin-api-csrf@example.test",
            password="Admin-password",
        )

    def client_with_session_and_csrf(self, user):
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        response = client.get(reverse("admin_login"))
        self.assertEqual(response.status_code, 200)
        return client, client.cookies["csrftoken"].value

    def payload(self, email):
        return {
            "email": email,
            "password": "New-user-password",
            "role": Role.PATIENT.value,
        }

    def test_unsafe_admin_api_rejects_missing_csrf_token(self):
        client, _ = self.client_with_session_and_csrf(self.superuser)

        response = client.post(
            reverse("admin-users-list"),
            self.payload("csrf-missing@example.test"),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            User.objects.filter(email="csrf-missing@example.test").exists()
        )

    def test_valid_session_and_csrf_token_authorize_admin_api(self):
        client, csrf_token = self.client_with_session_and_csrf(self.superuser)

        response = client.post(
            reverse("admin-users-list"),
            self.payload("csrf-valid@example.test"),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(User.objects.filter(email="csrf-valid@example.test").exists())

    def test_staff_without_superuser_privilege_remains_denied_with_valid_csrf(self):
        staff_user = User.objects.create_user(
            email="admin-api-staff@example.test",
            password="Staff-password",
            role=Role.ADMIN.value,
        )
        staff_user.is_staff = True
        staff_user.save(update_fields=["is_staff"])
        client, csrf_token = self.client_with_session_and_csrf(staff_user)

        response = client.post(
            reverse("admin-users-list"),
            self.payload("csrf-staff@example.test"),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            User.objects.filter(email="csrf-staff@example.test").exists()
        )
