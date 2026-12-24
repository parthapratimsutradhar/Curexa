import logging

from django.views import View
from django.shortcuts import redirect, render
from django.contrib import messages
from apps.accounts.services import patient_services, user_services
from apps.accounts.models.patientprofile_model import PatientProfile
from apps.accounts.models.users_model import User
from apps.accounts.forms import PatientProfileForm
from apps.accounts.patient_login_proof import (
    PATIENT_LOGIN_SESSION_KEY,
    PatientLoginProofClaimUnavailable,
    consume_patient_login_proof,
)
from apps.core.constants.default_values import Role
# Api Configuration
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework_simplejwt.tokens import RefreshToken
from apps.accounts.serializers.patient_serializer import PatientResolveSerializer
from apps.core.services.util_services import full_name
from google.auth.exceptions import GoogleAuthError, TransportError
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
from django.conf import settings
from django.views.decorators.csrf import csrf_protect
from django.utils.decorators import method_decorator
from apps.core.utilities.authentication import CookieJWTAuthentication
from apps.core.utilities.permissions import IsPatient
from apps.core.utilities.auth_cookies import (
    delete_auth_cookie,
    set_auth_cookie,
)
from apps.core.utilities.jwt_tokens import blacklist_refresh_token_for_role

logger = logging.getLogger(__name__)


@method_decorator(csrf_protect, name="dispatch")
class GoogleLoginAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        credential = request.data.get("credential")

        if not isinstance(credential, str) or not credential.strip():
            return Response(
                {"detail": "Missing credential"},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not settings.GOOGLE_CLIENT_ID:
            return Response(
                {"detail": "Google sign-in is not configured."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        try:
            info = id_token.verify_oauth2_token(
                credential.strip(),
                google_requests.Request(),
                settings.GOOGLE_CLIENT_ID,
                clock_skew_in_seconds=10,
            )
        except TransportError as error:
            logger.warning(
                "Google ID-token verification is unavailable: %s",
                type(error).__name__,
            )
            return Response(
                {"detail": "Google sign-in is temporarily unavailable. Please try again."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except (GoogleAuthError, ValueError):
            return Response(
                {"detail": "Invalid Google token"},
                status=status.HTTP_400_BAD_REQUEST
            )

        email = info.get("email")
        if info.get("email_verified") is not True:
            return Response(
                {"detail": "Google email not verified"},
                status=status.HTTP_400_BAD_REQUEST
            )
        if not isinstance(email, str) or not email.strip():
            return Response(
                {"detail": "Google token did not include an email address."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        email = email.strip()
        display_name = info.get("name", "")
        if not isinstance(display_name, str):
            display_name = ""
        avatar = info.get("picture")

        name_parts = display_name.split()
        first_name = name_parts[0] if name_parts else ""
        last_name = " ".join(name_parts[1:])

        user, created = User.objects.get_or_create(
            email=email,
            defaults={
                "first_name": first_name,
                "last_name": last_name,
                "role": Role.PATIENT.value,
            }
        )

        # Always enforce patient role
        if user.role != Role.PATIENT.value:
            return Response(
                {
                    "detail": (
                        "This Google account is not registered as a patient. "
                        "Please use the sign-in page for your account type."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        if not user.is_active:
            return Response(
                {"detail": "This patient account is inactive."},
                status=status.HTTP_403_FORBIDDEN,
            )

        profile, _ = PatientProfile.objects.get_or_create(patient=user)

        if created:
            user.set_unusable_password()
            user.save()

        if (first_name or last_name) and (not profile.patient.first_name and not profile.patient.last_name):
            profile.patient.first_name = first_name
            profile.patient.last_name = last_name
            profile.patient.save(update_fields=['first_name', 'last_name'])

        if avatar and not profile.profile_picture:
            profile.profile_picture = avatar
            profile.save()

        refresh = RefreshToken.for_user(user)

        response = Response(
            {
                "status": "success",
                "user": {
                    "email": user.email,
                    "name": user.get_full_name(),
                    "role": user.role,
                }
            },
            status=status.HTTP_200_OK
        )

        set_auth_cookie(
            response,
            request,
            "access_token",
            str(refresh.access_token),
            30 * 60,
        )

        set_auth_cookie(
            response,
            request,
            "refresh_token",
            str(refresh),
            7 * 24 * 60 * 60,
        )

        return response

@method_decorator(csrf_protect, name="dispatch")
class PatientResolveAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PatientResolveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        login_proof = request.session.get(PATIENT_LOGIN_SESSION_KEY)
        try:
            proof_consumed = consume_patient_login_proof(
                login_proof,
                serializer.validated_data["email"],
            )
        except PatientLoginProofClaimUnavailable:
            return Response(
                {"detail": "Patient login verification is temporarily unavailable."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if not proof_consumed:
            return Response(
                {
                    "detail": (
                        "Verify the one-time code sent to this email before signing in."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        request.session.pop(PATIENT_LOGIN_SESSION_KEY, None)
        request.session.cycle_key()

        user, created = serializer.save()

        refresh = RefreshToken.for_user(user)

        response = Response(
            {
                "status": "success",
                "is_new_user": created,
                "user": {
                    "public_id": user.short_public_id,
                    "name":full_name(user.first_name,user.middle_name,user.last_name),
                    "email": user.email,
                    "role": user.role
                }
            },
            status=status.HTTP_200_OK
        )

        set_auth_cookie(
            response,
            request,
            "access_token",
            str(refresh.access_token),
            30 * 60,
        )

        set_auth_cookie(
            response,
            request,
            "refresh_token",
            str(refresh),
            7 * 24 * 60 * 60,
        )

        return response

from apps.core.utilities.jwt_authentication import JWTRequiredMixin


class ProfileView(JWTRequiredMixin, View):
    def get(self, request):
        patient = patient_services.get_patient(request.user.id)
        return render(request, "enduser/accounts/profile.html", {"patient": patient})
    
class EditProfileView(JWTRequiredMixin, View):
    def get(self, request):
        patient = patient_services.get_patient(request.user.id)
        return render(
            request,
            "enduser/accounts/edit_profile.html",
            {"patient": patient, "form": PatientProfileForm(instance=patient)},
        )

    def post(self, request):
        patient = patient_services.get_patient(request.user.id)
        form = PatientProfileForm(request.POST, request.FILES, instance=patient)
        if not form.is_valid():
            return render(
                request,
                "enduser/accounts/edit_profile.html",
                {"patient": patient, "form": form},
                status=400,
            )
        form.save()
        messages.success(request, "Your profile was updated.")
        return redirect("patient_profile")
    
    
class MeAPIView(APIView):
    authentication_classes = [CookieJWTAuthentication]

    permission_classes = [IsAuthenticated, IsPatient]

    def get(self, request):
        user = request.user
        return Response({
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "role": user.role,
        })
    


@method_decorator(csrf_protect, name="dispatch")
class LogoutAPIView(APIView):
    authentication_classes = []   # 🚫 no auth
    permission_classes = [AllowAny]

    def post(self, request):
        refresh_tokens = []
        body_refresh_token = (
            request.data.get("refresh")
            if hasattr(request.data, "get")
            else None
        )
        for token in (body_refresh_token, request.COOKIES.get("refresh_token")):
            if isinstance(token, str) and token and token not in refresh_tokens:
                refresh_tokens.append(token)
        for token in refresh_tokens:
            blacklist_refresh_token_for_role(token, Role.PATIENT.value)
        request.session.pop(PATIENT_LOGIN_SESSION_KEY, None)
        response = Response({"detail": "Logged out"})
        delete_auth_cookie(response, request, "access_token")
        delete_auth_cookie(response, request, "refresh_token")
        return response
