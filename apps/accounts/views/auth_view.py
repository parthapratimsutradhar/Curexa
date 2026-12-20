from django.views import View
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.contrib.auth import authenticate, login
from apps.core.utilities.otp_service import send_otp_code, verify_otp_code
from django.contrib.auth import logout
from django.conf import settings
from django.urls import reverse
from rest_framework_simplejwt.tokens import AccessToken
from apps.accounts.models import User
from apps.core.constants.default_values import Role


class LoginView(View):
    def get(self, request):
        google_client_id = "" if settings.DEBUG else settings.GOOGLE_CLIENT_ID
        return render(request, "auth/login.html", {"GOOGLE_CLIENT_ID": google_client_id})


class LogoutView(View):
    def get(self, request):
        logout(request)
        response = redirect('home')
        response.delete_cookie('access_token')
        response.delete_cookie('refresh_token')
        return response


class DoctorLoginView(View):
    def get(self, request):
        return render(request, "enduser(doctors)/doctor_login.html")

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

        login(request, authenticated_user)
        access_token = AccessToken.for_user(authenticated_user)
        response = JsonResponse(
            {"redirect_url": reverse("doctor_appointment_management")}
        )
        response.set_cookie(
            "access_token",
            str(access_token),
            httponly=True,
            secure=request.is_secure(),
            samesite="Lax",
            max_age=30 * 60,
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
            # OTP verified successfully
            return JsonResponse({"status": "success", "message": "OTP verified"})
        else:
            return JsonResponse({"status": "error", "message": err_msg or "Invalid or expired OTP"}, status=400)

    return JsonResponse(
        {"status": "error", "message": "Method not allowed"},
        status=405,
    )

