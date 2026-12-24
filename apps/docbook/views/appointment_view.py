from uuid import UUID

from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.views import APIView
from django.views import View
from django.shortcuts import redirect, render
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.authentication import SessionAuthentication
from apps.core.utilities.permissions import IsPatient
from apps.core.utilities.authentication import (
    CookieJWTAuthentication,
    DoctorCookieJWTAuthentication,
)
from apps.docbook.serializers.appointment_serializer import AppointmentCreateSerializer, AppointmentReadSerializer
from apps.docbook.services import appointment_services
from apps.docbook.services.patient_appointment_services import (
    release_expired_appointment_holds,
)
from apps.core.utilities.jwt_authentication import JWTRequiredMixin
from apps.core.constants.default_values import Role


class AppointmentBookAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def post(self, request):
        release_expired_appointment_holds()
        serializer = AppointmentCreateSerializer(
            data=request.data,
            context={'request': request}
        )
        serializer.is_valid(raise_exception=True)

        appointment = serializer.save()
        payment_payload = appointment_services.appointment_checkout(appointment)

        return Response(
            {
                "appointment_id": appointment.id,
                "payment": payment_payload,
                "message": "Appointment slot held pending payment."
            },
            status=status.HTTP_201_CREATED
        )

class AppointmentsByDoctorAPIView(APIView):
    authentication_classes = [
        SessionAuthentication,
        DoctorCookieJWTAuthentication,
        CookieJWTAuthentication,
    ]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = request.data

        if request.user.role not in (
            Role.ADMIN.value,
            Role.SUPERUSER.value,
            Role.DOCTOR.value,
            Role.PATIENT.value,
        ):
            return Response(
                {"detail": "You do not have permission to view appointments."},
                status=status.HTTP_403_FORBIDDEN,
            )

        result = appointment_services.get_doctor_grouped_appointments(
            requester=request.user,
            date=data.get("date"),
            start_date=data.get("date_from"),
            end_date=data.get("date_to"),
            doctor_id=data.get("doctor_id"),
            status=data.get("status"),
            sort_by=data.get("sort_by", "start_time"),
            order=data.get("order", "asc"),
        )

        return Response(result, status=status.HTTP_200_OK)


class AppointmentsListView(JWTRequiredMixin, View):
    def get(self, request):
        return render(
            request,
            "enduser/docbook/my_appointments.html",
            {"today": timezone.localdate()},
        )
    

class AppointmentBookView(JWTRequiredMixin, View):
    def get(self, request):
        return render(
            request,
            "enduser/docbook/book_appointment.html",
            {
                "razorpay_key_id": settings.RAZORPAY_TEST_KEY_ID,
                "appointment_hold_minutes": settings.APPOINTMENT_HOLD_MINUTES,
                "payment_cancel_url": reverse(
                    "api-appointment-payment-cancel",
                    kwargs={"pk": UUID(int=0)},
                ),
                "today": timezone.localdate(),
            },
        )


class CheckPrescriptionView(JWTRequiredMixin, View):
    def get(self, request):
        return render(request, "enduser/docbook/check_prescription.html")
