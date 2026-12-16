"""Checks for uploaded files: resumes must be PDF up to 5 MB, logos JPG/PNG up to 2 MB."""
from django.conf import settings
from django.core.exceptions import ValidationError


def _mb(size):
    return f"{size / (1024 * 1024):.0f} MB"


def validate_resume_pdf(file):
    """REQ_F013, REQ_F014: a PDF of at most 5 MB."""
    if not file.name.lower().endswith(".pdf"):
        raise ValidationError("Upload your resume as a PDF file.")
    if file.size > settings.RESUME_MAX_BYTES:
        raise ValidationError(f"The resume must be at most {_mb(settings.RESUME_MAX_BYTES)}.")
    head = file.read(5)
    file.seek(0)
    if head != b"%PDF-":
        raise ValidationError("This file is not a valid PDF.")


def validate_logo_image(file):
    """REQ_F020: a JPG or PNG image of at most 2 MB."""
    if not file.name.lower().endswith((".jpg", ".jpeg", ".png")):
        raise ValidationError("Upload the logo as a JPG or PNG image.")
    if file.size > settings.LOGO_MAX_BYTES:
        raise ValidationError(f"The logo must be at most {_mb(settings.LOGO_MAX_BYTES)}.")
