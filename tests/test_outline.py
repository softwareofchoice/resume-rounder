import docx
import pytest
from conftest import RESUME

from app import outline as module
from app.config import LLM
from app.llm import LLMError
from app.outline import changed_texts, missing_words, read_outline
from app.resume import add_links, read_resume


def answers(monkeypatch, *outlines):
    prompts = []
    left = list(outlines)

    def ask(llm, system, prompt, answer):
        prompts.append(prompt)
        return left.pop(0)

    monkeypatch.setattr(module, "ask", ask)
    return prompts


def test_accepts_the_same_words_with_other_line_breaks(outline):
    assert changed_texts(outline, RESUME) == []
    assert missing_words(outline, RESUME) == []


def test_reports_words_left_out(outline):
    outline.sections[0].entries[0].bullets.pop(1)
    outline.contact.pop()
    lost = ["linkedin", "helped", "with", "meetings", "linkedin.com/in/zoe"]
    assert missing_words(outline, RESUME) == lost


def test_asks_again_when_the_wording_changed(monkeypatch, outline):
    wrong = outline.model_copy(deep=True)
    wrong.sections[0].entries[0].bullets[1] = "Led meetings"
    prompts = answers(monkeypatch, wrong, outline)
    assert read_outline(LLM(), RESUME) == outline
    assert "Led meetings" in prompts[1]

    answers(monkeypatch, wrong, wrong)
    with pytest.raises(LLMError, match="Led meetings"):
        read_outline(LLM(), RESUME)


def test_needs_bullet_points(monkeypatch, outline):
    outline.sections[0].entries[0].bullets = []
    answers(monkeypatch, outline)
    with pytest.raises(LLMError, match="no bullet points"):
        read_outline(LLM(), RESUME)


def test_adds_only_links_that_are_not_visible():
    text = "Me\nexample.com/me"
    links = ["https://www.example.com/me/", "https://github.com/me", "tel:1", "mailto:a@b.co"]
    assert add_links(text, links) == text + "\nLinks:\ngithub.com/me\na@b.co"
    assert add_links(text, links[:1]) == text


def test_finds_links_in_word_files(tmp_path):
    document = docx.Document()
    document.add_paragraph("LinkedIn " + "word " * 30)
    document.part.relate_to(
        "https://linkedin.com/in/me", docx.opc.constants.RELATIONSHIP_TYPE.HYPERLINK, True
    )
    document.save(tmp_path / "r.docx")
    assert read_resume(tmp_path / "r.docx").endswith("Links:\nlinkedin.com/in/me")
