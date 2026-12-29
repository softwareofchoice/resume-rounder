"""Sends one question to Claude or Ollama and returns a checked answer."""

import os

import anthropic
import httpx
from pydantic import BaseModel, ValidationError

from app.config import LLM

OLLAMA_ANSWER_TOKENS = 8192


class LLMError(Exception):
    """The message says what went wrong, in words for the user."""


def ask[T: BaseModel](llm: LLM, system: str, prompt: str, answer: type[T]) -> T:
    return (ask_claude if llm.provider == "anthropic" else ask_ollama)(llm, system, prompt, answer)


def ask_claude[T: BaseModel](llm: LLM, system: str, prompt: str, answer: type[T]) -> T:
    try:
        response = anthropic.Anthropic().beta.messages.parse(
            model=llm.model,
            max_tokens=16000,
            output_config={"effort": llm.effort},
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_format=answer,
            # If a safety check wrongly declines a posting, another model answers it.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except ValidationError as error:
        raise LLMError("Claude returned an incomplete answer. Try again.") from error
    except anthropic.APIConnectionError as error:
        raise LLMError("Could not reach the Claude API.") from error
    except anthropic.APIStatusError as error:
        if error.status_code == 401:
            raise LLMError("The Claude API rejected ANTHROPIC_API_KEY.") from error
        raise LLMError(f"Claude API: {error.message}") from error
    except (anthropic.AnthropicError, TypeError) as error:
        # The SDK raises TypeError when it finds no credentials at all.
        raise LLMError(
            "No usable Claude API key found. Set ANTHROPIC_API_KEY in resume-rounder's .env "
            "and restart it."
        ) from error
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        raise LLMError(f"Claude gave no usable answer ({response.stop_reason}). Try again.")
    return response.parsed_output


def ask_ollama[T: BaseModel](llm: LLM, system: str, prompt: str, answer: type[T]) -> T:
    # Ollama silently drops the start of a prompt that does not fit. About three
    # characters per token is a cautious estimate for English text.
    needed = (len(system) + len(prompt)) // 3 + OLLAMA_ANSWER_TOKENS
    if needed > llm.context_tokens:
        raise LLMError(
            f"This needs llm.context_tokens of about {needed} in config.yaml, "
            f"but it is {llm.context_tokens}."
        )
    url = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    try:
        response = httpx.post(
            f"{url}/api/chat",
            json={
                "model": llm.model,
                "stream": False,
                "format": answer.model_json_schema(),
                "options": {
                    "temperature": 0,
                    "num_ctx": llm.context_tokens,
                    "num_predict": OLLAMA_ANSWER_TOKENS,
                },
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=httpx.Timeout(1800, connect=10),
        )
        if response.status_code == 404:
            raise LLMError(
                f"Ollama does not have the model {llm.model}. "
                f"Download it with: ollama pull {llm.model}"
            )
        response.raise_for_status()
        return answer.model_validate_json(response.json()["message"]["content"])
    except httpx.ReadTimeout as error:
        raise LLMError("Ollama took longer than 30 minutes.") from error
    except httpx.TransportError as error:
        raise LLMError(f"Could not reach Ollama at {url}.") from error
    except httpx.HTTPStatusError as error:
        raise LLMError(f"Ollama returned HTTP {error.response.status_code}.") from error
    except (ValidationError, KeyError, ValueError) as error:
        raise LLMError("Ollama returned an incomplete answer. Try again.") from error
