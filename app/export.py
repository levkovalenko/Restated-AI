"""Export the consolidated structured document without inventing legal text."""
import io
import os
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, LongTable, TableStyle

from .models import ContractModel


def _fonts():
    normal = os.getenv("PDF_FONT_PATH")
    bold = os.getenv("PDF_FONT_BOLD_PATH")
    if not normal:
        candidates = [
            ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
        ]
        for n, b in candidates:
            if Path(n).is_file():
                normal, bold = n, b
                break
    if normal:
        if "RestatedSans" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("RestatedSans", normal))
            pdfmetrics.registerFont(TTFont("RestatedSansBold", bold if bold and Path(bold).is_file() else normal))
            pdfmetrics.registerFontFamily("RestatedSans", normal="RestatedSans", bold="RestatedSansBold")
        return "RestatedSans", "RestatedSansBold"
    return "Helvetica", "Helvetica-Bold"


def _safe(value):
    return escape(str(value or "")).replace("\n", "<br/>")


def generate_pdf_export(contract: ContractModel) -> bytes:
    font, bold = _fonts()
    if font == "Helvetica":
        # Fail explicitly instead of exporting unreadable Cyrillic text.
        if any(ord(ch) > 255 for ch in str(contract.clauses) + contract.filename):
            raise ValueError("Install DejaVu Sans or set PDF_FONT_PATH to a Unicode TrueType font")
    clauses = contract.clauses or []
    max_columns = max((len(c["table"]["columns"]) for c in clauses if c.get("table")), default=0)
    pagesize = landscape(A4) if max_columns >= 5 else A4
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=pagesize, leftMargin=42, rightMargin=42,
                            topMargin=42, bottomMargin=42)
    body = ParagraphStyle("Body", fontName=font, fontSize=10, leading=14, spaceAfter=6)
    heading = ParagraphStyle("Heading", parent=body, fontName=bold, fontSize=12,
                             leading=16, spaceBefore=10, keepWithNext=True)
    title = ParagraphStyle("Title", parent=heading, fontSize=16, leading=20)
    cell = ParagraphStyle("Cell", parent=body, fontSize=8, leading=11, spaceAfter=0)
    head_cell = ParagraphStyle("HeadCell", parent=cell, fontName=bold)
    story = [
        Paragraph("Consolidated agreement / " + _safe(contract.filename), title),
        Paragraph("Working consolidated edition. Source amendments:", body),
    ]
    for amendment in contract.amendments:
        story.append(Paragraph(_safe(amendment.description or amendment.filename), body))
    story.append(Spacer(1, 12))
    for clause in clauses:
        if clause.get("header"):
            story.append(Paragraph(_safe(clause["header"]), heading))
        if clause.get("table"):
            table = clause["table"]
            values = [[Paragraph(_safe(c["label"]), head_cell) for c in table["columns"]]]
            values.extend([
                [Paragraph(_safe(value), cell) for value in row["cells"]]
                for row in table["rows"]
            ])
            width = (doc.width - 12) / len(table["columns"])
            grid = LongTable(values, colWidths=[width] * len(table["columns"]),
                             repeatRows=1, splitByRow=1, splitInRow=1, hAlign="LEFT")
            grid.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.extend([grid, Spacer(1, 10)])
        else:
            for paragraph in clause.get("text", "").split("\n\n"):
                if paragraph:
                    story.append(Paragraph(_safe(paragraph), body))
        side_letter = (clause.get("metadata") or {}).get("side_letter_text")
        if side_letter:
            story.append(Paragraph("Side letter / exception: " + _safe(side_letter), body))

    def page_number(canvas, document):
        canvas.saveState()
        canvas.setFont(font, 9)
        canvas.drawRightString(pagesize[0] - 42, 24, str(document.page))
        canvas.restoreState()

    doc.build(story, onFirstPage=page_number, onLaterPages=page_number)
    return buffer.getvalue()
