from datetime import timedelta

from django.views import View
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.contrib.auth import authenticate
from django.conf import settings
from apps.core.utilities.otp_service import send_otp_code, verify_otp_code
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView
from rest_framework.response import Response
from apps.accounts.models import User
from apps.accounts.patient_login_proof import (
    PATIENT_LOGIN_SESSION_KEY,
    sign_patient_login_proof,
)
from apps.core.constants.default_values import Role
from apps.core.utilities.auth_cookies import (
    delete_auth_cookie,
    set_auth_cookie,
)
from apps.core.utilities.jwt_tokens import (
    blacklist_refresh_token_for_role,
    get_refresh_token_and_user,
)


class DoctorRefreshToken(RefreshToken):
    lifetime = timedelta(days=1)


class DoctorTokenRefreshSerializer(TokenRefreshSerializer):
    token_class = DoctorRefreshToken


@method_decorator(csrf_protect, name="dispatch")
class RoleBoundCookieTokenRefreshView(TokenRefreshView):
    expected_role = None
    access_cookie_name = "access_token"
    refresh_cookie_name = "refresh_token"
    refresh_token_lifetime = None

    def get_serializer(self, *args, **kwargs):
        data = kwargs.get("data")
        if data is not None and not data.get("refresh"):
            data = data.copy()
            data["refresh"] = self.request.COOKIES.get(self.refresh_cookie_name)
            kwargs["data"] = data
        return super().get_serializer(*args, **kwargs)

    def _refresh_belongs_to_expected_role(self, refresh_token):
        refresh, user = get_refresh_token_and_user(refresh_token)
        return (
            refresh is not None
            and user.is_active
            and user.role == self.expected_role
        )

    def post(self, request, *args, **kwargs):
        refresh_token = request.data.get("refresh") or request.COOKIES.get(
            self.refresh_cookie_name
        )
        used_refresh_cookie = not request.data.get("refresh")
        if (
            refresh_token
            and not self._refresh_belongs_to_expected_role(refresh_token)
        ):
            return Response(
                {"detail": "Refresh token is not valid for this account."},
                status=401,
            )

        response = super().post(request, *args, **kwargs)
        if response.status_code != 200 or not used_refresh_cookie:
            return response

        access_token = response.data.pop("access")
        refresh_token = response.data.pop(
            "refresh", request.COOKIES.get(self.refresh_cookie_name)
        )
        response.data = {"detail": "Token refreshed."}

        set_auth_cookie(
            response,
            request,
            self.access_cookie_name,
            access_token,
            int(api_settings.ACCESS_TOKEN_LIFETIME.total_seconds()),
        )
        if refresh_token:
            refresh_lifetime = (
                self.refresh_token_lifetime
                or api_settings.REFRESH_TOKEN_LIFETIME
            )
            set_auth_cookie(
                response,
                request,
                self.refresh_cookie_name,
                refresh_token,
                int(refresh_lifetime.total_seconds()),
            )
        return response


class LoginView(View):
    def get(self, request):
        google_client_id = settings.GOOGLE_CLIENT_ID
        return render(request, "auth/login.html", {"GOOGLE_CLIENT_ID": google_client_id})


@method_decorator(csrf_protect, name="dispatch")
class LogoutView(View):
    def post(self, request):
        refresh_token = request.COOKIES.get("refresh_token")
        if refresh_token:
            blacklist_refresh_token_for_role(refresh_token, Role.PATIENT.value)
        request.session.pop(PATIENT_LOGIN_SESSION_KEY, None)
        response = redirect('home')
        delete_auth_cookie(response, request, "access_token")
        delete_auth_cookie(response, request, "refresh_token")
        return response


class CookieTokenRefreshView(RoleBoundCookieTokenRefreshView):
    expected_role = Role.PATIENT.value


class DoctorCookieTokenRefreshView(RoleBoundCookieTokenRefreshView):
    expected_role = Role.DOCTOR.value
    access_cookie_name = "doctor_access_token"
    refresh_cookie_name = "doctor_refresh_token"
    refresh_token_lifetime = DoctorRefreshToken.lifetime
    serializer_class = DoctorTokenRefreshSerializer


class DoctorLoginView(View):
    def get(self, request):
        requested_path = request.GET.get("next", "")
        redirect_url = (
            requested_path
            if url_has_allowed_host_and_scheme(
                requested_path,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            )
            else reverse("doctor_appointment_management")
        )
        return render(
            request,
            "enduser(doctors)/doctor_login.html",
            {"redirect_url": redirect_url},
        )

    def post(self, request):
        identifier = request.POST.get("emailId", "").strip()
        password = request.POST.get("password", "")

        user = User.objects.filter(email__iexact=identifier).first()
        if user is None:
            user = User.objects.filter(public_id__iexact=identifier).first()

        authenticated_user = (
            authenticate(request, username=user.email, password=password)
            if user is not None
            else None
        )
        if (
            authenticated_user is None
            or authenticated_user.role != Role.DOCTOR.value
        ):
            return JsonResponse(
                {"detail": "Invalid doctor ID/email or password."},
                status=401,
            )

        refresh = DoctorRefreshToken.for_user(authenticated_user)
        response = JsonResponse(
            {"redirect_url": reverse("doctor_appointment_management")}
        )
        set_auth_cookie(
            response,
            request,
            "doctor_access_token",
            str(refresh.access_token),
            int(api_settings.ACCESS_TOKEN_LIFETIME.total_seconds()),
        )
        set_auth_cookie(
            response,
            request,
            "doctor_refresh_token",
            str(refresh),
            int(DoctorRefreshToken.lifetime.total_seconds()),
        )
        return response


def send_otp_view(request):
    if request.method == "POST":
        contact = request.POST.get("contact")
        if not contact:
            return JsonResponse({"status": "error", "message": "Contact required"}, status=400)
        
        send_otp_code(contact, purpose="login")  # can be signup, reset_password, etc.
        return JsonResponse({"status": "success", "message": "OTP sent successfully"})


def verify_otp_view(request):
    if request.method == "GET":
        return render(
            request,
            "auth/verify_otp.html",
            {"contact": request.GET.get("contact", "")},
        )

    if request.method == "POST":
        contact = request.POST.get("contact")
        otp_code = request.POST.get("otp")

        if not contact or not otp_code:
            return JsonResponse({"status": "error", "message": "Missing fields"}, status=400)

        is_valid, err_msg = verify_otp_code(contact, otp_code, purpose="login")
        if is_valid:
            request.session.cycle_key()
            request.session[PATIENT_LOGIN_SESSION_KEY] = sign_patient_login_proof(
                contact
            )
            return JsonResponse({"status": "success", "message": "OTP verified"})
        else:
            return JsonResponse({"status": "error", "message": err_msg or "Invalid or expired OTP"}, status=400)

    return JsonResponse(
        {"status": "error", "message": "Method not allowed"},
        status=405,
    )

