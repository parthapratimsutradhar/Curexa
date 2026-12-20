from uuid import UUID

from apps.medistore import views
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from apps.accounts.services.patient_services import get_patient
from apps.medistore.services import cart_services
from apps.medistore.models.cartitem_model import CartItem
from apps.medistore.models.medicines_model import Medicine
from apps.medistore.models.inventory_model import Inventory

router = DefaultRouter()


class CartAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        patient = get_patient(request.user.id)
        return Response(cart_services.get_cart_details(patient))


class CartItemAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        patient = get_patient(request.user.id)
        try:
            medicine_id = UUID(str(request.data.get("medicine_id")))
            quantity = int(request.data.get("quantity", 1))
        except (TypeError, ValueError):
            return Response({"detail": "Medicine ID must be a UUID and quantity must be an integer."}, status=status.HTTP_400_BAD_REQUEST)
        if quantity < 1:
            return Response({"detail": "Quantity must be at least 1."}, status=status.HTTP_400_BAD_REQUEST)
        medicine = Medicine.objects.filter(pk=medicine_id, is_active=True).select_related("inventory").first()
        if not medicine:
            return Response({"detail": "Medicine not found."}, status=status.HTTP_404_NOT_FOUND)
        cart = cart_services.get_or_create_cart(patient)
        item = CartItem.objects.filter(cart=cart, medicine=medicine, is_active=True).first()
        try:
            available_quantity = medicine.inventory.quantity
        except Inventory.DoesNotExist:
            return Response({"detail": "This medicine is currently unavailable."}, status=status.HTTP_409_CONFLICT)
        if (item.quantity if item else 0) + quantity > available_quantity:
            return Response({"detail": "Requested quantity exceeds available stock."}, status=status.HTTP_409_CONFLICT)
        cart_services.add_item(patient, medicine, quantity)
        return Response(cart_services.get_cart_details(patient), status=status.HTTP_201_CREATED)

    def patch(self, request, item_id):
        patient = get_patient(request.user.id)
        try:
            quantity = int(request.data.get("quantity", 1))
        except (TypeError, ValueError):
            return Response({"detail": "Quantity must be an integer."}, status=status.HTTP_400_BAD_REQUEST)
        if quantity < 1:
            return Response({"detail": "Quantity must be at least 1."}, status=status.HTTP_400_BAD_REQUEST)
        cart = cart_services.get_or_create_cart(patient)
        item = CartItem.objects.filter(pk=item_id, cart=cart, is_active=True).select_related("medicine", "medicine__inventory").first()
        if not item:
            return Response({"detail": "Cart item not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            available_quantity = item.medicine.inventory.quantity
        except Inventory.DoesNotExist:
            return Response({"detail": "This medicine is currently unavailable."}, status=status.HTTP_409_CONFLICT)
        if quantity > available_quantity:
            return Response({"detail": "Requested quantity exceeds available stock."}, status=status.HTTP_409_CONFLICT)
        item.quantity = quantity
        item.save(update_fields=["quantity"])
        return Response(cart_services.get_cart_details(patient))

    def delete(self, request, item_id):
        patient = get_patient(request.user.id)
        cart = cart_services.get_or_create_cart(patient)
        item = CartItem.objects.filter(pk=item_id, cart=cart, is_active=True).select_related("medicine").first()
        if not item:
            return Response({"detail": "Cart item not found."}, status=status.HTTP_404_NOT_FOUND)
        cart_services.remove_item(patient, item.medicine)
        return Response(cart_services.get_cart_details(patient))


urlpatterns = [
    path("medicines/", views.MedicineListAPIView.as_view(), name="medicine-list"),
    path("cart/", CartAPIView.as_view(), name="api-cart"),
    path("cart/items/", CartItemAPIView.as_view(), name="api-cart-items"),
    path("cart/items/<uuid:item_id>/", CartItemAPIView.as_view(), name="api-cart-item"),
    path('', include(router.urls)),
]
