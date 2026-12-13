from uuid import uuid4

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.admin_panel.forms import DepartmentForm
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
