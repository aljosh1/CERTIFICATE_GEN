from pathlib import Path
import os
import secrets

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent


class Config:
    """Central application configuration."""

    def __init__(self):
        load_dotenv(BASE_DIR / ".env")
        self.SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
        self.SESSION_COOKIE_HTTPONLY = True
        self.SESSION_COOKIE_SAMESITE = "Lax"
        self.SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
        self.PERMANENT_SESSION_LIFETIME = 3600
        self.WTF_CSRF_ENABLED = True
        self.WTF_CSRF_TIME_LIMIT = 3600
        self.MAX_CONTENT_LENGTH = 25 * 1024 * 1024
        self.SQLALCHEMY_TRACK_MODIFICATIONS = False
        self.PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:5000").rstrip("/")
        self.INSTITUTION_NAME = os.getenv("INSTITUTION_NAME", "CertiShield Institutional Registry")
        self.INSTITUTION_ADDRESS = os.getenv("INSTITUTION_ADDRESS", "Institutional Registry Address")
        self.INSTITUTION_EMAIL = os.getenv("INSTITUTION_EMAIL", "registry@certishield.local")
        self.INSTITUTION_PHONE = os.getenv("INSTITUTION_PHONE", "+000 000 0000")
        self.INSTITUTION_COLOR = os.getenv("INSTITUTION_COLOR", "#0b3d2e")
        self.INSTITUTION_LOGO = os.getenv("INSTITUTION_LOGO", "")
        self.INSTITUTION_SEAL = os.getenv("INSTITUTION_SEAL", "")
        self.INSTITUTION_REGISTRAR = os.getenv("INSTITUTION_REGISTRAR", "Registrar")
        self.INSTITUTION_VICE_CHANCELLOR = os.getenv("INSTITUTION_VICE_CHANCELLOR", "Vice-Chancellor")
        self.INSTANCE_DIR = BASE_DIR / "instance"
        self.INSTANCE_DIR.mkdir(exist_ok=True)
        self.SCHEMA_PATH = self.INSTANCE_DIR / "schema.sql"

        def _path(env, default):
            value = os.getenv(env)
            return Path(value) if value else default

        self.SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL") or f"sqlite:///{self.INSTANCE_DIR / 'certishield.db'}"
        self.SECURE_KEYS_DIR = _path("SECURE_KEYS_DIR", BASE_DIR / "secure_keys")
        self.GENERATED_CERTIFICATES_DIR = _path("GENERATED_CERTS_DIR", BASE_DIR / "generated_certificates")
        self.UPLOADS_DIR = _path("UPLOADS_DIR", BASE_DIR / "uploads")
        for directory in (self.SECURE_KEYS_DIR, self.GENERATED_CERTIFICATES_DIR, self.UPLOADS_DIR):
            directory.mkdir(parents=True, exist_ok=True)
        self.ADMIN_BOOTSTRAP_NAME = os.getenv("ADMIN_BOOTSTRAP_NAME", "System Administrator")
        self.ADMIN_BOOTSTRAP_EMAIL = os.getenv("ADMIN_BOOTSTRAP_EMAIL", "admin@certishield.local")
        self.ADMIN_BOOTSTRAP_PASSWORD = os.getenv("ADMIN_BOOTSTRAP_PASSWORD", "ChangeThisAdminPassword!")