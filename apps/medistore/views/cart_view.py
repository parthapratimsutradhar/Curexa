from django.views import View
from django.shortcuts import render
from apps.core.utilities.jwt_authentication import JWTRequiredMixin
from apps.accounts.services.patient_services import get_patient

class CartView(JWTRequiredMixin, View):
    def get(self, request):
        patient = get_patient(request.user.id)
        return render(request, "enduser/medistore/cart.html", {"patient": patient})