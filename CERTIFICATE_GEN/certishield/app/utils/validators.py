import re

from app.utils.helpers import ValidationError, Helpers


def validate_certificate_payload(payload):
    return Helpers.validate_certificate_payload(payload)


def validate_email(value: str) -> str:
    email = Helpers.clean_text(value).lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValidationError("A valid email address is required.")
    return email


def validate_password(value: str) -> str:
    if not value or len(value) < 10:
        raise ValidationError("Password must be at least 10 characters long.")
    if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ValidationError("Password must contain letters and numbers.")
    return value