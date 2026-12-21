from django.views import View
from django.shortcuts import redirect, render

from apps.core.utilities.route_collector import build_route_docs_context
from apps.accounts.models import PatientProfile
from apps.core.constants.default_values import Role
from apps.core.utilities.authentication import get_authenticated_request_user


class RouteDocumentationView(View):
    def get(self, request):
        context = build_route_docs_context()
        return render(request, "docs/route_documentation.html", context)


class EmergencyView(View):
    def get(self, request):
        user = get_authenticated_request_user(request)
        if user is not None:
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
        user = get_authenticated_request_user(request)
        if user is not None:
            request.user = user
        return render (request, "enduser/about_curexa.html")

def not_found_page(request, path=None):
    return render(request, "enduser/not_found.html", status=404)
