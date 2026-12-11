from django.urls import path, include
from rest_framework.routers import DefaultRouter
from apps.admin_panel import views

router = DefaultRouter()


urlpatterns = [
    path("admin/schedule/", views.AdminScheduleDataAPIView.as_view(), name="api_admin_schedule"),
    path("admin/availability-slots/", views.AdminAvailabilitySlotAPIView.as_view(), name="api_admin_availability_create"),
    path("admin/availability-slots/<int:pk>/", views.AdminAvailabilitySlotAPIView.as_view(), name="api_admin_availability_detail"),
    path("admin/appointments/", views.AdminAppointmentDataAPIView.as_view(), name="api_admin_appointments"),
    path("admin/appointments/<int:pk>/", views.AdminAppointmentDetailAPIView.as_view(), name="api_admin_appointment_detail"),
    path('', include(router.urls)),
]
