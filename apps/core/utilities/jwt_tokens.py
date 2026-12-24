from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User


def get_refresh_token_and_user(raw_token):
    try:
        token = RefreshToken(raw_token)
        user_id = token[api_settings.USER_ID_CLAIM]
        user = User.objects.get(**{api_settings.USER_ID_FIELD: user_id})
    except (TokenError, User.DoesNotExist, KeyError, TypeError, ValueError):
        return None, None
    return token, user


def blacklist_refresh_token_for_role(raw_token, role):
    token, user = get_refresh_token_and_user(raw_token)
    if token is None or user.role != role:
        return False
    token.blacklist()
    return True
