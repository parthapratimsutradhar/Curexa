from django.urls import path, include
from apps.labtests import views
from rest_framework.routers import DefaultRouter
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination
from rest_framework import status
from django.db.models import Q
from apps.labtests.models import MedicalTest, TestBooking
from apps.accounts.services.patient_services import get_patient
from apps.core.constants.default_values import TestBookingStatus

class LabTestPagination(PageNumberPagination):
    page_size = 12
    page_size_query_param = "page_size"
    max_page_size = 100


class LabCatalogAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        queryset = MedicalTest.objects.filter(is_active=True).select_related("category")
        search = request.query_params.get("search")
        category = request.query_params.get("category")
        sort = request.query_params.get("sort")
        if search:
            queryset = queryset.filter(Q(name__icontains=search) | Q(category__name__icontains=search))
        if category:
            queryset = queryset.filter(category_id=category)
        if sort == "price_low":
            queryset = queryset.order_by("price")
        elif sort == "price_high":
            queryset = queryset.order_by("-price")
        paginator = LabTestPagination()
        page = paginator.paginate_queryset(queryset, request)
        data = [{"id": item.id, "name": item.name, "category": item.category.name, "price": item.price} for item in page]
        return paginator.get_paginated_response(data)


class LabHistoryAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        patient = get_patient(request.user.id)
        tab = request.query_params.get("status")
        queryset = TestBooking.objects.filter(patient=patient).select_related("test")
        if tab:
            try:
                status_value = {"pending": TestBookingStatus.PENDING.value, "completed": TestBookingStatus.COMPLETED.value, "cancelled": TestBookingStatus.CANCELLED.value}[tab.lower()]
                queryset = queryset.filter(status=status_value)
            except KeyError:
                pass
        data = [{"id": item.id, "test": item.test.name, "date": item.booking_date, "status": item.status, "total_price": item.total_price} for item in queryset]
        return Response({"results": data})


class LabBookingCancelAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        patient = get_patient(request.user.id)
        booking = TestBooking.objects.filter(pk=pk, patient=patient).first()
        if not booking:
            return Response({"detail": "Booking not found."}, status=status.HTTP_404_NOT_FOUND)
        if booking.status == TestBookingStatus.COMPLETED.value:
            return Response({"detail": "Completed bookings cannot be cancelled."}, status=status.HTTP_409_CONFLICT)
        booking.status = TestBookingStatus.CANCELLED.value
        booking.save(update_fields=["status"])
        return Response({"detail": "Lab booking cancelled."})

router = DefaultRouter()


urlpatterns = [
    path("lab-tests/", LabCatalogAPIView.as_view(), name="api-lab-tests"),
    path("lab-tests/history/", LabHistoryAPIView.as_view(), name="api-lab-history"),
    path("lab-tests/<int:pk>/cancel/", LabBookingCancelAPIView.as_view(), name="api-lab-cancel"),
    path('', include(router.urls)),

]
