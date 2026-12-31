"""Shared pytest fixtures: an isolated CertiShield app backed by a temp database."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402

ADMIN_EMAIL = "admin@test.local"
ADMIN_PASSWORD = "TestPassw0rd!"


@pytest.fixture()
def app(tmp_path):
    config = Config()
    config.SECRET_KEY = "test-secret-key-for-certishield-tests-0123456789"
    config.SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'test.db'}"
    config.SECURE_KEYS_DIR = tmp_path / "keys"
    config.GENERATED_CERTIFICATES_DIR = tmp_path / "certs"
    config.UPLOADS_DIR = tmp_path / "uploads"
    config.INSTANCE_DIR = tmp_path / "instance"
    config.SCHEMA_PATH = config.INSTANCE_DIR / "schema.sql"
    config.INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    config.ADMIN_BOOTSTRAP_NAME = "Test Administrator"
    config.ADMIN_BOOTSTRAP_EMAIL = ADMIN_EMAIL
    config.ADMIN_BOOTSTRAP_PASSWORD = ADMIN_PASSWORD
    config.WTF_CSRF_ENABLED = True
    application = create_app(config)
    application.config["TESTING"] = True
    yield application
    application.extensions["certishield_repo"].engine.dispose()


@pytest.fixture()
def client(app):
    return app.test_client()


def csrf_token_from(response) -> str:
    html = response.get_data(as_text=True)
    match = re.search(r'name="csrf-token" content="([^"]+)"', html)
    assert match, "CSRF meta tag missing from page"
    return match.group(1)


@pytest.fixture()
def logged_in_client(client):
    page = client.get("/login")
    token = csrf_token_from(page)
    response = client.post(
        "/login",
        data={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD, "csrf_token": token},
    )
    assert response.status_code == 302
    return client


def sample_payload(**overrides) -> dict:
    payload = {
        "student_name": "Ngozi Adaeze Okafor",
        "matric_number": "FUTA/2021/0999",
        "faculty": "School of Engineering and Engineering Technology",
        "department": "Computer Engineering",
        "degree": "Bachelor of Engineering (B.Eng.)",
        "grade": "First Class Honours",
        "year": "2024/2025",
        "date_issued": "2025-07-15",
    }
    payload.update(overrides)
    return payload