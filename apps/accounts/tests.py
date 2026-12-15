from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.core.constants.default_values import Role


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
