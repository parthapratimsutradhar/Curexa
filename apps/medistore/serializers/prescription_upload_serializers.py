from pathlib import Path

from rest_framework import serializers

from apps.medistore.models.prescription_upload_model import PrescriptionUpload


from django.conf import settings

MAX_PRESCRIPTION_BYTES = settings.PRESCRIPTION_MAX_FILE_SIZE_MB * 1024 * 1024
ALLOWED_SIGNATURES = {
    ".pdf": (b"%PDF-",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
}


class PrescriptionUploadSerializer(serializers.ModelSerializer):
    file = serializers.FileField(write_only=True)

    class Meta:
        model = PrescriptionUpload
        fields = ["id", "file", "status", "uploaded_at"]
        read_only_fields = ["id", "status", "uploaded_at"]

    def validate_file(self, upload):
        extension = Path(upload.name).suffix.lower()
        signatures = ALLOWED_SIGNATURES.get(extension)
        if not signatures:
            raise serializers.ValidationError("Upload a PDF, JPG, JPEG, or PNG file.")
        if upload.size > MAX_PRESCRIPTION_BYTES:
            raise serializers.ValidationError(
                f"File size must not exceed {settings.PRESCRIPTION_MAX_FILE_SIZE_MB} MB."
            )

        upload.seek(0)
        header = upload.read(8)
        upload.seek(0)
        if not any(header.startswith(signature) for signature in signatures):
            raise serializers.ValidationError("File content does not match its extension.")
        if extension == ".pdf":
            try:
                import fitz

                upload.seek(0)
                document = fitz.open(stream=upload.read(), filetype="pdf")
                page_count = document.page_count
                document.close()
                upload.seek(0)
                if page_count > settings.PRESCRIPTION_MAX_PAGES:
                    raise serializers.ValidationError(
                        f"PDF must not exceed {settings.PRESCRIPTION_MAX_PAGES} pages."
                    )
            except serializers.ValidationError:
                raise
            except Exception as exc:
                raise serializers.ValidationError("The PDF is malformed or cannot be opened.") from exc
        return upload
