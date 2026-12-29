"""Writes the tailored resume as PDF and Word, in the layout r/EngineeringResumes recommends.

One column, black text, Calibri or its free twin Carlito, and no graphics. The text size,
margins and spacing are chosen to fill one page without going over.
"""

import re
from dataclasses import dataclass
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

DATES_WIDTH = 1.7
LINE = 1.2


@dataclass(frozen=True)
class Layout:
    size: float  # Points.
    margin: float  # Inches, at the sides.
    edge: float  # Inches, at the top and bottom.
    space: float  # Multiplies the space between sections, entries and bullet points.


# From roomy to tight, as size, edge and space. The guidelines allow no less than 10.5 points
# and 0.4 inches.
LEVELS = [
    (11.5, 0.7, 2.5),
    (11, 0.7, 2),
    (11, 0.6, 1.5),
    (10.5, 0.6, 1.5),
    (10.5, 0.5, 1),
    (10.5, 0.45, 0.7),
    (10.5, 0.4, 0.4),
]
MARGINS = [0.75, 0.7, 0.65, 0.6, 0.55, 0.5]
TIGHT_MARGINS = [0.5, 0.45, 0.4]
TIGHTEST = Layout(10.5, 0.4, 0.4, 0.4)
# This many words or fewer alone on the last line of a bullet point waste a line.
SHORT_LINE = 4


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


def pdf(name: str, contact: list[str], sections: list[RatedSection]) -> tuple[bytes, int]:
    """Returns the file and its number of pages."""
    return fit(name, contact, sections)[1:]


def fit(name: str, contact: list[str], sections: list[RatedSection]) -> tuple[Layout, bytes, int]:
    """Uses the roomiest level that fits on one page, or else the tightest layout.

    Within a level, the margin that leaves the fewest bullet points with a short last line wins.
    """
    for level in LEVELS:
        size, edge, space = level
        best = None
        for margin in TIGHT_MARGINS if level == LEVELS[-1] else MARGINS:
            layout = Layout(size, margin, edge, space)
            content, pages, short = build_pdf(layout, name, contact, sections)
            if pages == 1 and (best is None or short < best[0]):
                best = short, layout, content
        if best:
            return best[1], best[2], 1
    content, pages, _ = build_pdf(TIGHTEST, name, contact, sections)
    return TIGHTEST, content, pages


def fits_one_page(name: str, contact: list[str], sections: list[RatedSection]) -> bool:
    return build_pdf(TIGHTEST, name, contact, sections)[1] == 1


def build_pdf(
    layout: Layout, name: str, contact: list[str], sections: list[RatedSection]
) -> tuple[bytes, int, int]:
    """Returns the file, its number of pages, and how many bullet points end in a short line."""

    def bold(first: str, rest: str) -> str:
        return f"<b>{escape(first)}</b>{escape(rest)}"

    def style(**settings) -> ParagraphStyle:
        defaults = {
            "fontName": "Carlito",
            "fontSize": layout.size,
            "leading": layout.size * LINE,
        }
        return ParagraphStyle("", **defaults | settings)

    title_style = style(fontName="Carlito-Bold", fontSize=18, leading=22, alignment=TA_CENTER)
    centered = style(alignment=TA_CENTER)
    heading_style = style(
        fontName="Carlito-Bold",
        fontSize=layout.size + 1.5,
        leading=(layout.size + 1.5) * LINE,
        spaceBefore=7 * layout.space,
        keepWithNext=1,
    )
    text_style = style()
    dates_style = style(alignment=TA_RIGHT)
    bullet_style = style(leftIndent=12, bulletIndent=2, spaceBefore=layout.space)

    bullets = []
    story = [
        Paragraph(escape(name), title_style),
        Paragraph(escape(" | ".join(contact)), centered),
    ]
    for section in sections:
        rule = HRFlowable(width="100%", thickness=0.6, color="black", spaceBefore=1, spaceAfter=3)
        rule.keepWithNext = 1
        story += [Paragraph(escape(section.heading), heading_style), rule]
        story += [Paragraph(bold(*label(line)), text_style) for line in section.lines]
        for entry in section.entries:
            row = Table(
                [
                    [
                        Paragraph(bold(*entry_heading(entry)), text_style),
                        Paragraph(escape(entry.dates), dates_style),
                    ]
                ],
                colWidths=[(8.5 - 2 * layout.margin - DATES_WIDTH) * inch, DATES_WIDTH * inch],
                style=[
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 2 * layout.space),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ],
            )
            row.keepWithNext = 1 if entry.details or kept(entry) else 0
            story.append(row)
            story += [Paragraph(escape(line), text_style) for line in entry.details]
            points = [Paragraph(escape(text), bullet_style, bulletText="•") for text in kept(entry)]
            story += points
            bullets += points

    output = BytesIO()
    # The frame inside the page has 6 points of padding of its own.
    side = layout.margin * inch - 6
    edge = layout.edge * inch - 6
    document = SimpleDocTemplate(
        output,
        pagesize=LETTER,
        leftMargin=side,
        rightMargin=side,
        topMargin=edge,
        # A little less room than in Word, so that the Word file also fits.
        bottomMargin=edge + 8,
        title=f"{name} Resume",
        author=name,
    )
    document.build(story)
    return output.getvalue(), document.page, sum(ends_short(bullet) for bullet in bullets)


def ends_short(paragraph: Paragraph) -> bool:
    lines = paragraph.blPara.lines
    # Each line is its unused width and its words.
    return len(lines) > 1 and len(lines[-1][1]) <= SHORT_LINE


def word(name: str, contact: list[str], sections: list[RatedSection]) -> bytes:
    layout, _, _ = fit(name, contact, sections)
    document = docx.Document()
    page = document.sections[0]
    page.page_width, page.page_height = Inches(8.5), Inches(11)
    page.left_margin = page.right_margin = Inches(layout.margin)
    page.top_margin = page.bottom_margin = Inches(layout.edge)
    document.core_properties.title = f"{name} Resume"
    document.core_properties.author = name

    heading_size = layout.size + 1.5
    for style_name, size, line in (
        ("Normal", layout.size, layout.size * LINE),
        ("Title", 18, 22),
        ("Heading 1", heading_size, heading_size * LINE),
    ):
        used = document.styles[style_name]
        used.font.name = "Calibri"
        used.font.size = Pt(size)
        used.font.bold = style_name != "Normal"
        used.font.color.rgb = RGBColor(0, 0, 0)
        # The built-in heading styles name a theme font, which would win over Calibri.
        fonts = used.element.rPr.rFonts
        for key in [key for key in fonts.attrib if key.endswith("Theme")]:
            del fonts.attrib[key]
        used.paragraph_format.space_before = Pt(
            7 * layout.space if style_name == "Heading 1" else 0
        )
        used.paragraph_format.space_after = Pt(3 if style_name == "Heading 1" else 0)
        used.paragraph_format.line_spacing = Pt(line)
    set_border(document.styles["Title"], None)
    set_border(document.styles["Heading 1"], "single")
    list_style = document.styles["List Bullet"]
    bullets = list_style.paragraph_format
    bullets.left_indent, bullets.first_line_indent = Inches(0.17), Inches(-0.14)
    bullets.space_before = Pt(layout.space)
    # Would drop the space between bullet points.
    for setting in list_style.element.pPr.findall(qn("w:contextualSpacing")):
        list_style.element.pPr.remove(setting)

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
                    Inches(8.5 - 2 * layout.margin), WD_TAB_ALIGNMENT.RIGHT
                )
                row.add_run(f"\t{entry.dates}")
            row.paragraph_format.space_before = Pt(2 * layout.space)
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
