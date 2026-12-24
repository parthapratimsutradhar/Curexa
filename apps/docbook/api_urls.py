from datetime import timedelta
from uuid import UUID

from django.conf import settings
from django.urls import path
from apps.docbook import views
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.db.models import Exists, OuterRef, Q, Subquery
from django.db import transaction
from django.urls import reverse
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from apps.core.utilities.permissions import IsPatient
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination
from rest_framework import serializers, status
from apps.accounts.services.patient_services import get_patient
from apps.docbook.models.appointment_model import Appointment
from apps.docbook.models.availability_model import Availability
from apps.core.constants.default_values import AppointmentStatus, AppointmentType
from apps.docbook.models.prescriptions_model import Prescription
from apps.medistore.models import Cart, CartItem, Inventory
from apps.medistore.services import cart_services
from apps.docbook.services.patient_appointment_services import (
    appointment_start_datetime,
    cancel_patient_appointment,
    release_appointment_hold,
    release_expired_appointment_holds,
    reschedule_patient_appointment,
)
from apps.core.constants.default_values import PaymentStatus, Role
from apps.doctors.models import DoctorProfile
from apps.orders.models import Payment

class AppointmentPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 50


class PatientDoctorPagination(PageNumberPagination):
    page_size = 8
    page_size_query_param = "page_size"
    max_page_size = 40


class PatientPrescriptionPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 50


class PatientDoctorCatalogAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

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
    permission_classes = [IsAuthenticated, IsPatient]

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
    permission_classes = [IsAuthenticated, IsPatient]

    def get(self, request):
        release_expired_appointment_holds()
        patient = get_patient(request.user.id)
        tab = request.query_params.get("status", "upcoming")
        if tab not in ("upcoming", "completed", "cancelled"):
            return Response(
                {"detail": "Choose upcoming, completed, or cancelled appointments."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        queryset = Appointment.objects.filter(patient=patient).select_related(
            "doctor",
            "doctor__doctor",
            "doctor__specialization",
            "doctor__specialization__department",
            "availability",
            "fk_appointment_invoices_appointment_id",
        ).annotate(
            has_prescription=Exists(
                Prescription.objects.filter(appointment_id=OuterRef("pk"))
            ),
            prescription_id=Subquery(
                Prescription.objects.filter(
                    appointment_id=OuterRef("pk")
                ).values("pk")[:1]
            ),
            has_pending_payment=Exists(
                Payment.objects.filter(
                    invoice__appointment_id=OuterRef("pk"),
                    status=PaymentStatus.PENDING.value,
                )
            ),
        )
        requested_appointment_id = request.query_params.get("appointment_id")
        if requested_appointment_id:
            try:
                requested_appointment_id = UUID(requested_appointment_id)
            except (TypeError, ValueError):
                return Response(
                    {"detail": "Appointment ID must be a UUID."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            queryset = queryset.filter(pk=requested_appointment_id)
        if tab == "completed":
            queryset = queryset.filter(appointment_status=AppointmentStatus.COMPLETED.value)
        elif tab == "cancelled":
            queryset = queryset.filter(appointment_status=AppointmentStatus.CANCELLED.value)
        else:
            queryset = queryset.exclude(
                appointment_status__in=[
                    AppointmentStatus.CANCELLED.value,
                    AppointmentStatus.COMPLETED.value,
                ]
            )
        ordering = (
            ("availability__date", "availability__start_time")
            if tab == "upcoming"
            else ("-availability__date", "-availability__start_time")
        )
        queryset = queryset.order_by(*ordering)
        paginator = AppointmentPagination()
        page = paginator.paginate_queryset(queryset, request)
        now = timezone.now()
        data = []
        for item in page:
            invoice = getattr(
                item,
                "fk_appointment_invoices_appointment_id",
                None,
            )
            appointment_start = appointment_start_datetime(item)
            can_change = (
                item.appointment_status
                in (
                    AppointmentStatus.PENDING_PAYMENT.value,
                    AppointmentStatus.SCHEDULED.value,
                    AppointmentStatus.CONFIRMED.value,
                )
                and appointment_start is not None
                and now < appointment_start - timedelta(
                    hours=settings.APPOINTMENT_CANCELLATION_CUTOFF_HOURS
                )
            )
            doctor_profile = item.doctor
            picture = doctor_profile.profile_picture
            if isinstance(picture, list):
                picture = picture[0] if picture else ""
            response_item = {
                "id": str(item.id),
                "doctor": {
                    "id": str(doctor_profile.id),
                    "name": item.doctor.doctor.get_full_name(),
                    "specialization": (
                        doctor_profile.specialization.name
                        if doctor_profile.specialization
                        else ""
                    ),
                    "department": (
                        doctor_profile.specialization.department.name
                        if doctor_profile.specialization
                        and doctor_profile.specialization.department
                        else ""
                    ),
                    "profile_picture": picture or "",
                },
                "date": item.availability.date.isoformat(),
                "start_time": (
                    item.availability.start_time.strftime("%H:%M")
                    if item.availability.start_time
                    else ""
                ),
                "end_time": (
                    item.availability.end_time.strftime("%H:%M")
                    if item.availability.end_time
                    else ""
                ),
                "status": item.appointment_status,
                "appointment_type": item.appointment_type,
                "base_fee": str(item.base_fee),
                "notes": item.notes or "",
                "is_paid": bool(invoice and invoice.is_paid),
                "refund_requested": item.refund_requested,
                "can_cancel": bool(can_change),
                "can_reschedule": bool(
                    can_change
                    and item.appointment_status
                    in (
                        AppointmentStatus.SCHEDULED.value,
                        AppointmentStatus.CONFIRMED.value,
                    )
                    and not item.has_pending_payment
                ),
                "prescription_id": (
                    str(item.prescription_id)
                    if item.has_prescription
                    and item.appointment_status == AppointmentStatus.COMPLETED.value
                    else None
                ),
            }
            if (
                item.appointment_type
                == AppointmentType.VIDEO_CONSULTATION.value
                and item.join_url
            ):
                response_item["join_url"] = item.join_url
            data.append(response_item)
        return paginator.get_paginated_response(data)


class CancelAppointmentAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def post(self, request, pk):
        patient = get_patient(request.user.id)
        if not Appointment.objects.filter(pk=pk, patient=patient).exists():
            return Response({"detail": "Appointment not found."}, status=status.HTTP_404_NOT_FOUND)
        release_expired_appointment_holds()
        result = cancel_patient_appointment(
            appointment_id=pk,
            patient=patient,
        )
        if result is None:
            return Response({"detail": "Appointment not found."}, status=status.HTTP_404_NOT_FOUND)
        detail = "Appointment cancelled and slot released."
        if result["refund_requested"]:
            detail = "Appointment cancelled. Refund handled by support."
        return Response({
            "detail": detail,
            "refund_requested": result["refund_requested"],
        })


class RescheduleAppointmentSerializer(serializers.Serializer):
    availability_id = serializers.UUIDField()


class RescheduleAppointmentAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def post(self, request, pk):
        patient = get_patient(request.user.id)
        if not Appointment.objects.filter(pk=pk, patient=patient).exists():
            return Response(
                {"detail": "Appointment not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        serializer = RescheduleAppointmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        appointment = reschedule_patient_appointment(
            appointment_id=pk,
            patient=patient,
            new_availability_id=serializer.validated_data["availability_id"],
        )
        if appointment is None:
            return Response(
                {"detail": "Appointment not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        slot = appointment.availability
        return Response({
            "detail": "Appointment rescheduled.",
            "id": str(appointment.id),
            "date": slot.date.isoformat(),
            "start_time": slot.start_time.strftime("%H:%M"),
            "end_time": slot.end_time.strftime("%H:%M"),
        })


class FailAppointmentPaymentAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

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
    permission_classes = [IsAuthenticated, IsPatient]

    def get(self, request):
        patient = get_patient(request.user.id)
        prescriptions = Prescription.objects.filter(
            patient=patient,
            is_active=True,
        ).select_related(
            "doctor__doctor",
            "appointment__availability",
        ).prefetch_related(
            "fk_prescription_prescriptionitems_prescription_id__medicine",
        ).order_by("-created_at", "-id")
        query = request.query_params.get("search", "").strip()
        if query:
            prescriptions = prescriptions.filter(
                Q(doctor__doctor__first_name__icontains=query)
                | Q(doctor__doctor__last_name__icontains=query)
                | Q(fk_prescription_prescriptionitems_prescription_id__medicine__name__icontains=query)
            ).distinct()
        for parameter, lookup in (("date_from", "created_at__date__gte"), ("date_to", "created_at__date__lte")):
            value = request.query_params.get(parameter)
            if value:
                parsed = parse_date(value)
                if not parsed:
                    return Response(
                        {"detail": f"{parameter} must be an ISO date."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                prescriptions = prescriptions.filter(**{lookup: parsed})

        paginator = PatientPrescriptionPagination()
        page = paginator.paginate_queryset(prescriptions, request, view=self)
        return paginator.get_paginated_response([
            self._summary(prescription) for prescription in page
        ])

    @staticmethod
    def _summary(prescription):
        appointment = prescription.appointment
        return {
            "id": str(prescription.id),
            "doctor": prescription.doctor.doctor.get_full_name(),
            "date": appointment.availability.date.isoformat(),
            "issue_date": timezone.localtime(prescription.created_at).date().isoformat(),
            "valid_until": prescription.valid_until.isoformat() if prescription.valid_until else None,
            "notes": prescription.notes or "",
            "appointment_id": str(appointment.id),
            "appointment_url": (
                f"{reverse('appointments')}?status=completed"
                f"&appointment_id={appointment.id}"
                f"#appointment-{appointment.id}"
            ),
            "item_count": len(prescription.fk_prescription_prescriptionitems_prescription_id.all()),
        }


class PatientPrescriptionDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def get(self, request, pk):
        patient = get_patient(request.user.id)
        prescription = Prescription.objects.filter(
            pk=pk,
            patient=patient,
            is_active=True,
        ).select_related(
            "doctor__doctor",
            "appointment__availability",
        ).prefetch_related(
            "fk_prescription_prescriptionitems_prescription_id__medicine",
        ).first()
        if not prescription:
            return Response({"detail": "Prescription not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(self._detail(prescription))

    @staticmethod
    def _detail(prescription):
        items = prescription.fk_prescription_prescriptionitems_prescription_id.select_related(
            "medicine",
        ).order_by("created_at", "id")
        return {
            **PatientPrescriptionsAPIView._summary(prescription),
            "notes": prescription.notes or "",
            "items": [{
                "id": str(item.id),
                "medicine_id": str(item.medicine_id),
                "name": item.medicine.name,
                "quantity": item.quantity,
                "dosage": item.dosage or "",
                "frequency": "",
                "duration": item.duration or "",
                "instructions": item.notes or "",
            } for item in items],
        }


class PatientPrescriptionOrderMedicinesAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    @transaction.atomic
    def post(self, request, pk):
        patient = get_patient(request.user.id)
        prescription = Prescription.objects.filter(
            pk=pk,
            patient=patient,
            is_active=True,
        ).first()
        if not prescription:
            return Response({"detail": "Prescription not found."}, status=status.HTTP_404_NOT_FOUND)

        cart = cart_services.get_or_create_cart(patient)
        cart = Cart.objects.select_for_update().get(pk=cart.pk)
        added = []
        out_of_stock = []
        unavailable = []
        items = prescription.fk_prescription_prescriptionitems_prescription_id.select_related(
            "medicine",
            "medicine__inventory",
        ).order_by("created_at", "id")
        for prescribed_item in items:
            medicine = prescribed_item.medicine
            result = {"medicine_id": str(medicine.id), "name": medicine.name}
            if not medicine.is_active:
                unavailable.append(result)
                continue
            inventory = Inventory.objects.select_for_update().filter(
                medicine=medicine,
            ).first()
            cart_item = CartItem.objects.select_for_update().filter(
                cart=cart,
                medicine=medicine,
                is_active=True,
            ).first()
            cart_quantity = cart_item.quantity if cart_item else 0
            available_quantity = inventory.quantity if inventory else 0
            if available_quantity <= cart_quantity:
                out_of_stock.append({
                    **result,
                    "available_quantity": available_quantity,
                })
                continue
            cart_services.add_item(patient, medicine, 1)
            added.append({**result, "quantity_added": 1})

        return Response({
            "added": added,
            "out_of_stock": out_of_stock,
            "unavailable": unavailable,
            "needs_confirmation": [],
            "unmatched": [],
            "cart": cart_services.get_cart_details(patient),
        })

urlpatterns = [
    path("patient/doctors/", PatientDoctorCatalogAPIView.as_view(), name="api-patient-doctors"),
    path("availability/slots/", PatientAvailabilitySlotsAPIView.as_view(), name="api-patient-availability-slots"),
    path("prescriptions/", PatientPrescriptionsAPIView.as_view(), name="api-patient-prescriptions"),
    path("prescriptions/<uuid:pk>/", PatientPrescriptionDetailAPIView.as_view(), name="api-patient-prescription-detail"),
    path("prescriptions/<uuid:pk>/order-medicines/", PatientPrescriptionOrderMedicinesAPIView.as_view(), name="api-patient-prescription-order-medicines"),
    path("appointments/mine/", MineAppointmentsAPIView.as_view(), name="api-appointments-mine"),
    path("appointments/<uuid:pk>/cancel/", CancelAppointmentAPIView.as_view(), name="api-appointment-cancel"),
    path("appointments/<uuid:pk>/reschedule/", RescheduleAppointmentAPIView.as_view(), name="api-appointment-reschedule"),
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


  
