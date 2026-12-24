from django.db import models


class PatientLoginProofClaim(models.Model):
    proof_digest = models.CharField(max_length=64, primary_key=True)
    purpose = models.CharField(max_length=32)
    expires_at = models.DateTimeField(db_index=True)
    claimed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "patient_login_proof_claims"
