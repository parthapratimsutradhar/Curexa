from apps.medistore import views
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from apps.accounts.services.patient_services import get_patient
from apps.medistore.services import cart_services, medicine_services
from apps.medistore.models.cartitem_model import CartItem

router = DefaultRouter()


class CartAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        patient = get_patient(request.user.id)
        return Response(cart_services.get_cart_details(patient))


class CartItemAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, medicine_id):
        patient = get_patient(request.user.id)
        try:
            quantity = int(request.data.get("quantity", 1))
        except (TypeError, ValueError):
            return Response({"detail": "Quantity must be an integer."}, status=status.HTTP_400_BAD_REQUEST)
        if quantity < 1:
            return Response({"detail": "Quantity must be at least 1."}, status=status.HTTP_400_BAD_REQUEST)
        cart = cart_services.get_or_create_cart(patient)
        item = CartItem.objects.filter(cart=cart, medicine_id=medicine_id, is_active=True).first()
        if not item:
            return Response({"detail": "Cart item not found."}, status=status.HTTP_404_NOT_FOUND)
        item.quantity = quantity
        item.save(update_fields=["quantity"])
        return Response(cart_services.get_cart_details(patient))

    def delete(self, request, medicine_id):
        patient = get_patient(request.user.id)
        medicine = medicine_services.get_medicine(medicine_id)
        cart_services.remove_item(patient, medicine)
        return Response(cart_services.get_cart_details(patient))


urlpatterns = [
    path("medicines/", views.MedicineListAPIView.as_view(), name="medicine-list"),
    path("cart/", CartAPIView.as_view(), name="api-cart"),
    path("cart/items/<int:medicine_id>/", CartItemAPIView.as_view(), name="api-cart-item"),
    path('', include(router.urls)),
]
