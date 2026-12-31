"""Excel bulk-import + ZIP packaging services."""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook

from app.repositories import issue_certificate
from app.utils.helpers import Helpers, ValidationError


@dataclass
class BulkRowError:
    row_number: int
    message: str


@dataclass
class BulkIssuanceResult:
    issued: list[dict[str, Any]] = field(default_factory=list)
    errors: list[BulkRowError] = field(default_factory=list)
    total_rows: int = 0

    @property
    def success_count(self) -> int:
        return len(self.issued)

    @property
    def failure_count(self) -> int:
        return len(self.errors)


def parse_bulk_excel(data: bytes) -> list[tuple[int, dict[str, Any]]]:
    """Read an uploaded .xlsx file and return ``(row_number, payload)`` pairs."""
    try:
        workbook = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception as exc:  # noqa: BLE001 - openpyxl raises many types
        raise ValidationError("The uploaded file is not a valid Excel (.xlsx) workbook.") from exc

    try:
        sheet = workbook.active
        rows = list(sheet.iter_rows(values_only=True))
    finally:
        workbook.close()

    if not rows:
        raise ValidationError("The Excel file is empty.")

    header = [Helpers.clean_text(cell).lower().replace(" ", "_") for cell in rows[0]]
    mapping = {name: index for index, name in enumerate(header) if name}

    missing = [column for column in Helpers.EXCEL_COLUMNS if column not in mapping]
    if missing:
        readable = ", ".join(column.replace("_", " ") for column in missing)
        raise ValidationError(
            f"The Excel file is missing required columns: {readable}. Expected columns: "
            + ", ".join(Helpers.EXCEL_COLUMNS)
        )

    parsed: list[tuple[int, dict[str, Any]]] = []
    for offset, raw_row in enumerate(rows[1:], start=2):
        if raw_row is None or all(cell is None or str(cell).strip() == "" for cell in raw_row):
            continue
        payload: dict[str, Any] = {}
        for column in Helpers.EXCEL_COLUMNS:
            index = mapping[column]
            value = raw_row[index] if index < len(raw_row) else None
            if hasattr(value, "strftime"):
                value = value.strftime("%Y-%m-%d")
            payload[column] = value
        parsed.append((offset, payload))
    if not parsed:
        raise ValidationError("The Excel file contains no data rows.")
    return parsed


def bulk_issue(repo, config, data: bytes, admin_id: int | None) -> BulkIssuanceResult:
    """Issue every row in an Excel workbook independently, collecting row errors."""
    rows = parse_bulk_excel(data)
    result = BulkIssuanceResult(total_rows=len(rows))
    for row_number, payload in rows:
        try:
            record = issue_certificate(repo, config, payload, admin_id=admin_id, source="bulk")
            result.issued.append(record)
        except ValidationError as exc:
            result.errors.append(BulkRowError(row_number=row_number, message=str(exc)))
        except Exception as exc:  # noqa: BLE001 - surface unexpected errors per row
            result.errors.append(BulkRowError(row_number=row_number, message=f"Unexpected error: {exc}"))
    repo.log_event(
        "bulk_issuance",
        "success" if not result.errors else "partial",
        admin_id=admin_id,
        details={
            "total_rows": result.total_rows,
            "issued": result.success_count,
            "failed": result.failure_count,
        },
    )
    return result


def build_excel_template() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Certificates"
    sheet.append(list(Helpers.EXCEL_COLUMNS))
    sheet.append(
        [
            "Adebayo Olamiji",
            "FUTA/2020/1042",
            "School of Engineering and Engineering Technology",
            "Computer Engineering",
            "Bachelor of Engineering (B.Eng.)",
            "First Class Honours",
            "2024-2025",
            "2025-07-15",
        ]
    )
    for column_cells in sheet.columns:
        width = max(len(str(cell.value or "")) for cell in column_cells) + 4
        sheet.column_dimensions[column_cells[0].column_letter].width = min(width, 48)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _sanitize_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_") or "certificate"


def build_certificate_zip(records: list[dict[str, Any]], config) -> bytes:
    """Return a ZIP containing every available PDF plus a manifest text file."""
    buffer = io.BytesIO()
    manifest_lines = [
        f"CertiShield export for {config.INSTITUTION_NAME}",
        "cert_id | student_name | matric_number | year | status",
    ]
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for record in records:
            pdf_path = Path(config.GENERATED_CERTIFICATES_DIR) / f"{record['cert_id']}.pdf"
            manifest_status = "pdf-included"
            if pdf_path.exists():
                safe_student = _sanitize_name(record["student_name"])
                archive.write(pdf_path, arcname=f"{record['cert_id']}_{safe_student}.pdf")
            else:
                manifest_status = "pdf-missing"
            manifest_lines.append(
                f"{record['cert_id']} | {record['student_name']} | {record['matric_number']} | "
                f"{record['year']} | {manifest_status}"
            )
        archive.writestr("manifest.txt", "\n".join(manifest_lines))
    return buffer.getvalue()


def build_records_excel(records: list[dict[str, Any]], config) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Issued Certificates"
    headers = ["cert_id", "student_name", "matric_number", "faculty", "department", "degree", "grade", "year", "date_issued", "issuance_source", "created_at"]
    sheet.append(headers)
    for record in records:
        sheet.append([record.get(header, "") for header in headers])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()