"""Extract PDF text, automatically recognizing scanned pages inside Docker."""

import hashlib
import io
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from pypdf import PdfReader

logger = logging.getLogger("uvicorn.error")


def extract_pdf_text(pdf_bytes: bytes) -> str:
    languages = os.getenv("OCR_LANGUAGES", "rus+eng")
    dpi = int(os.getenv("OCR_DPI", "200"))
    timeout = float(os.getenv("OCR_PAGE_TIMEOUT_SECONDS", "120"))
    if not 72 <= dpi <= 600 or timeout <= 0:
        raise ValueError("OCR_DPI must be between 72 and 600; OCR_PAGE_TIMEOUT_SECONDS must be positive.")

    cache_dir = os.getenv("OCR_CACHE_DIR", "")
    cache_path = None
    if cache_dir:
        checksum = hashlib.sha256(pdf_bytes)
        checksum.update(f"ocr-v1:{languages}:{dpi}".encode())
        digest = checksum.hexdigest()
        cache_path = Path(cache_dir) / f"{digest}.txt"
        if cache_path.is_file():
            logger.info("PDF text: using cached recognition result")
            return cache_path.read_text(encoding="utf-8")

    reader = PdfReader(io.BytesIO(pdf_bytes))
    total = len(reader.pages)
    texts = []
    ocr_pages = 0
    logger.info("PDF text extraction started: %d pages", total)
    with tempfile.TemporaryDirectory(prefix="restated-ocr-") as temporary:
        temporary = Path(temporary)
        pdf_path = temporary / "source.pdf"
        for number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            if not text.strip():
                if not shutil.which("pdftoppm") or not shutil.which("tesseract"):
                    raise ValueError("Automatic OCR is unavailable. Rebuild the backend Docker image.")
                if not pdf_path.exists():
                    pdf_path.write_bytes(pdf_bytes)
                logger.info("OCR: recognizing page %d/%d (%s)", number, total, languages)
                image_prefix = temporary / "page"
                try:
                    # Render one page at a time; bound image dimensions and memory use.
                    render = ["pdftoppm", "-f", str(number), "-l", str(number), "-singlefile",
                              "-r", str(dpi)]
                    if max(float(page.mediabox.width), float(page.mediabox.height)) * dpi / 72 > 4000:
                        render.extend(["-scale-to", "4000"])
                    subprocess.run(
                        [*render, "-png", str(pdf_path), str(image_prefix)],
                        check=True, capture_output=True, timeout=timeout,
                    )
                    result = subprocess.run(
                        ["tesseract", str(image_prefix.with_suffix(".png")), "stdout",
                         "-l", languages, "--psm", "3"],
                        check=True, capture_output=True, text=True, timeout=timeout,
                    )
                    text = result.stdout
                    ocr_pages += 1
                except subprocess.TimeoutExpired as exc:
                    raise ValueError(
                        f"OCR timed out on page {number}/{total}. "
                        "Increase OCR_PAGE_TIMEOUT_SECONDS or lower OCR_DPI."
                    ) from exc
                except subprocess.CalledProcessError as exc:
                    logger.error("OCR command failed on page %d/%d", number, total)
                    raise ValueError(
                        f"OCR failed on page {number}/{total}. Check the PDF and OCR_LANGUAGES."
                    ) from exc
            texts.append(f"--- PDF PAGE {number} ---\n{text}")

    if not any(text.partition("\n")[2].strip() for text in texts):
        raise ValueError("No readable text found in PDF, including after OCR. Check scan quality.")
    result = "\n\n".join(texts)
    if cache_path:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        # A concurrent reader must only see a complete cache file.
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=cache_path.parent, delete=False,
        ) as cached:
            cached.write(result)
        os.replace(cached.name, cache_path)
    logger.info("PDF text extraction finished: %d pages, %d OCR pages, %d characters", total, ocr_pages, len(result))
    return result
