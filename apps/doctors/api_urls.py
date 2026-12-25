from django.urls import path, include
from apps.doctors import views
from apps.doctors.views import doctor_portal_api
from rest_framework.routers import DefaultRouter

router = DefaultRouter()


urlpatterns = [
    path('', include(router.urls)),

    path("doctors/", views.doctor_list_api, name="doctor_list_api"),
    path(
        "doctor/appointments/",
        doctor_portal_api.DoctorAppointmentsAPIView.as_view(),
        name="doctor_appointments_api",
    ),
    path(
        "doctor/appointments/<uuid:appointment_id>/complete/",
        doctor_portal_api.CompleteDoctorAppointmentAPIView.as_view(),
        name="doctor_appointment_complete_api",
    ),
    path(
        "doctor/availability/",
        doctor_portal_api.DoctorAvailabilityListCreateAPIView.as_view(),
        name="doctor_availability_api",
    ),
    path(
        "doctor/availability/<uuid:availability_id>/",
        doctor_portal_api.DoctorAvailabilityDetailAPIView.as_view(),
        name="doctor_availability_detail_api",
    ),
    path(
        "doctor/prescriptions/",
        doctor_portal_api.DoctorPrescriptionCreateAPIView.as_view(),
        name="doctor_prescription_create_api",
    ),
    path(
        "doctor/appointments/<uuid:appointment_id>/prescription/",
        doctor_portal_api.DoctorAppointmentPrescriptionAPIView.as_view(),
        name="doctor_appointment_prescription_api",
    ),
    path(
        "doctor/earnings/",
        doctor_portal_api.DoctorEarningsAPIView.as_view(),
        name="doctor_earnings_api",
    ),
    path(
        "doctor/profile/",
        doctor_portal_api.DoctorProfileUpdateAPIView.as_view(),
        name="doctor_profile_update_api",
    ),
]
