from django.conf import settings

from apps.core.constants.default_values import Role


class StaffSessionExpiryMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if (
            user is not None
            and hasattr(request, "session")
            and user.is_authenticated
            and user.role == Role.ADMIN.value
        ):
            request.session.set_expiry(settings.STAFF_SESSION_IDLE_TIMEOUT_SECONDS)

        return self.get_response(request)
