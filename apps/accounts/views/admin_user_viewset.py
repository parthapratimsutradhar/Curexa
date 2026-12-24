from rest_framework import viewsets, permissions
from rest_framework.authentication import SessionAuthentication
from apps.accounts.models import User
from apps.accounts.serializers.admin_user_serializer import AdminUserSerializer


class IsSuperUser(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_superuser
        )


class AdminUserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.filter(is_active=True)
    serializer_class = AdminUserSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsSuperUser]
