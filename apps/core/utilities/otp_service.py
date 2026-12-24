import re
import secrets
from django.core.cache import cache
from django.conf import settings
from django.core.mail import send_mail

OTP_EXPIRY_SECONDS = 300  # 5 minutes
OTP_ATTEMPT_LIMIT = 5
OTP_SEND_LIMIT = 5
OTP_RESEND_COOLDOWN = 30  # seconds

def generate_otp():
    return str(secrets.randbelow(900000) + 100000)

def is_valid_contact(contact):    
    email_regex = r'^[\w\.-]+@[\w\.-]+\.\w+$'
    phone_regex = r'^\+?\d{10,15}$'
    return bool(re.match(email_regex, contact) or re.match(phone_regex, contact))
from apps.core.utilities.email import send_email_template


def send_otp_code(contact, purpose="login"):
    """
    Send an OTP code using the reusable HTML email template.
    
    contact: user's email address
    purpose: string describing purpose, e.g., login, password_reset
    """
    if not is_valid_contact(contact):
        return None, "Invalid contact"

    send_key = f"otp_send_count:{contact}:{purpose}"
    last_sent_key = f"otp_last_sent:{contact}:{purpose}"
    send_lock_key = f"otp_sending:{contact}:{purpose}"

    if not cache.add(send_lock_key, True, timeout=10):
        return None, "An OTP request is already in progress."

    try:
        if cache.get(last_sent_key):
            return None, "Please wait before requesting another OTP."

        send_count = cache.get(send_key, 0)
        if send_count >= OTP_SEND_LIMIT:
            return None, "OTP send limit reached. Try later."

        otp_code = generate_otp()
        cache.set(f"otp:{contact}:{purpose}", otp_code, timeout=OTP_EXPIRY_SECONDS)
        if not cache.add(send_key, 1, timeout=3600):
            cache.incr(send_key)
        cache.set(last_sent_key, True, timeout=OTP_RESEND_COOLDOWN)

        context = {
            "user_name": contact.split("@")[0],
            "title": "Your OTP Code",
            "message_content": f"Use the following OTP to complete the {purpose} process.",
            "otp": otp_code,
            "expiry_minutes": OTP_EXPIRY_SECONDS // 60
        }

        send_email_template(
            subject="Your OTP Code",
            recipient_email=contact,
            template_name="emails/base_template.html",
            context=context
        )
        return otp_code, None
    finally:
        cache.delete(send_lock_key)


def verify_otp_code(contact, otp_code, purpose="login"):
    cache_key = f"otp:{contact}:{purpose}"
    consume_key = f"otp_consuming:{contact}:{purpose}"

    # Atomically claim one-time consumption before comparing the code. This
    # prevents overlapping verification requests from both succeeding.
    if not cache.add(consume_key, True, timeout=10):
        return False, "OTP verification already in progress"

    try:
        cache_key = f"otp:{contact}:{purpose}"
        stored_code = cache.get(cache_key)

        if not stored_code:
            return False, "OTP expired"

        attempt_key = f"otp_attempt:{contact}:{purpose}"
        attempts = cache.get(attempt_key, 0)
        if attempts >= OTP_ATTEMPT_LIMIT:
            return False, "Too many failed attempts"

        if stored_code == otp_code:
            cache.delete(cache_key)
            cache.delete(attempt_key)
            return True, None

        cache.set(attempt_key, attempts + 1, timeout=OTP_EXPIRY_SECONDS)
        return False, "Invalid OTP"
    finally:
        cache.delete(consume_key)
