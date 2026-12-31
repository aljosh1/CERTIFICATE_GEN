"""Repository layer for the CertiShield application.

All SQL access to the database is centralised here so that the Flask routes
stay thin and every query uses bound parameters.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text

from app.config import Config
from app.services.database_service import DatabaseManager
from app.services.pdf_service import CertificateGenerator
from app.services.qr_service import QRCodeGenerator
from app.utils.helpers import Helpers, ValidationError


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Repository:
    """Database access helpers for administrators, certificates and audit logs."""

    def __init__(self, config: Config | None = None, db: DatabaseManager | None = None):
        self.config = config or Config()
        self.db = db or DatabaseManager(self.config)

    @property
    def engine(self):
        return self.db.engine

    # ------------------------------------------------------------------ helpers
    def _one(self, sql: str, params: dict[str, Any]) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(text(sql), params).mappings().first()
            return dict(row) if row is not None else None

    def _all(self, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(text(sql), params or {}).mappings().all()
            return [dict(row) for row in rows]

    # --------------------------------------------------------- administrators
    def get_admin_by_email(self, email: str) -> dict[str, Any] | None:
        return self._one("SELECT * FROM administrators WHERE email = :email", {"email": email.strip().lower()})

    def get_admin(self, admin_id: int) -> dict[str, Any] | None:
        return self._one("SELECT * FROM administrators WHERE id = :id", {"id": admin_id})

    def count_admins(self) -> int:
        row = self._one("SELECT COUNT(*) AS total FROM administrators", {})
        return int(row["total"]) if row else 0

    def create_admin(self, name: str, email: str, password_hash: str) -> int:
        with self.engine.begin() as conn:
            result = conn.execute(
                text(
                    "INSERT INTO administrators (name, email, password_hash, is_active, created_at) "
                    "VALUES (:name, :email, :password_hash, 1, :created_at)"
                ),
                {
                    "name": name,
                    "email": email.strip().lower(),
                    "password_hash": password_hash,
                    "created_at": utcnow(),
                },
            )
            return int(result.lastrowid)

    def update_admin_password(self, admin_id: int, password_hash: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                text("UPDATE administrators SET password_hash = :hash WHERE id = :id"),
                {"hash": password_hash, "id": admin_id},
            )

    # -------------------------------------------------------------- certificates
    _CERT_COLUMNS = (
        "id, cert_id, student_name, matric_number, faculty, department, degree, grade, "
        "year, date_issued, signature, issued_by, issuance_source, created_at"
    )

    def get_certificate(self, cert_id: str) -> dict[str, Any] | None:
        return self._one(
            f"SELECT {self._CERT_COLUMNS} FROM certificates WHERE UPPER(cert_id) = :cert_id",
            {"cert_id": cert_id.strip().upper()},
        )

    def find_duplicate(self, matric_number: str, year: str) -> dict[str, Any] | None:
        return self._one(
            "SELECT cert_id, student_name, matric_number, year FROM certificates "
            "WHERE matric_number = :matric_number AND year = :year",
            {"matric_number": matric_number, "year": year},
        )

    def generate_unique_cert_id(self, attempts: int = 25) -> str:
        for _ in range(attempts):
            candidate = Helpers.generate_cert_id()
            if self.get_certificate(candidate) is None:
                return candidate
        raise ValidationError("Could not allocate a unique certificate ID. Please retry.")

    def insert_certificate(self, record: dict[str, Any], issued_by: int | None, source: str = "individual") -> dict[str, Any]:
        with self.engine.begin() as conn:
            result = conn.execute(
                text(
                    "INSERT INTO certificates (cert_id, student_name, matric_number, faculty, department, degree, "
                    "grade, year, date_issued, signature, issued_by, issuance_source, created_at) "
                    "VALUES (:cert_id, :student_name, :matric_number, :faculty, :department, :degree, :grade, "
                    ":year, :date_issued, :signature, :issued_by, :issuance_source, :created_at)"
                ),
                {
                    "cert_id": record["cert_id"],
                    "student_name": record["student_name"],
                    "matric_number": record["matric_number"],
                    "faculty": record["faculty"],
                    "department": record["department"],
                    "degree": record["degree"],
                    "grade": record["grade"],
                    "year": record["year"],
                    "date_issued": record["date_issued"],
                    "signature": record["signature"],
                    "issued_by": issued_by,
                    "issuance_source": source,
                    "created_at": utcnow(),
                },
            )
            new_id = int(result.lastrowid)
        return self.get_certificate_by_id(new_id)

    def get_certificate_by_id(self, row_id: int) -> dict[str, Any] | None:
        return self._one(
            f"SELECT {self._CERT_COLUMNS} FROM certificates WHERE id = :id", {"id": row_id}
        )

    def search_certificates(
        self,
        query: str = "",
        faculty: str = "",
        department: str = "",
        year: str = "",
        source: str = "",
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses: list[str] = []
        params: dict[str, Any] = {}
        if query:
            clauses.append(
                "(LOWER(student_name) LIKE :q OR LOWER(matric_number) LIKE :q OR LOWER(cert_id) LIKE :q)"
            )
            params["q"] = f"%{query.lower()}%"
        if faculty:
            clauses.append("faculty = :faculty")
            params["faculty"] = faculty
        if department:
            clauses.append("department = :department")
            params["department"] = department
        if year:
            clauses.append("year = :year")
            params["year"] = year
        if source:
            clauses.append("issuance_source = :source")
            params["source"] = source
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.engine.connect() as conn:
            total = conn.execute(text(f"SELECT COUNT(*) FROM certificates{where}"), params).scalar() or 0
            rows = conn.execute(
                text(f"SELECT {self._CERT_COLUMNS} FROM certificates{where} ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :offset"),
                {**params, "limit": limit, "offset": offset},
            ).mappings().all()
        return [dict(row) for row in rows], int(total)

    def all_certificates_for_export(self, **filters: Any) -> list[dict[str, Any]]:
        rows, _ = self.search_certificates(limit=100_000, offset=0, **filters)
        return rows

    def distinct_values(self, column: str) -> list[str]:
        if column not in {"faculty", "department", "year"}:
            raise ValueError("Unsupported filter column")
        rows = self._all(f"SELECT DISTINCT {column} FROM certificates WHERE {column} <> '' ORDER BY {column}")
        return [row[column] for row in rows]

    def stats(self) -> dict[str, Any]:
        with self.engine.connect() as conn:
            total = conn.execute(text("SELECT COUNT(*) FROM certificates")).scalar() or 0
            by_source = conn.execute(
                text("SELECT issuance_source, COUNT(*) AS total FROM certificates GROUP BY issuance_source")
            ).mappings().all()
            by_faculty = conn.execute(
                text("SELECT faculty, COUNT(*) AS total FROM certificates GROUP BY faculty ORDER BY total DESC LIMIT 8")
            ).mappings().all()
            recent = conn.execute(
                text(
                    f"SELECT {self._CERT_COLUMNS} FROM certificates ORDER BY created_at DESC, id DESC LIMIT 6"
                )
            ).mappings().all()
        return {
            "total": int(total),
            "by_source": {row["issuance_source"]: int(row["total"]) for row in by_source},
            "by_faculty": [dict(row) for row in by_faculty],
            "recent": [dict(row) for row in recent],
        }

    # --------------------------------------------------------------- audit logs
    def log_event(
        self,
        event_type: str,
        outcome: str,
        admin_id: int | None = None,
        cert_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        payload = json.dumps(details or {}, ensure_ascii=False, sort_keys=True)
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO audit_logs (event_type, admin_id, cert_id, details, outcome, created_at) "
                    "VALUES (:event_type, :admin_id, :cert_id, :details, :outcome, :created_at)"
                ),
                {
                    "event_type": event_type,
                    "admin_id": admin_id,
                    "cert_id": cert_id,
                    "details": payload,
                    "outcome": outcome,
                    "created_at": utcnow(),
                },
            )

    def recent_audit_logs(self, limit: int = 200) -> list[dict[str, Any]]:
        return self._all(
            "SELECT a.*, ad.name AS admin_name, ad.email AS admin_email "
            "FROM audit_logs a LEFT JOIN administrators ad ON ad.id = a.admin_id "
            "ORDER BY a.created_at DESC, a.id DESC LIMIT :limit",
            {"limit": limit},
        )


def seed_bootstrap_admin(repo: Repository, config: Config) -> None:
    """Create the bootstrap administrator if the table is empty."""
    if repo.count_admins() > 0:
        return
    from app.services.crypto_service import DigitalSignature

    repo.create_admin(
        name=config.ADMIN_BOOTSTRAP_NAME,
        email=config.ADMIN_BOOTSTRAP_EMAIL,
        password_hash=DigitalSignature.hash_password(config.ADMIN_BOOTSTRAP_PASSWORD),
    )
    repo.log_event("admin_bootstrap", "success", details={"email": config.ADMIN_BOOTSTRAP_EMAIL})


def issue_certificate(
    repo: Repository,
    config: Config,
    payload: dict[str, Any],
    admin_id: int | None,
    source: str = "individual",
) -> dict[str, Any]:
    """Validate, sign, persist and render a single certificate.

    Raises ValidationError with a human readable message when data is invalid.
    """
    from app.services.crypto_service import DigitalSignature

    cleaned = Helpers.validate_certificate_payload(payload)
    duplicate = repo.find_duplicate(cleaned["matric_number"], cleaned["year"])
    if duplicate is not None:
        raise ValidationError(
            f"A certificate for {cleaned['student_name']} ({cleaned['matric_number']}, {cleaned['year']}) "
            f"was already issued as {duplicate['cert_id']}."
        )

    cert_id = repo.generate_unique_cert_id()
    record = {
        "cert_id": cert_id,
        **cleaned,
    }
    signer = DigitalSignature(config)
    record["signature"] = signer.sign_certificate_metadata(record)

    stored = repo.insert_certificate(record, issued_by=admin_id, source=source)
    try:
        pdf_path = CertificateGenerator(config).generate(stored)
        pdf_path = str(pdf_path)
    except Exception as exc:  # pragma: no cover - rendering must not lose issued data
        repo.log_event("certificate_render_failed", "error", admin_id=admin_id, cert_id=cert_id, details={"error": str(exc)})
        pdf_path = None
    stored["pdf_path"] = pdf_path
    repo.log_event(
        "certificate_issued",
        "success",
        admin_id=admin_id,
        cert_id=cert_id,
        details={
            "student_name": stored["student_name"],
            "matric_number": stored["matric_number"],
            "source": source,
            "pdf_generated": pdf_path is not None,
        },
    )
    return stored


def verify_certificate(
    repo: Repository,
    config: Config,
    cert_id: str,
    admin_id: int | None = None,
    ip_address: str = "",
) -> dict[str, Any]:
    """Verify a certificate by ID and write an audit entry for every attempt."""
    from app.services.crypto_service import DigitalSignature

    normalized = (cert_id or "").strip().upper()
    result: dict[str, Any] = {
        "cert_id": normalized,
        "verified": False,
        "status": "not_found",
        "message": "No certificate with this ID exists in the registry.",
        "certificate": None,
    }
    if not normalized:
        result["message"] = "A certificate ID is required."
        return result

    record = repo.get_certificate(normalized)
    if record is not None:
        result["certificate"] = record
        signer = DigitalSignature(config)
        if signer.verify_signature(record, record["signature"]):
            result["verified"] = True
            result["status"] = "valid"
            result["message"] = "Certificate is authentic and its digital signature is valid."
        else:
            result["status"] = "invalid_signature"
            result["message"] = "Certificate record was found but its digital signature is invalid."

    repo.log_event(
        "verification_valid" if result["verified"] else "verification_failed",
        "success" if result["verified"] else ("missing" if record is None else "tampered_or_invalid"),
        admin_id=admin_id,
        cert_id=normalized or None,
        details={"ip": ip_address, "status": result["status"]},
    )
    return result