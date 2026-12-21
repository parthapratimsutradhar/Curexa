from uuid import UUID

from django.urls import path
from apps.docbook import views
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.db.models import Exists, OuterRef
from django.db.models import Q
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
from apps.docbook.services.patient_appointment_services import (
    release_appointment_hold,
    release_expired_appointment_holds,
)
from apps.core.constants.default_values import Role
from apps.doctors.models import DoctorProfile

class AppointmentPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 50


class PatientDoctorPagination(PageNumberPagination):
    page_size = 8
    page_size_query_param = "page_size"
    max_page_size = 40


class PatientDoctorCatalogAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        doctors = DoctorProfile.objects.select_related(
            "doctor",
            "specialization",
            "specialization__department",
        ).prefetch_related(
            "fk_qualifications_doctor_profile_doctor_id",
        ).filter(
            doctor__is_active=True,
            doctor__role=Role.DOCTOR.value,
        )
        specializations = list(
            doctors.exclude(specialization__isnull=True)
            .order_by("specialization__name")
            .values_list("specialization__name", flat=True)
            .distinct()
        )
        departments = list(
            doctors.exclude(specialization__department__isnull=True)
            .order_by("specialization__department__name")
            .values_list("specialization__department__name", flat=True)
            .distinct()
        )
        search = request.query_params.get("search", "").strip()
        specialization = request.query_params.get("specialization", "").strip()
        department = request.query_params.get("department", "").strip()
        doctor_id = request.query_params.get("doctor_id")
        if doctor_id:
            try:
                doctor_id = UUID(doctor_id)
            except ValueError:
                return Response(
                    {"detail": "A valid doctor_id is required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            doctors = doctors.filter(pk=doctor_id)
        for search_term in search.split():
            doctors = doctors.filter(
                Q(doctor__first_name__icontains=search_term)
                | Q(doctor__last_name__icontains=search_term)
                | Q(specialization__name__icontains=search_term)
                | Q(specialization__department__name__icontains=search_term)
            )
        if specialization:
            doctors = doctors.filter(specialization__name=specialization)
        if department:
            doctors = doctors.filter(specialization__department__name=department)

        paginator = PatientDoctorPagination()
        page = paginator.paginate_queryset(doctors.order_by("doctor__first_name", "doctor__last_name"), request)
        results = []
        for doctor in page:
            picture = doctor.profile_picture
            if isinstance(picture, list):
                picture = picture[0] if picture else ""
            results.append({
                "id": str(doctor.id),
                "name": doctor.doctor.get_full_name(),
                "specialization": doctor.specialization.name if doctor.specialization else "",
                "department": (
                    doctor.specialization.department.name
                    if doctor.specialization and doctor.specialization.department
                    else ""
                ),
                "experience_years": doctor.experience_years,
                "consultation_fee": str(doctor.consultation_fee),
                "bio": doctor.bio or "",
                "profile_picture": picture or "",
                "qualifications": [
                    {
                        "degree": item.degree,
                        "institution": item.institution,
                    }
                    for item in doctor.fk_qualifications_doctor_profile_doctor_id.all()
                ],
            })
        response = paginator.get_paginated_response(results)
        response.data["specializations"] = specializations
        response.data["departments"] = departments
        response.data["page"] = paginator.page.number
        response.data["pages"] = paginator.page.paginator.num_pages
        return response


class PatientAvailabilitySlotsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        release_expired_appointment_holds()
        doctor_id = request.query_params.get("doctor_id")
        requested_date = request.query_params.get("date")
        if not doctor_id or not requested_date or not parse_date(requested_date):
            return Response(
                {"detail": "A valid doctor_id and date are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            doctor_id = UUID(doctor_id)
        except ValueError:
            return Response(
                {"detail": "A valid doctor_id and date are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        slots = Availability.objects.select_related(
            "doctor",
            "doctor__doctor",
            "doctor__specialization",
        ).annotate(
            has_appointment=Exists(
                Appointment.objects.filter(
                    availability_id=OuterRef("pk"),
                    is_active=True,
                ).exclude(appointment_status=AppointmentStatus.CANCELLED.value)
            )
        ).filter(
            doctor_id=doctor_id,
            date=requested_date,
        ).order_by("start_time")

        today = timezone.localdate()
        current_time = timezone.localtime().time()
        results = []
        for slot in slots:
            is_past = slot.date < today or (
                slot.date == today and slot.start_time and slot.start_time <= current_time
            )
            on_leave = slot.is_leave or Availability.objects.filter(
                doctor=slot.doctor,
                date=slot.date,
                is_active=True,
                is_leave=True,
            ).exists()
            is_available = (
                slot.is_active
                and slot.is_available
                and not on_leave
                and not slot.has_appointment
                and not is_past
                and slot.doctor.doctor.is_active
            )
            results.append({
                "id": str(slot.id),
                "date": slot.date.isoformat(),
                "start_time": slot.start_time.strftime("%H:%M") if slot.start_time else "",
                "end_time": slot.end_time.strftime("%H:%M") if slot.end_time else "",
                "is_available": is_available,
                "is_booked": slot.has_appointment,
                "is_leave": on_leave,
            })
        return Response({"results": results})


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


class FailAppointmentPaymentAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        patient = get_patient(request.user.id)
        if not Appointment.objects.filter(pk=pk, patient=patient).exists():
            return Response({"detail": "Appointment not found."}, status=status.HTTP_404_NOT_FOUND)
        released = release_appointment_hold(
            appointment_id=pk,
            patient=patient,
        )
        if not released:
            return Response(
                {"detail": "This appointment payment hold is no longer active."},
                status=status.HTTP_409_CONFLICT,
            )
        return Response({"detail": "Payment was not completed; the slot has been released."})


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
    path("patient/doctors/", PatientDoctorCatalogAPIView.as_view(), name="api-patient-doctors"),
    path("availability/slots/", PatientAvailabilitySlotsAPIView.as_view(), name="api-patient-availability-slots"),
    path("prescriptions/", PatientPrescriptionsAPIView.as_view(), name="api-patient-prescriptions"),
    path("prescriptions/<int:pk>/", PatientPrescriptionDetailAPIView.as_view(), name="api-patient-prescription-detail"),
    path("appointments/mine/", MineAppointmentsAPIView.as_view(), name="api-appointments-mine"),
    path("appointments/<uuid:pk>/cancel/", CancelAppointmentAPIView.as_view(), name="api-appointment-cancel"),
    path("appointments/<uuid:pk>/payment-cancel/", FailAppointmentPaymentAPIView.as_view(), name="api-appointment-payment-cancel"),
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


  
