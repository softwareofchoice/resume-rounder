"""The REST API. job-tracker shows its results."""

import re
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Path, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

from app import render, tailor
from app.assess import Job, RatedSection
from app.config import ConfigError

ResumeId = Annotated[str, Path(pattern=r"^[0-9a-f]{16}$")]
TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class Status(BaseModel):
    problem: str | None  # What to fix in config.yaml or the resume.
    resume: str | None
    model: str | None
    provider: str | None


class Started(BaseModel):
    id: str


class Choice(BaseModel):
    removed: set[int]  # The numbers of all bullet points to leave out.


class TailoredResume(BaseModel):
    id: str
    status: Literal["running", "done", "failed"]
    problem: str | None
    title: str
    company: str
    url: str
    finished_at: datetime | None  # Null until the first success.
    made_by: str | None
    outdated: bool  # The resume in config.yaml has changed since.
    pages: int
    page_limit: int
    missing_words: list[str]  # In the original resume, but not in this one.
    sections: list[RatedSection]


@asynccontextmanager
async def lifespan(_: FastAPI):
    tailor.close_interrupted()
    yield


app = FastAPI(title="resume-rounder", lifespan=lifespan, redoc_url=None)


@app.middleware("http")
async def block_other_websites(request: Request, call_next):
    """Stops websites you visit from starting work that costs money.

    Browsers always say which site such a request comes from. Other programs do not.
    """
    origin = request.headers.get("origin")
    if origin is not None and urlsplit(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": "Cross-site requests are not allowed."}, status_code=403)
    return await call_next(request)


def busy() -> HTTPException:
    return HTTPException(409, "This resume is being tailored.")


def find(key: str) -> tailor.Tailored:
    item = tailor.load(key)
    if not item:
        raise HTTPException(404, "Tailored resume not found")
    return item


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/docs")


@app.get("/api/status")
def get_status() -> Status:
    """The resume and model that will be used, or why they cannot be."""
    try:
        config, _ = tailor.current_resume()
    except ConfigError as error:
        return Status(problem=str(error), resume=None, model=None, provider=None)
    return Status(
        problem=None, resume=config.resume, model=config.llm.model, provider=config.llm.provider
    )


@app.post("/api/resumes", status_code=202)
def start(job: Job) -> Started:
    """Starts tailoring the resume to a job, replacing an earlier result for the same `url`."""
    try:
        return Started(id=tailor.start(job))
    except tailor.Busy:
        raise busy() from None


@app.get("/api/resumes")
def get_resume(url: str) -> TailoredResume:
    """The resume tailored to the posting at `url`, and its progress."""
    item = find(tailor.resume_id(url))
    pages = 0
    outdated = False
    if item.sections:
        _, pages = render.pdf(item.name, item.contact, item.sections)
        try:
            outdated = tailor.digest(tailor.current_resume()[1]) != item.source
        except ConfigError:
            pass  # The status says so.
    return TailoredResume(**item.model_dump(), pages=pages, outdated=outdated)


@app.patch("/api/resumes/{key}", status_code=204)
def choose(key: ResumeId, choice: Choice) -> None:
    """Sets which bullet points are left out."""
    try:
        if not tailor.choose(key, choice.removed):
            raise HTTPException(404, "Tailored resume not found")
    except tailor.Busy:
        raise busy() from None


@app.get("/api/resumes/{key}/{kind}", response_class=Response)
def get_file(key: ResumeId, kind: Literal["pdf", "docx"]) -> Response:
    item = find(key)
    if not item.sections:
        raise HTTPException(404, "This resume is not ready")
    parts = (item.name, item.contact, item.sections)
    content = render.pdf(*parts)[0] if kind == "pdf" else render.word(*parts)
    # Only plain letters, because headers cannot hold others.
    name = "_".join(re.findall(r"[A-Za-z0-9]+", item.name)) or "Tailored"
    return Response(
        content,
        media_type=TYPES[kind],
        headers={"content-disposition": f'inline; filename="{name}_Resume.{kind}"'},
    )
