import io

import pymupdf as fitz
from docx import Document as DocxDocument


def make_digital_pdf(pages: list[tuple[str, str]]) -> bytes:
    doc = fitz.open()
    for heading, body in pages:
        page = doc.new_page()
        page.insert_text((72, 72), heading, fontsize=18)
        page.insert_text((72, 115), body, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def make_image_only_pdf() -> bytes:
    """Create a PDF containing a blank/rasterized page with zero extractable text."""
    doc = fitz.open()
    page = doc.new_page()
    # Draw a rectangle instead of text so extractable text is empty -> triggers OCR
    page.draw_rect(fitz.Rect(50, 50, 200, 100), color=(0, 0, 0))
    data = doc.tobytes()
    doc.close()
    return data


def make_corrupted_pdf() -> bytes:
    return b"%PDF-1.4\n1 0 obj\n<< /Corrupted true >>\n%%EOF_BROKEN"


def make_docx_nested_and_tables() -> bytes:
    doc = DocxDocument()
    doc.add_heading("Unit 1: Discrete Mathematics", level=1)
    doc.add_paragraph("Set Theory and Relations", style="List Bullet")
    doc.add_paragraph("Equivalence Relations and Partitions", style="List Bullet 2")
    doc.add_paragraph("Partial Orders and Lattices", style="List Bullet 2")
    table = doc.add_table(rows=2, cols=3)
    table.cell(0, 0).text = "Module"
    table.cell(0, 1).text = "Topic"
    table.cell(0, 2).text = "Hours"
    table.cell(1, 0).text = "M1"
    table.cell(1, 1).text = "Graph Isomorphism"
    table.cell(1, 2).text = "6"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_multilingual_docx() -> bytes:
    doc = DocxDocument()
    doc.add_heading("Unité 1: Programmation et Mathématiques", level=1)
    doc.add_paragraph("Algorithmes de tri et complexité asymptotique.")
    doc.add_paragraph("गणना और डेटा संरचनाएं (Data Structures)")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_large_multipage_pdf(num_pages: int = 12) -> bytes:
    pages = [
        (
            f"Unit {i}: Advanced Topic {i}",
            ("Detailed syllabus content covering theory, proofs, and applications. " * 25),
        )
        for i in range(1, num_pages + 1)
    ]
    return make_digital_pdf(pages)
