from app.services.crypto_service import DigitalSignature


class Administrator:
    """Administrator account object backed by the administrators table."""

    def __init__(self, row):
        data = dict(row)
        self.id = data["id"]
        self.name = data["name"]
        self.email = data["email"]
        self.password_hash = data["password_hash"]
        self.is_active = bool(data["is_active"])
        self.created_at = data["created_at"]

    def check_password(self, password: str) -> bool:
        return DigitalSignature.verify_password(password, self.password_hash)

    @staticmethod
    def hash_password(password: str) -> str:
        return DigitalSignature.hash_password(password)