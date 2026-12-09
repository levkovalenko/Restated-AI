"""Exercise the real OCR binaries in the backend Docker image."""

import io
import subprocess
from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.pdf_text import extract_pdf_text


def scanned_pdf(with_text_page=False):
    image = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 42)
    draw.text((100, 150), "Payment terms: 30 days", fill="black", font=font)
    draw.text((100, 250), "Оплата в течение 30 дней", fill="black", font=font)
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(620, 877))
    pdf.drawImage(ImageReader(image), 0, 0, width=620, height=877)
    pdf.showPage()
    if with_text_page:
        pdf.drawString(72, 720, "This page already has selectable text.")
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


@pytest.fixture(autouse=True)
def isolated_ocr_cache(monkeypatch, tmp_path):
    monkeypatch.setenv("OCR_CACHE_DIR", str(tmp_path / "ocr"))
    monkeypatch.setenv("OCR_LANGUAGES", "rus+eng")


def test_scanned_russian_and_english_pdf_is_recognized():
    pdf = scanned_pdf()
    assert not PdfReader(io.BytesIO(pdf)).pages[0].extract_text().strip()
    result = extract_pdf_text(pdf)
    assert "PDF PAGE 1" in result
    assert "Payment" in result
    assert "Оплата" in result


def test_mixed_pdf_only_runs_ocr_for_scanned_pages():
    with patch("app.pdf_text.subprocess.run", wraps=subprocess.run) as run:
        result = extract_pdf_text(scanned_pdf(with_text_page=True))
    assert run.call_count == 2  # One rasterization and one recognition, not two pages.
    assert "Payment" in result
    assert "PDF PAGE 2" in result
    assert "This page already has selectable text." in result


def test_repeated_pdf_uses_cached_recognition():
    pdf = scanned_pdf()
    first = extract_pdf_text(pdf)
    with patch("app.pdf_text.subprocess.run", side_effect=AssertionError("OCR should be cached")):
        assert extract_pdf_text(pdf) == first


def test_ocr_timeout_reports_page():
    with patch("app.pdf_text.subprocess.run", side_effect=subprocess.TimeoutExpired("pdftoppm", 120)):
        with pytest.raises(ValueError, match="page 1/1"):
            extract_pdf_text(scanned_pdf())
