import threading
import time
from io import BytesIO

import docx
import pypdf
import pytest
from conftest import JOB, RESUME
from fastapi.testclient import TestClient

from app import api, assess, tailor
from app import outline as outlines
from app.llm import LLMError
from app.outline import Outline

BODY = JOB.model_dump()


@pytest.fixture
def client(folder):
    with TestClient(api.app, base_url="http://localhost") as client:
        yield client


@pytest.fixture
def model(monkeypatch, outline):
    """Answers like an LLM, and counts the requests for each kind of answer."""
    calls = []

    def ask(llm, system, prompt, answer):
        calls.append(answer)
        if answer is Outline:
            return outline
        verdicts = [(1, 90, False), (2, 5, True), (3, 95, False)]
        return assess.Assessment(
            bullets=[
                assess.Verdict(id=number, score=score, remove=remove, reason="Because.")
                for number, score, remove in verdicts
            ]
        )

    monkeypatch.setattr(outlines, "ask", ask)
    monkeypatch.setattr(assess, "ask", ask)
    return calls


def get(client):
    return client.get("/api/resumes", params={"url": JOB.url})


def finish(client):
    for _ in range(200):
        result = get(client).json()
        if result["status"] != "running":
            return result
        time.sleep(0.02)
    pytest.fail("still running")


def test_tailors_a_resume(client, model):
    assert get(client).status_code == 404
    started = client.post("/api/resumes", json=BODY)
    assert started.status_code == 202
    result = finish(client)
    assert (result["status"], result["pages"], result["page_limit"]) == ("done", 1, 1)
    assert (result["outdated"], result["missing_words"]) == (False, [])
    files = f"/api/resumes/{started.json()['id']}"

    response = client.get(f"{files}/pdf")
    assert 'filename="Zo_ukasz_Resume.pdf"' in response.headers["content-disposition"]
    text = pypdf.PdfReader(BytesIO(response.content)).pages[0].extract_text()
    assert "Zoë Łukasz" in text
    assert "Backend Engineer, Acme & Sons <R&D>, Chicago, IL" in text
    assert "Helped with meetings" not in text
    assert text.index("Moved 40") < text.index("Built a Python")
    assert "by 30%." not in text  # The guidelines leave out the last period.

    document = docx.Document(BytesIO(client.get(f"{files}/docx").content))
    lines = [paragraph.text for paragraph in document.paragraphs]
    assert "Backend Engineer, Acme & Sons <R&D>, Chicago, IL\tJan 2022 – Present" in lines
    assert "Helped with meetings" not in lines

    assert client.patch(files, json={"removed": [3]}).status_code == 204
    text = pypdf.PdfReader(BytesIO(client.get(f"{files}/pdf").content)).pages[0].extract_text()
    assert "Helped with meetings" in text and "Moved 40" not in text


def test_sorts_each_version_of_the_resume_once(client, model, folder):
    client.post("/api/resumes", json=BODY)
    finish(client)
    client.post("/api/resumes", json=BODY)
    finish(client)
    assert model.count(Outline) == 1
    assert len(model) == 3
    (folder / "r.txt").write_text(RESUME + "More", encoding="utf-8")
    assert get(client).json()["outdated"]


def test_a_failure_keeps_the_earlier_result(client, model, monkeypatch):
    client.post("/api/resumes", json=BODY)
    finish(client)

    def broken(*_):
        raise LLMError("No key.")

    monkeypatch.setattr(assess, "ask", broken)
    client.post("/api/resumes", json=BODY)
    result = finish(client)
    assert (result["status"], result["problem"]) == ("failed", "No key.")
    assert len(result["sections"]) == 2


def test_one_at_a_time_for_each_job(client, model, monkeypatch):
    waiting = threading.Event()
    answer = assess.ask

    def slow(*args):
        waiting.wait(5)
        return answer(*args)

    monkeypatch.setattr(assess, "ask", slow)
    key = client.post("/api/resumes", json=BODY).json()["id"]
    assert client.post("/api/resumes", json=BODY).status_code == 409
    assert client.patch(f"/api/resumes/{key}", json={"removed": []}).status_code == 409
    assert client.get(f"/api/resumes/{key}/pdf").status_code == 404
    waiting.set()
    assert finish(client)["status"] == "done"


def test_a_restart_ends_what_was_running(folder):
    item = tailor.Tailored(
        id=tailor.resume_id(JOB.url), status="running", title="x", company="y", url=JOB.url
    )
    tailor.save(item)
    with TestClient(api.app, base_url="http://localhost") as client:
        assert "interrupted" in get(client).json()["problem"]


def test_status_and_config_problems(client, folder):
    assert client.get("/api/status").json()["resume"] == "r.txt"
    (folder / "r.txt").unlink()
    assert "not found" in client.get("/api/status").json()["problem"]
    client.post("/api/resumes", json=BODY)
    assert "not found" in finish(client)["problem"]


def test_refuses_other_websites_and_bad_ids(client):
    headers = {"origin": "https://evil.example"}
    assert client.post("/api/resumes", json=BODY, headers=headers).status_code == 403
    assert client.get("/api/resumes/..%2Fx/pdf").status_code in (404, 422)
    assert client.patch(f"/api/resumes/{'0' * 16}", json={"removed": []}).status_code == 404


def test_page_limit():
    assert [tailor.page_limit(years) for years in (None, 4, 10, 10.5, 25)] == [1, 1, 1, 2, 3]
