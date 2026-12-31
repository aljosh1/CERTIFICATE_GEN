import base64
import json
import os
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.services.database_service import DatabaseManager


class ValidationError(ValueError):
    """Raised when submitted certificate or administrator data is invalid."""


class Helpers:
    REQUIRED_FIELDS = (
        "student_name",
        "matric_number",
        "faculty",
        "department",
        "degree",
        "grade",
        "year",
        "date_issued",
    )
    EXCEL_COLUMNS = REQUIRED_FIELDS

    @staticmethod
    def clean_text(value: Any, max_length: int = 255) -> str:
        if value is None:
            return ""
        text_value = re.sub(r"\s+", " ", str(value)).strip()
        return text_value[:max_length]

    @staticmethod
    def validate_certificate_payload(payload: dict[str, Any]) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for field in Helpers.REQUIRED_FIELDS:
            value = Helpers.clean_text(payload.get(field))
            if not value:
                raise ValidationError(f"{field.replace('_', ' ').title()} is required.")
            if len(value) > 180:
                raise ValidationError(f"{field.replace('_', ' ').title()} is too long.")
            cleaned[field] = value

        cleaned["matric_number"] = cleaned["matric_number"].upper().replace(" ", "")
        if not re.fullmatch(r"[A-Z0-9./_-]{4,40}", cleaned["matric_number"]):
            raise ValidationError(
                "Matriculation number must contain 4–40 uppercase letters, numbers, dots, slashes, hyphens or underscores."
            )

        cleaned["year"] = cleaned["year"].replace("/", "-")
        if not re.fullmatch(r"\d{4}(?:\s*-\s*\d{4})?", cleaned["year"]):
            raise ValidationError("Academic year must look like 2023/2024 or 2023-2024.")
        cleaned["year"] = re.sub(r"\s+", "", cleaned["year"])

        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned["date_issued"]):
            raise ValidationError("Date issued must use YYYY-MM-DD format.")
        try:
            parsed_date = date.fromisoformat(cleaned["date_issued"])
        except ValueError as exc:
            raise ValidationError("Date issued is not a valid calendar date.") from exc
        if parsed_date.year < 1900 or parsed_date > date.today():
            raise ValidationError("Date issued must be a valid past or present date.")
        return cleaned

    @staticmethod
    def normalize_certificate_for_signing(record: dict[str, Any]) -> dict[str, str]:
        return {
            "cert_id": str(record["cert_id"]).strip().upper(),
            "student_name": str(record["student_name"]).strip(),
            "matric_number": str(record["matric_number"]).strip().upper(),
            "faculty": str(record["faculty"]).strip(),
            "department": str(record["department"]).strip(),
            "degree": str(record["degree"]).strip(),
            "grade": str(record["grade"]).strip(),
            "year": str(record["year"]).strip(),
            "date_issued": str(record["date_issued"]).strip(),
        }

    @staticmethod
    def canonical_certificate_json(record: dict[str, Any]) -> bytes:
        normalized = Helpers.normalize_certificate_for_signing(record)
        return json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    @staticmethod
    def encode_bytes(data: bytes) -> str:
        return base64.b64encode(data).decode("ascii")

    @staticmethod
    def decode_bytes(value: str) -> bytes:
        return base64.b64decode(value.encode("ascii"))

    @staticmethod
    def generate_cert_id() -> str:
        # 8 random base-10 digits: 100 million possible combinations per prefix.
        random_number = int.from_bytes(os.urandom(4), "big") % 90_000_000 + 10_000_000
        return f"PSC{random_number}"

    @staticmethod
    def safe_filename(value: str) -> str:
        return re.sub(r"[^A-Za-z0-9_.-]", "_", value)[:100]

    @staticmethod
    def format_date(value: str) -> str:
        try:
            return datetime.strptime(value[:10], "%Y-%m-%d").strftime("%d %B %Y")
        except ValueError:
            return value

    @staticmethod
    def row_to_dict(row) -> dict[str, Any]:
        return dict(row._mapping) if hasattr(row, "_mapping") else dict(row)

    @staticmethod
    def read_schema() -> str:
        return DatabaseManager().config.SCHEMA_PATH.read_text(encoding="utf-8")