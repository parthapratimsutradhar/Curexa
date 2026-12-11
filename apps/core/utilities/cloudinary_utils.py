# apps/medistore/utils/cloudinary_utils.py
import cloudinary
import cloudinary.uploader
from cloudinary.utils import cloudinary_url
from django.conf import settings

# Cloudinary configuration
cloudinary.config(
    cloud_name=getattr(settings, "CLOUD_NAME", None),
    api_key=getattr(settings, "API_KEY", None),
    api_secret=getattr(settings, "API_SECRET", None),
    secure=True
)

def cloudinary_upload_files(files, folder_name="medicines"):
    """
    Upload multiple files to Cloudinary and return their secure URLs.
    
    Args:
        files (list): List of file objects (from DRF request.FILES)
        folder_name (str): Cloudinary folder path
    
    Returns:
        list: List of secure URLs for uploaded images
    """
    if not files:
        return []
     # Ensure `files` is always a list
    if not isinstance(files, (list, tuple)):
        files = [files]
        
    urls = []

    for file in files:
        result = cloudinary.uploader.upload(
            file,
            folder=folder_name,
            use_filename=True,
            unique_filename=True,
            overwrite=False
        )
        # Generate optimized URL (auto format + auto quality)
        optimized_url, _ = cloudinary_url(
            result["public_id"],
            fetch_format="auto",
            quality="auto"
        )
        urls.append(optimized_url)

    return urls


def cloudinary_delete_image(image_url):
    """Delete a Cloudinary image by extracting its public ID from a secure URL."""
    if not image_url:
        return

    marker = "/upload/"
    if marker not in image_url:
        return

    public_id = image_url.split(marker, 1)[1]
    if "/" in public_id:
        parts = public_id.split("/")
        if parts and parts[0].startswith("v") and parts[0][1:].isdigit():
            public_id = "/".join(parts[1:])
        else:
            public_id = "/".join(parts)
    public_id = public_id.rsplit(".", 1)[0]

    cloudinary.uploader.destroy(public_id)
