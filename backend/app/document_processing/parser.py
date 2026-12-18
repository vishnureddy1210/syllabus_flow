import io
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import pymupdf as fitz
import pytesseract
from docx import Document as DocxDocument
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from PIL import Image

from app.core.config import settings

MIN_DIGITAL_TEXT_CHARS = 30


class DocumentParseError(RuntimeError):
    """Raised when document text extraction or conversion fails."""


def _extract_pdf_headings(page: fitz.Page) -> list[str]:
    """Extract likely headings using font-size heuristics from PyMuPDF text dict."""
    try:
        page_dict = page.get_text("dict")
    except Exception:
        return []

    font_char_counts: Counter[float] = Counter()
    candidate_lines: list[tuple[str, float, bool]] = []

    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            line_text = "".join(span.get("text", "") for span in spans).strip()
            if not line_text:
                continue
            max_size = 0.0
            is_bold = False
            for span in spans:
                size = float(span.get("size", 0.0))
                flags = int(span.get("flags", 0))
                max_size = max(max_size, size)
                if flags & 16:  # bit 4 indicates bold in PyMuPDF
                    is_bold = True
                stripped_span = span.get("text", "").strip()
                if stripped_span:
                    font_char_counts[round(size, 1)] += len(stripped_span)
            candidate_lines.append((line_text, max_size, is_bold))

    if not font_char_counts:
        return []

    body_size = font_char_counts.most_common(1)[0][0]
    headings: list[str] = []
    for text, max_size, is_bold in candidate_lines:
        if len(text) > 140:
            continue
        if max_size >= body_size * 1.15 or (is_bold and max_size >= body_size and len(text) <= 80):
            headings.append(text)
    return headings


def _ocr_image(image: Image.Image) -> str:
    try:
        return pytesseract.image_to_string(image).strip()
    except pytesseract.TesseractNotFoundError as exc:
        raise DocumentParseError(
            "Tesseract OCR binary is not installed or not found on PATH"
        ) from exc
    except Exception as exc:
        raise DocumentParseError(f"OCR failed: {exc}") from exc


def _parse_pdf(data: bytes, max_pages: int) -> dict[str, Any]:
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise DocumentParseError(f"Corrupted or unreadable PDF file: {exc}") from exc

    try:
        if doc.needs_pass:
            raise DocumentParseError("Password-protected PDFs are not supported")

        page_count = doc.page_count
        if page_count <= 0:
            raise DocumentParseError("PDF contains zero pages")
        if page_count > max_pages:
            raise DocumentParseError(
                f"PDF has {page_count} pages, exceeding maximum limit of {max_pages} pages"
            )

        pages: list[dict[str, Any]] = []
        any_ocr_used = False

        for idx in range(page_count):
            page = doc.load_page(idx)
            digital_text = page.get_text("text").strip()
            headings = _extract_pdf_headings(page)
            ocr_used = False
            final_text = digital_text

            if len(digital_text) < MIN_DIGITAL_TEXT_CHARS:
                pix = page.get_pixmap(dpi=300)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                ocr_text = _ocr_image(img)
                if ocr_text:
                    final_text = ocr_text
                ocr_used = True
                any_ocr_used = True

            pages.append(
                {
                    "page_number": idx + 1,
                    "text": final_text,
                    "ocr_used": ocr_used,
                    "headings": headings,
                }
            )

        return {
            "page_count": page_count,
            "is_ocr_used": any_ocr_used,
            "pages": pages,
        }
    finally:
        doc.close()


def _parse_image(data: bytes) -> dict[str, Any]:
    try:
        with Image.open(io.BytesIO(data)) as img:
            rgb_img = img.convert("RGB")
            text = _ocr_image(rgb_img)
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError(f"Corrupted or unreadable image file: {exc}") from exc

    return {
        "page_count": 1,
        "is_ocr_used": True,
        "pages": [
            {
                "page_number": 1,
                "text": text,
                "ocr_used": True,
                "headings": [],
            }
        ],
    }


def _parse_docx(data: bytes) -> dict[str, Any]:
    try:
        doc = DocxDocument(io.BytesIO(data))
    except Exception as exc:
        raise DocumentParseError(f"Corrupted or unreadable DOCX file: {exc}") from exc

    lines: list[str] = []
    headings: list[str] = []

    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            style_name = (para.style.name if para.style else "") or ""
            if style_name.startswith("Heading") or style_name == "Title":
                headings.append(text)
                lines.append(text)
            elif "List" in style_name or (
                para._p.pPr is not None and para._p.pPr.numPr is not None
            ):
                lines.append(f"- {text}")
            else:
                lines.append(text)
        elif isinstance(child, CT_Tbl):
            table = Table(child, doc)
            for row in table.rows:
                cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                if any(cells):
                    lines.append(" | ".join(cells))

    return {
        "page_count": 1,
        "is_ocr_used": False,
        "pages": [
            {
                "page_number": 1,
                "text": "\n".join(lines),
                "ocr_used": False,
                "headings": headings,
            }
        ],
    }


def _convert_doc_to_docx(data: bytes, tmp_dir: Path) -> bytes:
    soffice_bin = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice_bin:
        raise DocumentParseError(
            "LibreOffice (soffice) is not installed; legacy .doc conversion is unavailable"
        )

    doc_path = tmp_dir / "input.doc"
    doc_path.write_bytes(data)

    profile_dir = tmp_dir / "lo_profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    profile_uri = profile_dir.as_uri()

    cmd = [
        soffice_bin,
        "--headless",
        f"-env:UserInstallation={profile_uri}",
        "--convert-to",
        "docx",
        "--outdir",
        str(tmp_dir),
        str(doc_path),
    ]

    try:
        result = subprocess.run(
            cmd,
            timeout=settings.LIBREOFFICE_TIMEOUT_SECONDS,
            capture_output=True,
            text=True,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise DocumentParseError(
            f"LibreOffice conversion timed out after {settings.LIBREOFFICE_TIMEOUT_SECONDS}s"
        ) from exc

    converted_path = tmp_dir / "input.docx"
    if result.returncode != 0 or not converted_path.exists():
        stderr = (result.stderr or result.stdout or "").strip()
        raise DocumentParseError(f"LibreOffice failed to convert .doc file: {stderr}")

    return converted_path.read_bytes()


def parse_document_bytes(
    data: bytes,
    file_type: str,
    max_pages: int | None = None,
) -> dict[str, Any]:
    """Extract structured raw_pages JSON from validated document bytes."""
    page_limit = max_pages if max_pages is not None else settings.MAX_DOCUMENT_PAGES
    tmp_dir_obj = tempfile.TemporaryDirectory()
    try:
        tmp_path = Path(tmp_dir_obj.name)
        if file_type == "pdf":
            return _parse_pdf(data, page_limit)
        if file_type in {"png", "jpeg"}:
            return _parse_image(data)
        if file_type == "docx":
            return _parse_docx(data)
        if file_type == "doc":
            docx_bytes = _convert_doc_to_docx(data, tmp_path)
            return _parse_docx(docx_bytes)
        raise DocumentParseError(f"Unsupported file type for parsing: {file_type}")
    finally:
        tmp_dir_obj.cleanup()
