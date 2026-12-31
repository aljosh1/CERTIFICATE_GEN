"""End-to-end tests for pages, APIs, signing, bulk import and exports."""

from __future__ import annotations

import io
import zipfile

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy import text

from tests.conftest import csrf_token_from, sample_payload

from app.repositories import issue_certificate
from app.services.bulk_service import build_excel_template
from app.services.crypto_service import DigitalSignature


def _issue_via_form(client, **overrides):
    page = client.get("/certificates/new")
    token = csrf_token_from(page)
    response = client.post("/certificates/new", data={**sample_payload(**overrides), "csrf_token": token})
    assert response.status_code == 302, response.get_data(as_text=True)[:500]
    return response.headers["Location"].rstrip("/").split("/")[-1]


def _workbook_bytes(rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["student_name", "matric_number", "faculty", "department", "degree", "grade", "year", "date_issued"])
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


# ------------------------------------------------------------------ public
def test_public_pages_render(client):
    home = client.get("/")
    assert home.status_code == 200
    assert b"CertiShield" in home.data

    verify = client.get("/verify")
    assert verify.status_code == 200
    assert b"Verify a certificate" in verify.data

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.get_json()["ok"] is True

    assert client.get("/static/css/style.css").status_code == 200
    assert client.get("/static/js/app.js").status_code == 200


def test_admin_pages_require_login(client):
    for path in ("/dashboard", "/certificates/new", "/certificates/bulk", "/certificates", "/audit"):
        response = client.get(path)
        assert response.status_code == 302, path
        assert "/login" in response.headers["Location"]


def test_login_rejects_bad_credentials_and_accepts_good_ones(client):
    page = client.get("/login")
    token = csrf_token_from(page)

    bad = client.post("/login", data={"email": "admin@test.local", "password": "wrong-password", "csrf_token": token})
    assert bad.status_code == 401
    assert b"Invalid email or password" in bad.data

    good = client.post(
        "/login",
        data={"email": "admin@test.local", "password": "TestPassw0rd!", "csrf_token": token},
    )
    assert good.status_code == 302
    assert client.get("/dashboard").status_code == 200


def test_login_form_without_csrf_token_is_rejected(client):
    response = client.post("/login", data={"email": "admin@test.local", "password": "TestPassw0rd!"})
    assert response.status_code in (302, 400)


def test_logout_clears_session(logged_in_client):
    page = logged_in_client.get("/dashboard")
    token = csrf_token_from(page)
    response = logged_in_client.post("/logout", data={"csrf_token": token})
    assert response.status_code == 302
    assert logged_in_client.get("/dashboard").status_code == 302


# -------------------------------------------------------------- issuance
def test_issue_certificate_end_to_end(logged_in_client, app):
    cert_id = _issue_via_form(logged_in_client)
    assert cert_id.startswith("PSC")

    detail = logged_in_client.get(f"/certificates/{cert_id}")
    assert detail.status_code == 200
    assert b"Signature valid" in detail.data

    pdf = logged_in_client.get(f"/certificates/{cert_id}/download")
    assert pdf.status_code == 200
    assert pdf.data[:5] == b"%PDF-"
    assert len(pdf.data) > 10_000
    assert (app.extensions["certishield_config"].GENERATED_CERTIFICATES_DIR / f"{cert_id}.pdf").exists()


def test_duplicate_certificate_is_rejected(logged_in_client):
    _issue_via_form(logged_in_client)
    page = logged_in_client.get("/certificates/new")
    token = csrf_token_from(page)
    response = logged_in_client.post("/certificates/new", data={**sample_payload(), "csrf_token": token})
    assert response.status_code == 400
    assert b"already issued" in response.data


def test_invalid_payload_is_rejected(logged_in_client):
    page = logged_in_client.get("/certificates/new")
    token = csrf_token_from(page)
    response = logged_in_client.post(
        "/certificates/new",
        data={**sample_payload(date_issued="2099-01-01", csrf_token=token)},
    )
    assert response.status_code == 400
    assert b"past or present date" in response.data


def test_verification_reports_valid_and_invalid_signatures(logged_in_client, app):
    cert_id = _issue_via_form(logged_in_client)

    valid = logged_in_client.get(f"/verify/{cert_id}")
    assert valid.status_code == 200
    assert b"Certificate verified" in valid.data

    missing = logged_in_client.get("/verify/PSC00000000")
    assert missing.status_code == 200
    assert b"not verified" in missing.data.lower()

    repo = app.extensions["certishield_repo"]
    with repo.engine.begin() as conn:
        conn.execute(text("UPDATE certificates SET student_name = :name WHERE cert_id = :cid"), {"name": "Tampered", "cid": cert_id})

    invalid = logged_in_client.get(f"/verify/{cert_id}")
    assert invalid.status_code == 200
    assert b"Certificate not verified" in invalid.data
    assert b"digital signature is invalid" in invalid.data


def test_api_crud_flow_with_csrf_header(logged_in_client):
    page = logged_in_client.get("/dashboard")
    token = csrf_token_from(page)

    created = logged_in_client.post("/api/certificates", json=sample_payload(matric_number="FUTA/2021/1234"), headers={"X-CSRFToken": token})
    assert created.status_code == 201
    cert_id = created.get_json()["certificate"]["cert_id"]
    assert "signature" not in created.get_json()["certificate"]

    listing = logged_in_client.get("/api/certificates?q=1234")
    assert listing.status_code == 200
    assert listing.get_json()["total"] == 1

    one = logged_in_client.get(f"/api/certificates/{cert_id}")
    assert one.status_code == 200
    assert one.get_json()["verification"]["verified"] is True

    verified = logged_in_client.post("/api/verify", json={"cert_id": cert_id}, headers={"X-CSRFToken": token})
    assert verified.get_json()["status"] == "valid"

    unauthenticated = logged_in_client.post("/api/logout", headers={"X-CSRFToken": token})
    assert unauthenticated.status_code == 200
    assert logged_in_client.get("/api/certificates").status_code == 401


# ------------------------------------------------------------------- bulk
def test_template_download_and_bulk_issuance(logged_in_client, app):
    template = logged_in_client.get("/certificates/template.xlsx")
    assert template.status_code == 200
    assert template.data[:2] == b"PK"
    sheet = load_workbook(io.BytesIO(template.data)).active
    headers = [cell.value for cell in sheet[1]]
    assert "student_name" in headers and "date_issued" in headers

    data = _workbook_bytes(
        [
            ["Chinedu Emeka", "FUTA/2020/1042", "School of Science", "Physics", "B.Sc.", "Second Class Upper", "2023-2024", "2024-07-10"],
            ["Bad Row", "X", "School of Science", "Physics", "B.Sc.", "Second Class Upper", "2023-2024", "2024-07-10"],
            ["Amina Bello", "FUTA/2020/1043", "School of Science", "Chemistry", "B.Sc.", "First Class", "2023-2024", "2024-07-10"],
        ]
    )
    page = logged_in_client.get("/certificates/bulk")
    token = csrf_token_from(page)
    response = logged_in_client.post(
        "/certificates/bulk",
        data={"csrf_token": token, "excel_file": (io.BytesIO(data), "cohort.xlsx")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    assert b"Issued in this batch" in response.data
    assert b"Rows that could not be issued" in response.data

    repo = app.extensions["certishield_repo"]
    assert repo.stats()["by_source"]["bulk"] == 2


def test_bulk_rejects_wrong_column_layout(logged_in_client):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["name", "matric", "faculty"])
    sheet.append(["Only", "Three", "Columns"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    page = logged_in_client.get("/certificates/bulk")
    token = csrf_token_from(page)
    response = logged_in_client.post(
        "/certificates/bulk",
        data={"csrf_token": token, "excel_file": (io.BytesIO(buffer.getvalue()), "bad.xlsx")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert b"missing required columns" in response.data.lower()


# --------------------------------------------------------------- exports
def test_exports_and_audit_log(logged_in_client):
    cert_id = _issue_via_form(logged_in_client)

    excel = logged_in_client.get("/certificates/export.xlsx")
    assert excel.status_code == 200
    rows = list(load_workbook(io.BytesIO(excel.data)).active.iter_rows(values_only=True))
    assert any(row[0] == cert_id for row in rows[1:])

    zip_response = logged_in_client.get("/certificates/export.zip")
    assert zip_response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zip_response.data)) as archive:
        names = archive.namelist()
        assert "manifest.txt" in names
        assert any(name.startswith(cert_id) and name.endswith(".pdf") for name in names)

    records = logged_in_client.get("/certificates?q=NG0Z1")
    assert records.status_code == 200
    assert b"Ngozi" in records.data

    audit = logged_in_client.get("/audit")
    assert audit.status_code == 200
    assert b"certificate_issued" in audit.data


# ------------------------------------------------------------ unit level
def test_signature_round_trip_and_verification_url(app):
    config = app.extensions["certishield_config"]
    record = {
        "cert_id": "PSC12345678",
        "student_name": "Ada Lovelace",
        "matric_number": "FUTA/2019/0001",
        "faculty": "School of Computing",
        "department": "Computer Science",
        "degree": "B.Sc.",
        "grade": "First Class",
        "year": "2019-2023",
        "date_issued": "2023-08-01",
    }
    signer = DigitalSignature(config)
    signature = signer.sign_certificate_metadata(record)
    assert signer.verify_signature(record, signature)
    assert not signer.verify_signature({**record, "grade": "Third Class"}, signature)

    from app.services.qr_service import QRCodeGenerator

    assert QRCodeGenerator(config.PUBLIC_BASE_URL).verification_url("psc12345678").endswith("/verify/PSC12345678")
    assert build_excel_template()[:2] == b"PK"


def test_repository_issue_and_search(app):
    config = app.extensions["certishield_config"]
    repo = app.extensions["certishield_repo"]
    admin = repo.get_admin_by_email(config.ADMIN_BOOTSTRAP_EMAIL)
    record = issue_certificate(repo, config, sample_payload(), admin_id=admin["id"])
    assert record["cert_id"].startswith("PSC")
    assert repo.get_certificate(record["cert_id"].lower())["student_name"] == "Ngozi Adaeze Okafor"

    found, total = repo.search_certificates(query="okafor")
    assert total == 1 and found[0]["cert_id"] == record["cert_id"]

    filtered, filtered_total = repo.search_certificates(year="2024-2025", source="individual")
    assert filtered_total == 1

    assert repo.all_certificates_for_export(faculty="School of Engineering and Engineering Technology")[0]["cert_id"] == record["cert_id"]