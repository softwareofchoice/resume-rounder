"""Reads the parts of job-listing-app's config.yaml that this app needs."""

import os
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, Field, ValidationError

CONFIG_PATH = Path(os.environ.get("CONFIG_PATH", "config/config.yaml"))

Text = Annotated[str, Field(min_length=1)]


class ConfigError(Exception):
    """A problem the user can fix by editing their config or resume."""


# Other settings are ignored: job-listing-app checks its own.
class LLM(BaseModel):
    provider: Literal["anthropic", "ollama"] = "anthropic"
    model: Text = "claude-opus-5-6"
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    context_tokens: int = Field(16384, ge=4096)


class Config(BaseModel):
    resume: Text
    years_of_experience: float | None = Field(None, ge=0, le=70)
    llm: LLM = LLM()


def load_config() -> Config:
    path = CONFIG_PATH
    try:
        return Config.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        raise ConfigError(
            f"{path} not found. Set up job-listing-app first, or set CONFIG_DIR in .env."
        ) from None
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"Could not read {path}: {error}") from None
    except yaml.YAMLError as error:
        raise ConfigError(f"{path} is not valid YAML: {error}") from None
    except ValidationError as error:
        details = "; ".join(
            f"{'.'.join(str(part) for part in item['loc']) or 'file'}: {item['msg']}"
            for item in error.errors()
        )
        raise ConfigError(f"{path} has a problem. {details}") from None
