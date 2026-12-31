import base64
import hashlib
from pathlib import Path

import bcrypt
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.config import Config
from app.utils.helpers import Helpers


class CryptoError(RuntimeError):
    pass


class DigitalSignature:
    """RSA-2048 key custody plus SHA-256 hashing and RSA-PSS signing."""

    KEY_SIZE = 2048
    PSS_SALT_LENGTH = hashes.SHA256.digest_size

    def __init__(self, config: Config | None = None):
        self.config = config or Config()
        self.key_dir = Path(self.config.SECURE_KEYS_DIR)
        self.key_dir.mkdir(parents=True, exist_ok=True)
        self.private_key_path = self.key_dir / "institution_private_key.pem"
        self.public_key_path = self.key_dir / "institution_public_key.pem"
        self.ensure_keypair()

    @staticmethod
    def _restrict_permissions(path: Path):
        try:
            path.chmod(0o600)
        except OSError:
            pass

    def ensure_keypair(self):
        if not self.private_key_path.exists() or not self.public_key_path.exists():
            private_key = rsa.generate_private_key(public_exponent=65537, key_size=self.KEY_SIZE)
            private_pem = private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
            public_pem = private_key.public_key().public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            self.private_key_path.write_bytes(private_pem)
            self.public_key_path.write_bytes(public_pem)
            self._restrict_permissions(self.private_key_path)
            self._restrict_permissions(self.public_key_path)

    def load_private_key(self):
        try:
            return serialization.load_pem_private_key(self.private_key_path.read_bytes(), password=None)
        except Exception as exc:
            raise CryptoError("Institution private key could not be loaded.") from exc

    def load_public_key(self):
        try:
            return serialization.load_pem_public_key(self.public_key_path.read_bytes())
        except Exception as exc:
            raise CryptoError("Institution public key could not be loaded.") from exc

    def canonicalize(self, record: dict) -> bytes:
        return Helpers.canonical_certificate_json(record)

    def hash_metadata(self, record: dict) -> str:
        return hashlib.sha256(self.canonicalize(record)).hexdigest()

    def sign_certificate_metadata(self, record: dict) -> str:
        payload = self.canonicalize(record)
        signature = self.load_private_key().sign(
            payload,
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=self.PSS_SALT_LENGTH),
            hashes.SHA256(),
        )
        return base64.b64encode(signature).decode("ascii")

    def verify_signature(self, record: dict, signature_b64: str) -> bool:
        try:
            signature = base64.b64decode(signature_b64, validate=True)
            self.load_public_key().verify(
                signature,
                self.canonicalize(record),
                padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=self.PSS_SALT_LENGTH),
                hashes.SHA256(),
            )
            return True
        except (InvalidSignature, ValueError, TypeError, CryptoError):
            return False

    @staticmethod
    def hash_password(password: str) -> str:
        return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")

    @staticmethod
    def verify_password(password: str, password_hash: str) -> bool:
        try:
            return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
        except (ValueError, TypeError):
            return False