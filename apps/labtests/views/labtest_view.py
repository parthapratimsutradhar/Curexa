from django.views import View
from django.shortcuts import render
from apps.core.utilities.jwt_authentication import JWTRequiredMixin


class LabTestsCatalogView(View):
    def get(self, request):
        return render(request, "enduser/labtests/lab_test_catalog.html")


class TestBookingModalView(View):
    def get(self, request):
        return render(request, "enduser/labtests/test_booking_modal.html")


class LabTestHistoryView(JWTRequiredMixin, View):
    def get(self, request):
        return render(request, "enduser/labtests/lab_test_history.html")
