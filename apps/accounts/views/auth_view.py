from django.views import View
from django.shortcuts import render, redirect
from django.http import JsonResponse
from apps.core.utilities.otp_service import send_otp_code, verify_otp_code
from django.contrib.auth import logout
from django.conf import settings


class LoginView(View):
    def get(self, request):
        return render(request, "auth/login.html",  {"GOOGLE_CLIENT_ID": settings.GOOGLE_CLIENT_ID})


class LogoutView(View):
    def get(self, request):
        logout(request)
        response = redirect('home')
        response.delete_cookie('access_token')
        response.delete_cookie('refresh_token')
        return response


def send_otp_view(request):
    if request.method == "POST":
        contact = request.POST.get("contact")
        if not contact:
            return JsonResponse({"status": "error", "message": "Contact required"}, status=400)
        
        send_otp_code(contact, purpose="login")  # can be signup, reset_password, etc.
        return JsonResponse({"status": "success", "message": "OTP sent successfully"})


def verify_otp_view(request):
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

