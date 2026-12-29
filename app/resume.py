"""Reads the text of a resume."""

import re
from pathlib import Path

import docx
import pypdf

from app.config import ConfigError


def read_resume(path: Path) -> str:
    if not path.is_file():
        raise ConfigError(f"Resume {path} not found. Check 'resume' in config.yaml.")
    try:
        match path.suffix.lower():
            case ".pdf":
                pages = pypdf.PdfReader(path).pages
                text = "\n".join(page.extract_text() for page in pages)
                text = add_links(text, pdf_links(pages))
            case ".docx":
                document = docx.Document(str(path))
                links = [rel.target_ref for rel in document.part.rels.values() if rel.is_external]
                text = add_links(docx_text(document), links)
            case ".txt" | ".md":
                text = path.read_text(encoding="utf-8")
            case _:
                raise ConfigError(f"Resume {path.name} must be a .pdf, .docx, .txt or .md file.")
    except ConfigError:
        raise
    except Exception as error:  # The parsers raise many types for damaged files.
        raise ConfigError(f"Could not read resume {path.name}: {error}") from error

    text = text.strip()
    if len(text) < 100:
        raise ConfigError(
            f"Found almost no text in {path.name}. A scanned resume has no readable text; "
            "export it from your word processor instead."
        )
    return text


def squash(text: str) -> str:
    """Only the letters and digits, so that line breaks and spacing do not matter."""
    return re.sub(r"[\W_]", "", text).casefold()


def pdf_links(pages) -> list[str]:
    actions = [
        annotation.get_object().get("/A") for page in pages for annotation in page.annotations or []
    ]
    return [str(action.get_object().get("/URI", "")) for action in actions if action]


def add_links(text: str, links: list[str]) -> str:
    """Adds web addresses that are hidden behind words such as "LinkedIn"."""
    seen = squash(text)
    hidden = []
    for link in dict.fromkeys(links):
        address = re.sub(r"^(https?://(www\.)?|mailto:)", "", link).rstrip("/")
        if link.startswith(("http", "mailto:")) and squash(address) not in seen:
            hidden.append(address)
    return "\n".join([text, "Links:", *hidden]) if hidden else text


def docx_text(document) -> str:
    """Text of paragraphs and tables, in reading order. Many resumes use tables for layout."""

    def walk(container):
        for block in container.iter_inner_content():
            if isinstance(block, docx.table.Table):
                for row in block.rows:
                    seen = set()
                    for cell in row.cells:
                        if cell._tc not in seen:  # Merged cells are repeated.
                            seen.add(cell._tc)
                            yield from walk(cell)
            else:
                yield block.text

    return "\n".join(walk(document))
