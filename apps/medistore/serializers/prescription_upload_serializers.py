from pathlib import Path

from rest_framework import serializers

from apps.medistore.models.prescription_upload_model import PrescriptionUpload


MAX_PRESCRIPTION_BYTES = 5 * 1024 * 1024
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
            raise serializers.ValidationError("File size must not exceed 5 MB.")

        upload.seek(0)
        header = upload.read(8)
        upload.seek(0)
        if not any(header.startswith(signature) for signature in signatures):
            raise serializers.ValidationError("File content does not match its extension.")
        return upload
