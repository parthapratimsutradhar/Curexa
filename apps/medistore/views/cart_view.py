from django.views import View
from django.shortcuts import render
from apps.core.utilities.jwt_authentication import JWTRequiredMixin

class CartView(JWTRequiredMixin, View):
    def get(self, request):
        return render(request, "enduser/medistore/cart.html")