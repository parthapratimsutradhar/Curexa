from django.shortcuts import redirect
from django.http import HttpResponseForbidden
from django.utils.decorators import method_decorator
from rest_framework_simplejwt.exceptions import AuthenticationFailed, TokenError
from apps.core.utilities.authentication import CookieJWTAuthentication
from apps.core.constants.default_values import Role

def jwt_cookie_required(view_func):
    """
    Decorator to protect views using JWT from cookie or Authorization header.
    Redirects to login if token is missing, invalid, or expired.
    """
    from functools import wraps

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        auth = CookieJWTAuthentication()
        try:
            result = auth.authenticate(request)
            if result is None:
                return redirect(f"/login/?next={request.get_full_path()}")  # no token found
            user, token = result
            if user.role != Role.PATIENT.value:
                return HttpResponseForbidden()
            request.user = user
        except (AuthenticationFailed, TokenError):
            return redirect(f"/login/?next={request.get_full_path()}")  # invalid, expired, or orphaned token

        return view_func(request, *args, **kwargs)

    return wrapper


class JWTRequiredMixin:
    """
    Mixin for CBVs to enforce JWT authentication.    
    """
    @method_decorator(jwt_cookie_required)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)