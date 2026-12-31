from pathlib import Path

import qrcode
from qrcode.constants import ERROR_CORRECT_H


class QRCodeGenerator:
    """Generates high-resolution verification QR codes and a correct URL payload."""

    def __init__(self, public_base_url: str):
        self.public_base_url = public_base_url.rstrip("/")

    def verification_url(self, cert_id: str) -> str:
        return f"{self.public_base_url}/verify/{cert_id.strip().upper()}"

    def generate(self, cert_id: str, target_path: str | None = None) -> Path:
        qr = qrcode.QRCode(
            version=None,
            error_correction=ERROR_CORRECT_H,
            box_size=12,
            border=4,
        )
        qr.add_data(self.verification_url(cert_id))
        qr.make(fit=True)
        image = qr.make_image(fill_color="#0b1f17", back_color="white")
        output = Path(target_path) if target_path else Path("qr_temp.png")
        output.parent.mkdir(parents=True, exist_ok=True)
        image.save(output)
        return output