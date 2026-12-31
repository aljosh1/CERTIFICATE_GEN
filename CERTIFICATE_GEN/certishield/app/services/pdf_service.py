import tempfile
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, Spacer, Table, TableStyle
from reportlab.pdfgen import canvas

from app.config import Config
from app.services.qr_service import QRCodeGenerator
from app.utils.helpers import Helpers


class CertificateGenerator:
    """Builds a formal, printable academic certificate with QR and metadata."""

    def __init__(self, config: Config, qr_generator: QRCodeGenerator | None = None):
        self.config = config
        self.qr_generator = qr_generator or QRCodeGenerator(config.PUBLIC_BASE_URL)
        self.page_width, self.page_height = landscape(A4)

    def _register_fonts(self):
        candidates = {
            "CertiSerif": Path("C:/Windows/Fonts/times.ttf"),
            "CertiSerif-Bold": Path("C:/Windows/Fonts/timesbd.ttf"),
        }
        for name, path in candidates.items():
            if path.exists():
                try:
                    pdfmetrics.registerFont(TTFont(name, str(path)))
                except Exception:
                    pass

    @staticmethod
    def _logo_or_placeholder(config: Config, size: int = 54):
        if config.INSTITUTION_LOGO and Path(config.INSTITUTION_LOGO).exists():
            return Image(str(config.INSTITUTION_LOGO), width=size, height=size)
        return None

    def add_page_number(self, canvas_obj, doc):
        canvas_obj.setFont("Helvetica", 8)
        canvas_obj.setFillColor(colors.HexColor("#5c6b62"))
        canvas_obj.drawCentredString(self.page_width / 2, 7 * mm, f"CertiShield • {self.config.INSTITUTION_NAME} • Page {doc.page}")

    def _border(self, c: canvas.Canvas):
        page_color = colors.HexColor(self.config.INSTITUTION_COLOR)
        c.setStrokeColor(page_color)
        c.setLineWidth(2)
        c.rect(14 * mm, 14 * mm, self.page_width - 28 * mm, self.page_height - 28 * mm)
        c.setLineWidth(0.7)
        c.rect(18 * mm, 18 * mm, self.page_width - 36 * mm, self.page_height - 36 * mm)
        c.setFillColor(page_color)
        c.rect(18 * mm, self.page_height - 25 * mm, self.page_width - 36 * mm, 7 * mm, stroke=0, fill=1)

    def _text(self, c: canvas.Canvas, text: str, x: float, y: float, font: str = "Helvetica", size: int = 10, align: str = "center", color: str = "#16231c"):
        c.setFillColor(colors.HexColor(color))
        c.setFont(font, size)
        if align == "left":
            c.drawString(x, y, text)
        elif align == "right":
            c.drawRightString(x, y, text)
        else:
            c.drawCentredString(x, y, text)

    def _draw_label_value(self, c: canvas.Canvas, label: str, value: str, x: float, y: float, width: float = 70 * mm):
        self._text(c, label.upper(), x, y + 4.5 * mm, "Helvetica-Bold", 7.5, "left", "#587064")
        self._text(c, value, x, y, "Helvetica", 9.5, "left", "#16231c")

    def generate(self, record: dict, output_path: str | Path | None = None) -> Path:
        self._register_fonts()
        if output_path is None:
            output_path = self.config.GENERATED_CERTIFICATES_DIR / f"{record['cert_id']}.pdf"
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory() as temp_dir:
            qr_path = self.qr_generator.generate(record["cert_id"], str(Path(temp_dir) / "qr.png"))
            c = canvas.Canvas(str(output_path), pagesize=(self.page_width, self.page_height))
            c.setTitle(f"Certificate {record['cert_id']} - {record['student_name']}")
            c.setAuthor(self.config.INSTITUTION_NAME)
            self._border(c)

            logo = self._logo_or_placeholder(self.config)
            if logo:
                logo.drawOn(c, 25 * mm, self.page_height - 45 * mm)
            else:
                c.setStrokeColor(colors.HexColor(self.config.INSTITUTION_COLOR))
                c.setLineWidth(1)
                c.circle(37 * mm, self.page_height - 36 * mm, 13 * mm)
                c.setFillColor(colors.HexColor(self.config.INSTITUTION_COLOR))
                c.setFont("Helvetica-Bold", 8)
                c.drawCentredString(37 * mm, self.page_height - 36 * mm, "INSTITUTION")
                c.setFont("Helvetica", 6.5)
                c.drawCentredString(37 * mm, self.page_height - 40 * mm, "LOGO PLACEHOLDER")

            self._text(c, self.config.INSTITUTION_NAME, self.page_width / 2, self.page_height - 31 * mm, "Helvetica-Bold", 15, "center", self.config.INSTITUTION_COLOR)
            self._text(c, self.config.INSTITUTION_ADDRESS, self.page_width / 2, self.page_height - 37 * mm, "Helvetica", 8.5, "center", "#496458")
            self._text(c, f"{self.config.INSTITUTION_EMAIL}  •  {self.config.INSTITUTION_PHONE}", self.page_width / 2, self.page_height - 42 * mm, "Helvetica", 8, "center", "#496458")

            self._text(c, "CERTIFICATE OF ACADEMIC AWARD", self.page_width / 2, self.page_height - 55 * mm, "Helvetica-Bold", 20, "center", "#10251c")
            self._text(c, "This is to certify that", self.page_width / 2, self.page_height - 66 * mm, "Helvetica", 10, "center", "#496458")

            self._text(c, record["student_name"], self.page_width / 2, self.page_height - 89 * mm, "CertiSerif-Bold", 28, "center", "#0b3d2e")
            c.setStrokeColor(colors.HexColor(self.config.INSTITUTION_COLOR))
            c.setLineWidth(0.4)
            c.line(58 * mm, self.page_height - 94 * mm, self.page_width - 58 * mm, self.page_height - 94 * mm)

            self._text(c, f"with matriculation number {record['matric_number']}", self.page_width / 2, self.page_height - 103 * mm, "Helvetica", 10, "center", "#30473b")
            self._text(c, f"has been awarded the degree of {record['degree']}", self.page_width / 2, self.page_height - 111 * mm, "Helvetica", 10.5, "center", "#30473b")
            self._text(c, f"in {record['department']}, {record['faculty']}", self.page_width / 2, self.page_height - 119 * mm, "Helvetica", 10, "center", "#30473b")
            self._text(c, f"Class of degree: {record['grade']}  •  Academic year: {record['year']}", self.page_width / 2, self.page_height - 127 * mm, "Helvetica-Bold", 9.5, "center", "#0b3d2e")

            y = self.page_height - 145 * mm
            self._draw_label_value(c, "Date issued", Helpers.format_date(record["date_issued"]), 33 * mm, y, 65 * mm)
            self._draw_label_value(c, "Certificate ID", record["cert_id"], 33 * mm, y - 13 * mm, 65 * mm)
            self._draw_label_value(c, "Signature algorithm", "RSA-2048 / RSA-PSS / SHA-256", 33 * mm, y - 26 * mm, 65 * mm)

            qr_image = Image(str(qr_path), width=43 * mm, height=43 * mm)
            qr_image.drawOn(c, self.page_width - 58 * mm, self.page_height - 194 * mm)
            self._text(c, "Scan to verify this certificate", self.page_width - 36.5 * mm, self.page_height - 199 * mm, "Helvetica", 7.2, "center", "#496458")
            self._text(c, self.qr_generator.verification_url(record["cert_id"]), self.page_width - 36.5 * mm, self.page_height - 202.5 * mm, "Helvetica", 6, "center", "#6a7c71")

            c.setStrokeColor(colors.HexColor("#8ea497"))
            c.setLineWidth(0.6)
            c.line(33 * mm, 53 * mm, 80 * mm, 53 * mm)
            self._text(c, "Registrar", 56.5 * mm, 46 * mm, "Helvetica", 8, "left", "#30473b")
            c.line(self.page_width - 80 * mm, 53 * mm, self.page_width - 33 * mm, 53 * mm)
            self._text(c, "Vice-Chancellor", self.page_width - 56.5 * mm, 46 * mm, "Helvetica", 8, "center", "#30473b")

            c.setStrokeColor(colors.HexColor(self.config.INSTITUTION_COLOR))
            c.setLineWidth(1.2)
            c.circle(self.page_width / 2, 48 * mm, 17 * mm)
            c.setFillColor(colors.HexColor(self.config.INSTITUTION_COLOR))
            c.setFont("Helvetica-Bold", 7)
            c.drawCentredString(self.page_width / 2, 51 * mm, "OFFICIAL")
            c.setFont("Helvetica", 6.5)
            c.drawCentredString(self.page_width / 2, 47 * mm, "SEAL")
            c.drawCentredString(self.page_width / 2, 43 * mm, "PLACEHOLDER")

            self.add_page_number(c, type("Doc", (), {"page": 1})())
            c.showPage()
            c.save()
        return output_path