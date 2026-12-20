from django.urls import path
from apps.docbook import views
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination
from rest_framework import status
from apps.accounts.services.patient_services import get_patient
from apps.docbook.models.appointment_model import Appointment
from apps.docbook.models.availability_model import Availability
from apps.core.constants.default_values import AppointmentStatus
from apps.docbook.models.prescriptions_model import Prescription

class AppointmentPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 50


class MineAppointmentsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        patient = get_patient(request.user.id)
        tab = request.query_params.get("status", "upcoming")
        queryset = Appointment.objects.filter(patient=patient).select_related("doctor", "availability")
        if tab == "completed":
            queryset = queryset.filter(appointment_status=AppointmentStatus.COMPLETED.value)
        elif tab == "cancelled":
            queryset = queryset.filter(appointment_status=AppointmentStatus.CANCELLED.value)
        else:
            queryset = queryset.exclude(appointment_status__in=[AppointmentStatus.CANCELLED.value, AppointmentStatus.COMPLETED.value])
        paginator = AppointmentPagination()
        page = paginator.paginate_queryset(queryset, request)
        data = [{
            "id": item.id,
            "doctor": item.doctor.get_full_name(),
            "date": item.availability.date,
            "start_time": item.availability.start_time,
            "status": item.appointment_status,
            "base_fee": item.base_fee,
        } for item in page]
        return paginator.get_paginated_response(data)


class CancelAppointmentAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        patient = get_patient(request.user.id)
        appointment = Appointment.objects.filter(pk=pk, patient=patient).first()
        if not appointment:
            return Response({"detail": "Appointment not found."}, status=status.HTTP_404_NOT_FOUND)
        if appointment.appointment_status in [AppointmentStatus.CANCELLED.value, AppointmentStatus.COMPLETED.value]:
            return Response({"detail": "This appointment cannot be cancelled."}, status=status.HTTP_409_CONFLICT)
        appointment.appointment_status = AppointmentStatus.CANCELLED.value
        appointment.availability.is_available = True
        appointment.availability.save(update_fields=["is_available"])
        appointment.save(update_fields=["appointment_status"])
        return Response({"detail": "Appointment cancelled and slot released."})


class PatientPrescriptionsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        patient = get_patient(request.user.id)
        prescriptions = Prescription.objects.filter(patient=patient).select_related("doctor", "appointment").prefetch_related("fk_prescription_prescriptionitems_prescription_id")
        data = []
        for prescription in prescriptions:
            items = prescription.fk_prescription_prescriptionitems_prescription_id.select_related("medicine")
            data.append({
                "id": prescription.id,
                "doctor": prescription.doctor.get_full_name(),
                "date": prescription.appointment.availability.date,
                "notes": prescription.notes,
                "items": [{
                    "id": item.id,
                    "medicine_id": item.medicine_id,
                    "name": item.medicine.name,
                    "quantity": item.quantity,
                    "dosage": item.dosage,
                    "duration": item.duration,
                } for item in items],
            })
        return Response({"results": data})


class PatientPrescriptionDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        patient = get_patient(request.user.id)
        prescription = Prescription.objects.filter(pk=pk, patient=patient).select_related("doctor", "appointment").prefetch_related("fk_prescription_prescriptionitems_prescription_id").first()
        if not prescription:
            return Response({"detail": "Prescription not found."}, status=status.HTTP_404_NOT_FOUND)
        items = prescription.fk_prescription_prescriptionitems_prescription_id.select_related("medicine")
        return Response({
            "id": prescription.id,
            "doctor": prescription.doctor.get_full_name(),
            "date": prescription.appointment.availability.date,
            "notes": prescription.notes,
            "items": [{"medicine_id": item.medicine_id, "name": item.medicine.name, "quantity": item.quantity, "dosage": item.dosage, "duration": item.duration} for item in items],
        })

urlpatterns = [
    path("prescriptions/", PatientPrescriptionsAPIView.as_view(), name="api-patient-prescriptions"),
    path("prescriptions/<int:pk>/", PatientPrescriptionDetailAPIView.as_view(), name="api-patient-prescription-detail"),
    path("appointments/mine/", MineAppointmentsAPIView.as_view(), name="api-appointments-mine"),
    path("appointments/<int:pk>/cancel/", CancelAppointmentAPIView.as_view(), name="api-appointment-cancel"),
    # Availability
    path('availability/create/', views.AvailabilityCreateAPIView.as_view(), name='admin-availability-create'),

    # {
    # "doctor": 1,
    # "date": "2026-01-22",
    # "start_time": "14:00:00",
    # "end_time": "14:30:00"
    # }
    
    
    # Appointments
    path('appointments/book/', views.AppointmentBookAPIView.as_view(), name='admin-appointment-book'),
    path('appointments/', views.AppointmentsByDoctorAPIView.as_view(), name='api_appointments'),
    
    # {
    #  "appointment_type": 1,
    #  "availability": 12,
    #  "patient": 5,
    #  "doctor": 3,
    #  "notes": "Patient has recurring headache and mild fever"
    # }

]


  
