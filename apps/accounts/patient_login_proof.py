import hashlib
import secrets
from datetime import timedelta

from django.core import signing
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import PatientLoginProofClaim


PATIENT_LOGIN_SESSION_KEY = "patient_login_verified_email"
PATIENT_LOGIN_PROOF_SALT = "accounts.patient-login-proof"
PATIENT_LOGIN_PROOF_MAX_AGE = 300
PATIENT_LOGIN_PROOF_PURPOSE = "login"


def sign_patient_login_proof(email):
    return signing.dumps(
        {
            "email": email.strip().casefold(),
            "purpose": PATIENT_LOGIN_PROOF_PURPOSE,
            "proof_id": secrets.token_urlsafe(32),
        },
        salt=PATIENT_LOGIN_PROOF_SALT,
    )


class PatientLoginProofClaimUnavailable(Exception):
    pass


def consume_patient_login_proof(proof, expected_email):
    if not isinstance(proof, (str, bytes)):
        return False
    try:
        claims = signing.loads(
            proof,
            salt=PATIENT_LOGIN_PROOF_SALT,
            max_age=PATIENT_LOGIN_PROOF_MAX_AGE,
        )
    except signing.BadSignature:
        return False

    if (
        not isinstance(claims, dict)
        or claims.get("purpose") != PATIENT_LOGIN_PROOF_PURPOSE
        or not isinstance(claims.get("email"), str)
        or not isinstance(claims.get("proof_id"), str)
        or not claims["proof_id"]
    ):
        return False

    normalized_email = expected_email.strip().casefold()
    if claims["email"] != normalized_email:
        return False

    now = timezone.now()
    proof_digest = hashlib.sha256(claims["proof_id"].encode("utf-8")).hexdigest()
    try:
        with transaction.atomic():
            PatientLoginProofClaim.objects.filter(expires_at__lte=now).delete()
            PatientLoginProofClaim.objects.create(
                proof_digest=proof_digest,
                purpose=PATIENT_LOGIN_PROOF_PURPOSE,
                expires_at=now
                + timedelta(seconds=PATIENT_LOGIN_PROOF_MAX_AGE),
            )
    except IntegrityError as error:
        try:
            if PatientLoginProofClaim.objects.filter(
                proof_digest=proof_digest,
                purpose=PATIENT_LOGIN_PROOF_PURPOSE,
            ).exists():
                return False
        except DatabaseError as lookup_error:
            raise PatientLoginProofClaimUnavailable(
                "The patient login proof claim could not be checked."
            ) from lookup_error
        raise PatientLoginProofClaimUnavailable(
            "The patient login proof claim could not be stored."
        ) from error
    except DatabaseError as error:
        raise PatientLoginProofClaimUnavailable(
            "The patient login proof claim could not be stored."
        ) from error

    return True
