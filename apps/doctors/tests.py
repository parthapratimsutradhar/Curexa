from datetime import time

from django.test import TestCase
from django.urls import reverse
from django.utils.timezone import localdate

from apps.accounts.models.users_model import User
from apps.core.constants.default_values import Role
from apps.docbook.models.availability_model import Availability
from apps.docbook.services import availability_services
from apps.doctors.models.doctorprofile_model import DoctorProfile


class DoctorListStatusFilterTests(TestCase):
    def setUp(self):
        self.active_doctor = self.create_doctor("Active")
        self.leave_doctor = self.create_doctor("Leave")
        self.unscheduled_doctor = self.create_doctor("Unscheduled")

        Availability.objects.create(
            doctor=self.active_doctor,
            date=localdate(),
            start_time=time(9),
            end_time=time(10),
            is_available=True,
        )
        Availability.objects.create(
            doctor=self.leave_doctor,
            date=localdate(),
            is_available=False,
            is_leave=True,
        )

    def create_doctor(self, name):
        user = User(
            email=f"{name.lower()}@example.test",
            public_id=f"DOCTOR_FILTER_{name.upper()}",
            first_name=name,
            last_name="Doctor",
            role=Role.DOCTOR.value,
        )
        user.set_password("test-password")
        user.save()
        return DoctorProfile.objects.create(
            doctor=user,
            experience_years=1,
            license_number=f"LICENSE-{name.upper()}",
        )

    def get_doctor_ids(self, status):
        response = self.client.get(
            reverse("doctor_list_api"),
            {"status": status},
        )
        self.assertEqual(response.status_code, 200)
        return {
            doctor["id"]: doctor
            for doctor in response.json()["results"]
        }

    def test_doctor_list_api_returns_the_saved_public_id(self):
        response = self.client.get(reverse("doctor_list_api"))

        self.assertEqual(response.status_code, 200)
        doctor_data = next(
            doctor
            for doctor in response.json()["results"]
            if doctor["id"] == str(self.active_doctor.id)
        )
        self.assertEqual(
            doctor_data["public_id"],
            self.active_doctor.doctor.short_public_id,
        )

    def test_on_leave_filter_only_returns_explicit_leave_records(self):
        doctors = self.get_doctor_ids("on_leave")

        self.assertEqual(set(doctors), {self.leave_doctor.id})
        self.assertTrue(doctors[self.leave_doctor.id]["is_on_leave"])

    def test_active_filter_only_returns_doctors_with_available_slots(self):
        doctors = self.get_doctor_ids("active")

        self.assertEqual(set(doctors), {self.active_doctor.id})
        self.assertTrue(doctors[self.active_doctor.id]["is_available"])

    def test_not_scheduled_filter_excludes_active_and_leave_doctors(self):
        doctors = self.get_doctor_ids("not_scheduled")

        self.assertEqual(set(doctors), {self.unscheduled_doctor.id})
        self.assertFalse(doctors[self.unscheduled_doctor.id]["is_available"])
        self.assertFalse(doctors[self.unscheduled_doctor.id]["is_on_leave"])

    def test_today_status_counts_use_availability_and_leave_records(self):
        self.assertEqual(availability_services.today_active_doctors_count(), 1)
        self.assertEqual(availability_services.today_on_leave_doctors_count(), 1)

    def test_doctor_list_limit_is_clamped_to_200(self):
        response = self.client.get(
            reverse("doctor_list_api"),
            {"limit": 999},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["limit"], 200)


class DoctorPortalAccessTests(TestCase):
    def test_anonymous_user_is_redirected_to_doctor_login(self):
        response = self.client.get(reverse("doctor_appointment_management"))

        self.assertRedirects(
            response,
            f"{reverse('doctor_login')}?next={reverse('doctor_appointment_management')}",
        )

    def test_patient_is_redirected_from_doctor_panel(self):
        patient = User.objects.create_user(
            email="portal-patient@example.test",
            first_name="Portal",
            last_name="Patient",
            password="test-password",
            role=Role.PATIENT.value,
        )
        self.client.force_login(patient)

        response = self.client.get(reverse("doctor_appointment_management"))

        self.assertRedirects(response, reverse("doctor_login"))

    def test_doctor_can_open_doctor_panel(self):
        user = User.objects.create_user(
            email="portal-doctor@example.test",
            first_name="Portal",
            last_name="Doctor",
            password="test-password",
            role=Role.DOCTOR.value,
        )
        self.client.force_login(user)

        response = self.client.get(reverse("doctor_appointment_management"))

        self.assertEqual(response.status_code, 200)
