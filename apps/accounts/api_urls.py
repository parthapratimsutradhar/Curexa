from django.urls import path, include
from rest_framework.routers import DefaultRouter
from apps.accounts import views
from apps.accounts.views.admin_user_viewset import AdminUserViewSet
from apps.accounts.views.auth_view import DoctorCookieTokenRefreshView

router = DefaultRouter()
router.register(r'admin-users', AdminUserViewSet, basename='admin-users')

urlpatterns = [
    path("auth/patient/resolve/", views.PatientResolveAPIView.as_view(), name="patient-resolve"),
    path("auth/google/", views.GoogleLoginAPIView.as_view(), name="auth-google"),
    path("logout/", views.LogoutAPIView.as_view(), name="auth-logout"),
    path(
        "doctor/token/refresh/",
        DoctorCookieTokenRefreshView.as_view(),
        name="doctor_token_refresh",
    ),
    
    path('me/', views.MeAPIView.as_view(), name='me'),
    
    path('', include(router.urls)),
]
