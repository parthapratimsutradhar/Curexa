from rest_framework.permissions import IsAuthenticated
from rest_framework.authentication import SessionAuthentication
from apps.core.utilities.permissions import RolePermission
from apps.core.constants.default_values import Role
from apps.core.utilities.authentication import (
    CookieJWTAuthentication,
    DoctorCookieJWTAuthentication,
)
from apps.docbook.serializers.availability_serializer import AvailabilityCreateSerializer
from apps.docbook.services import availability_services
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.shortcuts import get_object_or_404
from apps.doctors.models.doctorprofile_model import DoctorProfile


class AvailabilityCreateAPIView(APIView):
    authentication_classes = [
        SessionAuthentication,
        DoctorCookieJWTAuthentication,
        CookieJWTAuthentication,
    ]
    permission_classes = [IsAuthenticated, RolePermission]
    allowed_roles = [Role.ADMIN.value, Role.DOCTOR.value]

    def post(self, request):
        serializer = AvailabilityCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        doctor_profile = serializer.validated_data['doctor']
        if request.user.role == Role.DOCTOR.value:
            own_profile = get_object_or_404(
                DoctorProfile,
                doctor=request.user,
            )
            if doctor_profile.id != own_profile.id:
                return Response(
                    {"detail": "Doctors can only manage their own availability."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            doctor_profile = own_profile

        availability = availability_services.create_availability(
            doctor=doctor_profile,
            date=serializer.validated_data['date'],
            start_time=serializer.validated_data['start_time'],
            end_time=serializer.validated_data['end_time'],
        )

        return Response(
            {
                "id": availability.id,
                "message": "Availability created successfully"
            },
            status=status.HTTP_201_CREATED
        )
