from datetime import time, timedelta
from uuid import uuid4
from unittest.mock import patch

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.admin_panel.forms import DepartmentForm
from apps.admin_panel.views.appointments_view import AppointmentAddView
from apps.accounts.models.users_model import User
from apps.core.constants.default_values import Role
from apps.doctors.models import Department, DoctorProfile, Specialization
from apps.doctors.services import department_services, specialization_services


class DoctorActionRouteTests(SimpleTestCase):
    def test_action_routes_accept_uuid_profile_ids(self):
        profile_id = uuid4()

        for route_name, action in (
            ("doctor_detail", "detail"),
            ("doctor_edit", "edit"),
            ("doctor_delete", "delete"),
            ("doctor_schedules", "schedules"),
        ):
            with self.subTest(route=route_name):
                self.assertEqual(
                    reverse(route_name, kwargs={"pk": profile_id}),
                    f"/admin/doctors/{profile_id}/{action}/",
                )


class AppointmentAddPrefillTests(SimpleTestCase):
    def test_valid_doctor_query_parameter_prefills_the_booking_form(self):
        doctor_id = uuid4()
        request = RequestFactory().get(
            reverse("appointment_add"),
            {"doctor": str(doctor_id)},
        )

        with (
            patch(
                "apps.admin_panel.views.appointments_view.doctor_services.doctor_list",
                return_value=[{"id": doctor_id}],
            ),
            patch(
                "apps.admin_panel.views.appointments_view.patient_services.all_patients",
                return_value=[],
            ),
            patch(
                "apps.admin_panel.views.appointments_view.appointment_services.get_all_appointment_types_status",
                return_value={"types": []},
            ),
            patch("apps.admin_panel.views.appointments_view.render") as render,
        ):
            AppointmentAddView().get(request)

        context = render.call_args[0][2]
        self.assertEqual(context["selected_doctor_id"], str(doctor_id))

    def test_unknown_doctor_query_parameter_is_ignored(self):
        request = RequestFactory().get(
            reverse("appointment_add"),
            {"doctor": "not-a-doctor"},
        )

        with (
            patch(
                "apps.admin_panel.views.appointments_view.doctor_services.doctor_list",
                return_value=[{"id": uuid4()}],
            ),
            patch(
                "apps.admin_panel.views.appointments_view.patient_services.all_patients",
                return_value=[],
            ),
            patch(
                "apps.admin_panel.views.appointments_view.appointment_services.get_all_appointment_types_status",
                return_value={"types": []},
            ),
            patch("apps.admin_panel.views.appointments_view.render") as render,
        ):
            AppointmentAddView().get(request)

        context = render.call_args[0][2]
        self.assertEqual(context["selected_doctor_id"], "")


class AppointmentBookingValidationTests(SimpleTestCase):
    def test_valid_local_time_is_passed_to_booking_service(self):
        appointment_date = timezone.localdate() + timedelta(days=1)
        request = RequestFactory().post(
            reverse("appointment_add"),
            {
                "appointment_date": appointment_date.isoformat(),
                "appointment_time": "09:30",
                "duration": "30",
                "patient": "patient-id",
                "doctor": "doctor-id",
                "appointment_type": "1",
            },
        )

        with (
            patch("apps.admin_panel.views.appointments_view.messages.success"),
            patch(
                "apps.admin_panel.views.appointments_view.appointment_services.create_admin_appointment"
            ) as create_appointment,
        ):
            response = AppointmentAddView().post(request)

        self.assertRedirects(
            response,
            reverse("appointment_list"),
            fetch_redirect_response=False,
        )
        self.assertEqual(
            create_appointment.call_args.kwargs["start_time"],
            time(9, 30),
        )
        self.assertEqual(
            create_appointment.call_args.kwargs["date"],
            appointment_date,
        )

    def test_past_appointment_date_is_rejected(self):
        request = RequestFactory().post(
            reverse("appointment_add"),
            {
                "appointment_date": (timezone.localdate() - timedelta(days=1)).isoformat(),
                "appointment_time": "09:00",
                "duration": "30",
                "patient": "patient-id",
                "doctor": "doctor-id",
            },
        )

        with (
            patch("apps.admin_panel.views.appointments_view.messages.error") as add_error,
            patch.object(AppointmentAddView, "get", return_value=HttpResponse("")),
            patch(
                "apps.admin_panel.views.appointments_view.appointment_services.create_admin_appointment"
            ) as create_appointment,
        ):
            AppointmentAddView().post(request)

        create_appointment.assert_not_called()
        self.assertIn("cannot be booked in the past", add_error.call_args[0][1])

    def test_appointment_that_runs_past_midnight_is_rejected(self):
        request = RequestFactory().post(
            reverse("appointment_add"),
            {
                "appointment_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
                "appointment_time": "23:30",
                "duration": "60",
                "patient": "patient-id",
                "doctor": "doctor-id",
            },
        )

        with (
            patch("apps.admin_panel.views.appointments_view.messages.error") as add_error,
            patch.object(AppointmentAddView, "get", return_value=HttpResponse("")),
            patch(
                "apps.admin_panel.views.appointments_view.appointment_services.create_admin_appointment"
            ) as create_appointment,
        ):
            AppointmentAddView().post(request)

        create_appointment.assert_not_called()
        self.assertIn("cannot extend past midnight", add_error.call_args[0][1])

    def test_time_not_on_a_half_hour_interval_is_rejected(self):
        request = RequestFactory().post(
            reverse("appointment_add"),
            {
                "appointment_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
                "appointment_time": "09:15",
                "duration": "30",
                "patient": "patient-id",
                "doctor": "doctor-id",
            },
        )

        with (
            patch("apps.admin_panel.views.appointments_view.messages.error") as add_error,
            patch.object(AppointmentAddView, "get", return_value=HttpResponse("")),
            patch(
                "apps.admin_panel.views.appointments_view.appointment_services.create_admin_appointment"
            ) as create_appointment,
        ):
            AppointmentAddView().post(request)

        create_appointment.assert_not_called()
        self.assertIn("30-minute interval", add_error.call_args[0][1])


class DepartmentFormTests(TestCase):
    def test_department_name_is_trimmed(self):
        form = DepartmentForm(data={"name": "  Cardiology  "})

        self.assertTrue(form.is_valid(), form.errors)
        department = form.save()

        self.assertEqual(department.name, "Cardiology")

    def test_department_name_is_case_insensitively_unique(self):
        Department.objects.create(name="Cardiology")
        form = DepartmentForm(data={"name": "cardiology"})

        self.assertFalse(form.is_valid())
        self.assertIn("already exists", str(form.errors["name"]))

    def test_department_head_choices_have_compact_labels(self):
        doctor_user = User(
            email="doctor@example.test",
            public_id="DOCTOR_PICKER_1",
            first_name="Alex",
            last_name="Smith",
            role=Role.DOCTOR.value,
        )
        doctor_user.set_password("test-password")
        doctor_user.save()

        department = Department.objects.create(name="Cardiology")
        specialization = Specialization.objects.create(
            name="Interventional Cardiology",
            department=department,
        )
        DoctorProfile.objects.create(
            doctor=doctor_user,
            specialization=specialization,
            experience_years=5,
            license_number="LIC-123",
        )

        form = DepartmentForm()

        self.assertEqual(
            form.head_options[0]["label"],
            "Alex Smith - Interventional Cardiology",
        )


class DepartmentDeleteTests(TestCase):
    def test_soft_delete_preserves_specializations_and_hides_them_from_active_choices(self):
        department = Department.objects.create(name="Cardiology")
        specialization = Specialization.objects.create(
            name="Interventional Cardiology",
            department=department,
        )

        department_services.delete_department(department=department)

        department.refresh_from_db()
        self.assertFalse(department.is_active)
        self.assertTrue(Specialization.objects.filter(pk=specialization.pk).exists())
        self.assertFalse(
            specialization_services.get_all_specializations().filter(
                pk=specialization.pk
            ).exists()
        )
        self.assertIsNone(
            specialization_services.get_specialization_by_id(specialization.pk)
        )


class DepartmentAuthorizationTests(TestCase):
    def test_department_management_redirects_anonymous_users(self):
        response = self.client.get(reverse("department_list"))

        self.assertRedirects(
            response,
            "/admin/login/",
            fetch_redirect_response=False,
        )


class DepartmentAdminViewTests(TestCase):
    def setUp(self):
        admin = User(
            email="admin@example.test",
            public_id="ADMIN_TEST_1",
            first_name="Admin",
            last_name="User",
            role=Role.ADMIN.value,
        )
        admin.set_password("test-password")
        admin.save()
        self.client.force_login(admin)

    def test_admin_can_create_department(self):
        response = self.client.post(
            reverse("department_add"),
            {"name": "Neurology", "description": "Nervous system care"},
        )

        self.assertRedirects(
            response,
            reverse("department_list"),
            fetch_redirect_response=False,
        )
        self.assertTrue(
            Department.objects.filter(
                name="Neurology",
                description="Nervous system care",
            ).exists()
        )

    def test_department_head_uses_searchable_custom_picker(self):
        response = self.client.get(reverse("department_add"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-department-head-picker")
        self.assertContains(response, "data-department-head-search")
        self.assertContains(response, "department-head-menu")
        self.assertContains(response, "ArrowDown")

    def test_admin_can_update_department(self):
        department = Department.objects.create(name="Neurology")

        response = self.client.post(
            reverse("department_edit", args=[department.pk]),
            {"name": "Neurology and Neurosurgery", "description": "Updated"},
        )

        self.assertRedirects(
            response,
            reverse("department_list"),
            fetch_redirect_response=False,
        )
        department.refresh_from_db()
        self.assertEqual(department.name, "Neurology and Neurosurgery")
        self.assertEqual(department.description, "Updated")

    def test_admin_can_soft_delete_department_with_post(self):
        department = Department.objects.create(name="Neurology")
        delete_url = reverse("department_delete", args=[department.pk])

        get_response = self.client.get(delete_url)
        self.assertEqual(get_response.status_code, 405)
        department.refresh_from_db()
        self.assertTrue(department.is_active)

        post_response = self.client.post(delete_url)
        self.assertRedirects(
            post_response,
            reverse("department_list"),
            fetch_redirect_response=False,
        )
        department.refresh_from_db()
        self.assertFalse(department.is_active)

    def test_department_list_searches_and_filters(self):
        Department.objects.create(name="Neurology")
        Department.objects.create(name="Deleted Cardiology", is_active=False)

        response = self.client.get(
            reverse("department_list"),
            {"q": "neuro"},
        )
        all_active_response = self.client.get(reverse("department_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Neurology")
        self.assertEqual(all_active_response.status_code, 200)
        self.assertContains(all_active_response, "Neurology")
        self.assertNotContains(all_active_response, "Deleted Cardiology")
        self.assertNotContains(response, "Deleted Cardiology")

    def test_deleted_department_cannot_be_edited_or_restored_from_management(self):
        department = Department.objects.create(name="Deleted Department", is_active=False)

        response = self.client.get(
            reverse("department_edit", args=[department.pk])
        )

        self.assertEqual(response.status_code, 404)


class AdminSessionExpiryTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="session-admin@example.test",
            password="test-password",
            role=Role.ADMIN.value,
        )

    def test_admin_login_sets_a_24_hour_session(self):
        response = self.client.post(
            reverse("admin_login"),
            {"email": self.admin.email, "password": "test-password"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session.get_expiry_age(), 24 * 60 * 60)

    def test_admin_activity_slides_session_expiry_forward(self):
        self.client.force_login(self.admin)
        session = self.client.session
        session.set_expiry(30)
        session.save()

        response = self.client.get(reverse("admin_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.session.get_expiry_age(), 24 * 60 * 60)
