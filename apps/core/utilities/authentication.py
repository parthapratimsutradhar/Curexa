from rest_framework.authentication import SessionAuthentication
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import (
    AuthenticationFailed,
    InvalidToken,
    TokenError,
)
from apps.core.constants.default_values import Role

class CookieJWTAuthentication(JWTAuthentication):
    cookie_name = "access_token"
    
    """
    Custom JWT authentication class that extends DRF's JWTAuthentication.

    This class first attempts to authenticate the user using the standard
    Authorization header (Bearer <token>). If the header is missing, it falls
    back to checking for a JWT stored in a cookie named 'access_token'.

    This approach allows seamless authentication for browser-based clients
    that store tokens in cookies, while still supporting API clients that
    use Authorization headers.

    Returns:
        Tuple[user, validated_token] on successful authentication,
        or None if no token is found.
    
    Raises:
        AuthenticationFailed: if the token is invalid or expired.
    """

    def authenticate(self, request):
        # 1️⃣ Try Authorization header first
        header = self.get_header(request)
        raw_token = None

        if header is not None:
            raw_token = self.get_raw_token(header)
        else:
            # 2️⃣ Fallback to cookie
            raw_token = request.COOKIES.get(self.cookie_name)
            if raw_token is not None:
                SessionAuthentication().enforce_csrf(request)

        if raw_token is None:
            return None

        try:
            validated_token = self.get_validated_token(raw_token)
        except InvalidToken as e:
            raise AuthenticationFailed("Invalid or expired token") from e

        user = self.get_user(validated_token)
        return user, validated_token


class DoctorCookieJWTAuthentication(CookieJWTAuthentication):
    cookie_name = "doctor_access_token"

    def authenticate(self, request):
        authenticated = super().authenticate(request)
        if authenticated is not None and authenticated[0].role != Role.DOCTOR.value:
            raise AuthenticationFailed(
                "The credentials are not valid for the doctor portal.",
                code="wrong_role",
            )
        return authenticated


def get_authenticated_request_user(request):
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return user

    try:
        authenticated = CookieJWTAuthentication().authenticate(request)
    except (AuthenticationFailed, TokenError):
        return None

    return authenticated[0] if authenticated else None


def get_patient_request_user(request):
    user = getattr(request, "user", None)
    if (
        user is not None
        and user.is_authenticated
        and user.role == Role.PATIENT.value
    ):
        return user

    try:
        authenticated = CookieJWTAuthentication().authenticate(request)
    except (AuthenticationFailed, TokenError):
        return None

    if authenticated and authenticated[0].role == Role.PATIENT.value:
        return authenticated[0]
    return None