"""Tailors the resume to a job in the background, and stores the results as files."""

import hashlib
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

from app.assess import KEEP_AT_LEAST, Job, RatedSection, assess
from app.config import CONFIG_PATH, LLM, Config, ConfigError, load_config
from app.llm import LLMError
from app.outline import INSTRUCTIONS, Outline, missing_words, read_outline
from app.render import fits_one_page
from app.resume import read_resume

DATA = Path(os.environ.get("DATA_DIR", "data"))
changing = threading.Lock()
outlining = threading.Lock()


class Tailored(BaseModel):
    id: str
    status: Literal["running", "done", "failed"]
    problem: str | None = None
    title: str
    company: str
    url: str
    # The rest is empty until the first success, and stays if a later attempt fails.
    finished_at: datetime | None = None
    made_by: str | None = None
    source: str | None = None
    name: str = ""
    contact: list[str] = []
    sections: list[RatedSection] = []
    missing_words: list[str] = []


class Busy(Exception):
    pass


def digest(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:16]


def resume_id(url: str) -> str:
    """Based on the posting's address, because job-listing-app's own numbers can be reused."""
    return digest(url)


def write(path: Path, item: BaseModel) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(item.model_dump_json(), encoding="utf-8")
    temporary.replace(path)


def load(key: str) -> Tailored | None:
    try:
        return Tailored.model_validate_json((DATA / f"{key}.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def save(item: Tailored) -> None:
    write(DATA / f"{item.id}.json", item)


def current_resume() -> tuple[Config, str]:
    config = load_config()
    return config, read_resume(CONFIG_PATH.parent / config.resume)


def get_outline(llm: LLM, text: str) -> Outline:
    """Reads each version of the resume only once with each model."""
    path = DATA / f"outline-{digest(INSTRUCTIONS, llm.provider, llm.model, text)}.json"
    with outlining:
        try:
            return Outline.model_validate_json(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValidationError):
            outline = read_outline(llm, text)
            write(path, outline)
            return outline


def shorten(name: str, contact: list[str], sections: list[RatedSection]) -> None:
    """Leaves out the least useful bullet points until the resume fits on one page."""
    while not fits_one_page(name, contact, sections):
        choices = []
        for section in sections:
            for entry in section.entries:
                kept = [bullet for bullet in entry.bullets if not bullet.removed]
                if len(kept) > KEEP_AT_LEAST:
                    choices.append(kept[-1])  # They are sorted, the best first.
        if not choices:
            return  # job-tracker says that it is too long.
        worst = min(choices, key=lambda bullet: 50 if bullet.score is None else bullet.score)
        worst.removed = True
        worst.reason += " Left out to fit one page."


def start(job: Job) -> str:
    key = resume_id(job.url)
    with changing:
        item = load(key) or Tailored(
            id=key, status="running", title=job.title, company=job.company, url=job.url
        )
        if item.status == "running" and (DATA / f"{key}.json").exists():
            raise Busy
        item.status, item.problem = "running", None
        item.title, item.company = job.title, job.company
        save(item)
    threading.Thread(target=run, args=[job, item], daemon=True).start()
    return key


def run(job: Job, item: Tailored) -> None:
    try:
        config, text = current_resume()
        outline = get_outline(config.llm, text)
        sections = assess(config.llm, job, outline)
        shorten(outline.name, outline.contact, sections)
        item.sections = sections
        item.name, item.contact = outline.name, outline.contact
        item.missing_words = missing_words(outline, text)
        item.source = digest(text)
        item.made_by = config.llm.model
        item.finished_at = datetime.now(UTC)
        item.status = "done"
    except (ConfigError, LLMError) as error:
        item.status, item.problem = "failed", str(error)
    except Exception as error:
        item.status, item.problem = "failed", f"Unexpected error: {error!r}"
        raise
    finally:
        with changing:
            save(item)


def choose(key: str, removed: set[int]) -> Tailored | None:
    """Stores which bullet points the user wants to leave out."""
    with changing:
        item = load(key)
        if not item:
            return None
        if item.status == "running":
            raise Busy
        for section in item.sections:
            for entry in section.entries:
                for bullet in entry.bullets:
                    bullet.removed = bullet.id in removed
        save(item)
        return item


def close_interrupted() -> None:
    for path in DATA.glob("*.json"):
        if path.name.startswith("outline-"):
            continue
        item = load(path.stem)
        if item.status == "running":
            item.status, item.problem = "failed", "This was interrupted. Try again."
            save(item)
