from django.views import View
from django.shortcuts import redirect, render

from apps.core.utilities.route_collector import build_route_docs_context
from apps.accounts.models import PatientProfile
from apps.core.constants.default_values import Role
from apps.core.utilities.authentication import CookieJWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed, TokenError


class RouteDocumentationView(View):
    def get(self, request):
        context = build_route_docs_context()
        return render(request, "docs/route_documentation.html", context)


class EmergencyView(View):
    def get(self, request):
        user = request.user if request.user.is_authenticated else None
        if user is None:
            try:
                authenticated = CookieJWTAuthentication().authenticate(request)
            except (AuthenticationFailed, TokenError):
                authenticated = None
            if authenticated:
                user, _ = authenticated
                request.user = user

        patient = None
        if user and user.role == Role.PATIENT.value:
            patient = PatientProfile.objects.filter(patient=user).first()
        return render(
            request,
            "enduser/emergency_urgent_care.html",
            {"medical_card": patient},
        )
    
class AboutView(View):
    def get(self, request):
        return render (request, "enduser/about_curexa.html")

def not_found_page(request, path=None):
    return render(request, "enduser/not_found.html", status=404)
