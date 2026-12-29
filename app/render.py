"""Writes the tailored resume as PDF and Word, in the layout r/EngineeringResumes recommends.

One column, black text, 10.5 points, Calibri or its free twin Carlito, and no graphics.
"""

import re
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Table

from app.assess import RatedEntry, RatedSection

FONTS = Path(__file__).parent / "fonts"
pdfmetrics.registerFont(TTFont("Carlito", FONTS / "Carlito-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Carlito-Bold", FONTS / "Carlito-Bold.ttf"))
pdfmetrics.registerFontFamily("Carlito", normal="Carlito", bold="Carlito-Bold")

MARGIN = 0.6
SIZE = 10.5
DATES_WIDTH = 1.7


def entry_heading(entry: RatedEntry) -> tuple[str, str]:
    """The bold part, and the rest."""
    first, *rest = [text for text in (entry.title, entry.organization, entry.location) if text] or [
        ""
    ]
    return first, "".join(f", {text}" for text in rest)


def label(line: str) -> tuple[str, str]:
    """Splits "Languages: Python, Go" so the label can be bold."""
    match = re.match(r"([^:,.]{1,40}:)(\s.+)", line)
    return (match[1], match[2]) if match else ("", line)


def kept(entry: RatedEntry) -> list[str]:
    return [bullet.text.removesuffix(".") for bullet in entry.bullets if not bullet.removed]


def style(name: str, **settings) -> ParagraphStyle:
    defaults = {"fontName": "Carlito", "fontSize": SIZE, "leading": SIZE * 1.2}
    return ParagraphStyle(name, **defaults | settings)


TEXT = style("text")
NAME = style("name", fontName="Carlito-Bold", fontSize=18, leading=22, alignment=TA_CENTER)
CONTACT = style("contact", alignment=TA_CENTER)
HEADING = style(
    "heading", fontName="Carlito-Bold", fontSize=12, leading=14, spaceBefore=7, keepWithNext=1
)
DATES = style("dates", alignment=TA_RIGHT)
BULLET = style("bullet", leftIndent=12, bulletIndent=2, spaceBefore=1)


def pdf(name: str, contact: list[str], sections: list[RatedSection]) -> tuple[bytes, int]:
    """Returns the file and its number of pages."""

    def bold(first: str, rest: str) -> str:
        return f"<b>{escape(first)}</b>{escape(rest)}"

    story = [Paragraph(escape(name), NAME), Paragraph(escape(" | ".join(contact)), CONTACT)]
    for section in sections:
        rule = HRFlowable(width="100%", thickness=0.6, color="black", spaceBefore=1, spaceAfter=3)
        rule.keepWithNext = 1
        story += [Paragraph(escape(section.heading), HEADING), rule]
        story += [Paragraph(bold(*label(line)), TEXT) for line in section.lines]
        for entry in section.entries:
            row = Table(
                [
                    [
                        Paragraph(bold(*entry_heading(entry)), TEXT),
                        Paragraph(escape(entry.dates), DATES),
                    ]
                ],
                colWidths=[(8.5 - 2 * MARGIN - DATES_WIDTH) * inch, DATES_WIDTH * inch],
                style=[
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ],
            )
            row.keepWithNext = 1 if entry.details or kept(entry) else 0
            story.append(row)
            story += [Paragraph(escape(line), TEXT) for line in entry.details]
            story += [Paragraph(escape(text), BULLET, bulletText="•") for text in kept(entry)]

    output = BytesIO()
    # The frame inside the page has 6 points of padding of its own.
    side = MARGIN * inch - 6
    document = SimpleDocTemplate(
        output,
        pagesize=LETTER,
        leftMargin=side,
        rightMargin=side,
        topMargin=0.5 * inch - 6,
        bottomMargin=0.5 * inch - 6,
        title=f"{name} Resume",
        author=name,
    )
    document.build(story)
    return output.getvalue(), document.page


def word(name: str, contact: list[str], sections: list[RatedSection]) -> bytes:
    document = docx.Document()
    page = document.sections[0]
    page.page_width, page.page_height = Inches(8.5), Inches(11)
    page.left_margin = page.right_margin = Inches(MARGIN)
    page.top_margin = page.bottom_margin = Inches(0.5)
    document.core_properties.title = f"{name} Resume"
    document.core_properties.author = name

    for style_name, size in (("Normal", SIZE), ("Title", 18), ("Heading 1", 12)):
        used = document.styles[style_name]
        used.font.name = "Calibri"
        used.font.size = Pt(size)
        used.font.bold = style_name != "Normal"
        used.font.color.rgb = RGBColor(0, 0, 0)
        # The built-in heading styles name a theme font, which would win over Calibri.
        fonts = used.element.rPr.rFonts
        for key in [key for key in fonts.attrib if key.endswith("Theme")]:
            del fonts.attrib[key]
        used.paragraph_format.space_before = Pt(7 if style_name == "Heading 1" else 0)
        used.paragraph_format.space_after = Pt(3 if style_name == "Heading 1" else 0)
        used.paragraph_format.line_spacing = 1
    set_border(document.styles["Title"], None)
    set_border(document.styles["Heading 1"], "single")
    bullets = document.styles["List Bullet"].paragraph_format
    bullets.left_indent, bullets.first_line_indent = Inches(0.17), Inches(-0.14)
    bullets.space_before = Pt(1)

    document.add_paragraph(name, "Title").alignment = WD_ALIGN_PARAGRAPH.CENTER
    document.add_paragraph(" | ".join(contact)).alignment = WD_ALIGN_PARAGRAPH.CENTER
    for section in sections:
        document.add_paragraph(section.heading, "Heading 1")
        for line in section.lines:
            add_line(document, *label(line))
        for entry in section.entries:
            row = add_line(document, *entry_heading(entry))
            if entry.dates:
                row.paragraph_format.tab_stops.add_tab_stop(
                    Inches(8.5 - 2 * MARGIN), WD_TAB_ALIGNMENT.RIGHT
                )
                row.add_run(f"\t{entry.dates}")
            row.paragraph_format.space_before = Pt(2)
            row.paragraph_format.keep_with_next = bool(entry.details or kept(entry))
            for line in entry.details:
                document.add_paragraph(line)
            for text in kept(entry):
                document.add_paragraph(text, "List Bullet")

    output = BytesIO()
    document.save(output)
    return output.getvalue()


def add_line(document, first: str, rest: str):
    paragraph = document.add_paragraph()
    paragraph.add_run(first).bold = True
    paragraph.add_run(rest)
    return paragraph


def set_border(used, line: str | None) -> None:
    properties = used.element.get_or_add_pPr()
    for old in properties.findall(qn("w:pBdr")):
        properties.remove(old)
    if line:
        borders = OxmlElement("w:pBdr")
        bottom = OxmlElement("w:bottom")
        for key, value in {"val": line, "sz": "4", "space": "1", "color": "000000"}.items():
            bottom.set(qn(f"w:{key}"), value)
        borders.append(bottom)
        properties.insert_element_before(borders, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc")
