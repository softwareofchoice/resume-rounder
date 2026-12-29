import json

import httpx
import pytest

from app import llm
from app.assess import Assessment
from app.config import LLM

OLLAMA = LLM(provider="ollama", model="small")


def answer(monkeypatch, status=200, content='{"bullets": []}'):
    def post(url, **settings):
        request = httpx.Request("POST", url)
        return httpx.Response(status, json={"message": {"content": content}}, request=request)

    monkeypatch.setattr(httpx, "post", post)


def test_ollama(monkeypatch):
    answer(monkeypatch)
    assert llm.ask(OLLAMA, "s", "p", Assessment).bullets == []
    for settings, message in [
        ({"status": 404}, "ollama pull small"),
        ({"status": 500}, "HTTP 500"),
        ({"content": json.dumps({"x": 1})}, "incomplete"),
    ]:
        answer(monkeypatch, **settings)
        with pytest.raises(llm.LLMError, match=message):
            llm.ask(OLLAMA, "s", "p", Assessment)


def test_ollama_refuses_a_prompt_that_does_not_fit():
    with pytest.raises(llm.LLMError, match="context_tokens"):
        llm.ask(OLLAMA, "s", "p" * 40_000, Assessment)
