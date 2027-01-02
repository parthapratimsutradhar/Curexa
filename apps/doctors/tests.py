from datetime import date, time, timedelta
import json

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.timezone import localdate
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.accounts.models.patientprofile_model import PatientProfile
from apps.accounts.models.users_model import User
from apps.core.constants.default_values import AppointmentStatus, AppointmentType, Role
from apps.docbook.models.appointment_model import Appointment
from apps.docbook.models.availability_model import Availability
from apps.docbook.services import availability_services
from apps.doctors.models.department_model import Department
from apps.doctors.models.doctorprofile_model import DoctorProfile
from apps.doctors.models.qualification_model import Qualification
from apps.doctors.models.specialization_model import Specialization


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
            email=f"{name.lower()}@curexa.test",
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

        self.assertEqual(set(doctors), {str(self.leave_doctor.id)})
        self.assertTrue(doctors[str(self.leave_doctor.id)]["is_on_leave"])

    def test_active_filter_only_returns_doctors_with_available_slots(self):
        doctors = self.get_doctor_ids("active")

        self.assertEqual(set(doctors), {str(self.active_doctor.id)})
        self.assertTrue(doctors[str(self.active_doctor.id)]["is_available"])

    def test_not_scheduled_filter_excludes_active_and_leave_doctors(self):
        doctors = self.get_doctor_ids("not_scheduled")

        self.assertEqual(set(doctors), {str(self.unscheduled_doctor.id)})
        self.assertFalse(doctors[str(self.unscheduled_doctor.id)]["is_available"])
        self.assertFalse(doctors[str(self.unscheduled_doctor.id)]["is_on_leave"])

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
        self.client.cookies["doctor_access_token"] = str(AccessToken.for_user(user))

        response = self.client.get(reverse("doctor_appointment_management"))

        self.assertEqual(response.status_code, 200)

    def test_doctor_session_alone_does_not_authenticate_doctor_panel(self):
        user = User.objects.create_user(
            email="portal-session-doctor@example.test",
            password="test-password",
            role=Role.DOCTOR.value,
        )
        self.client.force_login(user)

        response = self.client.get(reverse("doctor_appointment_management"))

        self.assertRedirects(response, reverse("doctor_login"))

    def test_patient_jwt_is_rejected_by_doctor_panel(self):
        patient = User.objects.create_user(
            email="portal-jwt-patient@example.test",
            password="test-password",
            role=Role.PATIENT.value,
        )
        self.client.cookies["doctor_access_token"] = str(
            AccessToken.for_user(patient)
        )

        response = self.client.get(reverse("doctor_appointment_management"))

        self.assertIn(response.status_code, (302, 403))
        if response.status_code == 302:
            self.assertEqual(response.url, reverse("doctor_login"))

    def test_expired_doctor_access_token_keeps_destination_for_valid_refresh(self):
        doctor = User.objects.create_user(
            email="portal-expired-doctor@example.test",
            password="test-password",
            role=Role.DOCTOR.value,
        )
        expired_access = AccessToken.for_user(doctor)
        expired_access.set_exp(from_time=timezone.now() - timedelta(hours=1))
        self.client.cookies["doctor_access_token"] = str(expired_access)
        self.client.cookies["doctor_refresh_token"] = str(
            RefreshToken.for_user(doctor)
        )

        response = self.client.get(reverse("doctor_appointment_management"))

        self.assertRedirects(
            response,
            f"{reverse('doctor_login')}?next={reverse('doctor_appointment_management')}",
            fetch_redirect_response=False,
        )


class DoctorPortalAPITests(TestCase):
    def setUp(self):
        self.doctor_user = User.objects.create_user(
            email="api-doctor@example.test",
            first_name="API",
            last_name="Doctor",
            password="test-password",
            role=Role.DOCTOR.value,
        )
        self.doctor_profile = DoctorProfile.objects.create(
            doctor=self.doctor_user,
            experience_years=5,
            license_number="API-LICENSE",
        )
        self.client.cookies["doctor_access_token"] = str(
            AccessToken.for_user(self.doctor_user)
        )

    def test_availability_api_creates_real_slots(self):
        date = localdate().replace(day=1)
        response = self.client.post(
            reverse("doctor_availability_api"),
            data=json.dumps(
                {
                    "date": date.isoformat(),
                    "start_time": "09:00",
                    "end_time": "10:00",
                    "duration_minutes": 30,
                    "is_leave": False,
                    "is_available": True,
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(response.json()["results"]), 2)

    def test_availability_api_creates_full_day_leave(self):
        date = localdate().replace(day=1)
        response = self.client.post(
            reverse("doctor_availability_api"),
            data=json.dumps(
                {
                    "date": date.isoformat(),
                    "is_leave": True,
                    "is_available": False,
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["results"][0]["is_leave"])

    def test_public_doctor_profile_uses_real_profile_data(self):
        self.client.cookies.pop("access_token", None)
        response = self.client.get(
            reverse("doctor_profilr", kwargs={"pk": self.doctor_profile.id})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "API Doctor")
        self.assertEqual(
            reverse("doctor_profile_public", kwargs={"pk": self.doctor_profile.id}),
            reverse("doctor_profilr", kwargs={"pk": self.doctor_profile.id}),
        )

    def test_public_profile_shows_professional_data_and_hides_private_details(self):
        department = Department.objects.create(name="Public Medicine")
        specialization = Specialization.objects.create(
            name="Public Cardiology",
            department=department,
        )
        self.doctor_profile.specialization = specialization
        self.doctor_profile.consultation_fee = "1250.00"
        self.doctor_profile.contact_number = "9876543210"
        self.doctor_profile.license_number = "PRIVATE-LICENSE-54321"
        self.doctor_profile.clinic_address = "Private clinic address"
        self.doctor_profile.bio = "Experienced heart specialist"
        self.doctor_profile.save()
        Qualification.objects.create(
            doctor=self.doctor_profile,
            degree="MBBS",
            institution="Curexa Medical College",
            completion_year=date(2020, 1, 1),
        )

        yesterday_slot = Availability.objects.create(
            doctor=self.doctor_profile,
            date=localdate() - timedelta(days=1),
            start_time=time(9),
            end_time=time(9, 30),
            is_available=True,
        )
        available_slot = Availability.objects.create(
            doctor=self.doctor_profile,
            date=localdate() + timedelta(days=1),
            start_time=time(9),
            end_time=time(9, 30),
            is_available=True,
        )
        booked_slot = Availability.objects.create(
            doctor=self.doctor_profile,
            date=localdate() + timedelta(days=2),
            start_time=time(9),
            end_time=time(9, 30),
            is_available=True,
        )
        leave_date = localdate() + timedelta(days=3)
        Availability.objects.create(
            doctor=self.doctor_profile,
            date=leave_date,
            start_time=time(9),
            end_time=time(9, 30),
            is_available=True,
        )
        Availability.objects.create(
            doctor=self.doctor_profile,
            date=leave_date,
            is_available=False,
            is_leave=True,
        )
        patient_user = User.objects.create_user(
            email="public-profile-patient@example.test",
            first_name="Public",
            last_name="Patient",
            password="test-password",
        )
        patient = PatientProfile.objects.create(patient=patient_user)
        Appointment.objects.create(
            appointment_type=AppointmentType.CONSULTATION.value,
            availability=booked_slot,
            appointment_status=AppointmentStatus.SCHEDULED.value,
            patient=patient,
            doctor=self.doctor_profile,
            base_fee="1250.00",
        )

        response = self.client.get(
            reverse("doctor_profile_public", kwargs={"pk": self.doctor_profile.id})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Public Cardiology")
        self.assertContains(response, "Public Medicine")
        self.assertContains(response, "MBBS")
        self.assertContains(response, "Curexa Medical College")
        self.assertContains(response, "Experienced heart specialist")
        self.assertContains(response, "₹1,250.00")
        self.assertContains(
            response,
            f"{reverse('appointment_book')}?doctor={self.doctor_profile.id}",
        )
        self.assertNotContains(response, "PRIVATE-LICENSE-54321")
        self.assertNotContains(response, "9876543210")
        self.assertNotContains(response, "Private clinic address")
        self.assertNotContains(response, self.doctor_user.email)
        self.assertEqual(
            [slot.id for slot in response.context["availability_slots"]],
            [available_slot.id],
        )
        self.assertNotIn(
            yesterday_slot.id,
            [slot.id for slot in response.context["availability_slots"]],
        )

    def test_doctor_profile_edit_shows_qualifications_and_other_details(self):
        response = self.client.get(reverse("doctor_profile"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Qualifications")
        self.assertContains(response, "Other details")
        self.assertContains(response, 'data-qualification-degree')
        self.assertContains(response, 'name="bio"')

    def test_profile_update_rejects_django_session_without_doctor_jwt(self):
        self.client.force_login(self.doctor_user)
        self.client.cookies.pop("doctor_access_token", None)

        response = self.client.patch(
            reverse("doctor_profile_update_api"),
            data=json.dumps(
                {
                    "first_name": "Updated",
                    "contact_number": "9876543210",
                    "bio": "Updated doctor profile",
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 401)
        self.doctor_user.refresh_from_db()
        self.doctor_profile.refresh_from_db()
        self.assertEqual(self.doctor_user.first_name, "API")
        self.assertIsNone(self.doctor_profile.contact_number)
        self.assertIsNone(self.doctor_profile.bio)

    def test_profile_update_manages_doctor_qualifications(self):
        qualification = Qualification.objects.create(
            doctor=self.doctor_profile,
            degree="MBBS",
            institution="Old University",
            completion_year="2010-06-01",
        )

        response = self.client.patch(
            reverse("doctor_profile_update_api"),
            data=json.dumps(
                {
                    "qualifications": [
                        {
                            "id": str(qualification.id),
                            "degree": "MD",
                            "institution": "Updated University",
                            "completion_year": "2015-06-01",
                        },
                        {
                            "degree": "PhD",
                            "institution": "New University",
                            "completion_year": "2020-06-01",
                        },
                    ]
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        qualifications = list(
            Qualification.objects.filter(doctor=self.doctor_profile).order_by("degree")
        )
        self.assertEqual(len(qualifications), 2)
        updated = next(item for item in qualifications if item.degree == "MD")
        self.assertEqual(updated.institution, "Updated University")
        self.assertEqual(str(updated.completion_year), "2015-06-01")
        self.assertTrue(any(item.degree == "PhD" for item in qualifications))

        response = self.client.patch(
            reverse("doctor_profile_update_api"),
            data=json.dumps(
                {
                    "qualifications": [
                        {
                            "id": str(updated.id),
                            "degree": updated.degree,
                            "institution": updated.institution,
                            "completion_year": str(updated.completion_year),
                        }
                    ]
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            Qualification.objects.filter(doctor=self.doctor_profile).count(),
            1,
        )
