from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0008_profile_picture_url_length"),
    ]

    operations = [
        migrations.CreateModel(
            name="PatientLoginProofClaim",
            fields=[
                (
                    "proof_digest",
                    models.CharField(max_length=64, primary_key=True, serialize=False),
                ),
                ("purpose", models.CharField(max_length=32)),
                ("expires_at", models.DateTimeField(db_index=True)),
                ("claimed_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "db_table": "patient_login_proof_claims",
            },
        ),
    ]
