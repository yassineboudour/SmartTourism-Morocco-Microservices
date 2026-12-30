"""Local Ollama configuration and provider."""
from dataclasses import dataclass, field
import os

import requests


class ProviderError(RuntimeError):
    pass


def _bounded_int(env_name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(env_name)
    if raw is None or raw.strip() == "":
        return default
    value = int(raw.strip())
    if not minimum <= value <= maximum:
        raise ValueError(f"{env_name} must be between {minimum} and {maximum}")
    return value


def _optional_thread_count() -> int | None:
    raw = os.getenv("OLLAMA_NUM_THREAD", "").strip()
    if not raw:
        return None
    value = int(raw)
    if not 1 <= value <= 8:
        raise ValueError("OLLAMA_NUM_THREAD must be between 1 and 8")
    return value


@dataclass(frozen=True)
class Ollama:
    model: str = "qwen2.5:1.5b"
    timeout: float = 90
    base_url: str = field(default_factory=lambda: os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/"))
    num_ctx: int = field(default_factory=lambda: _bounded_int("OLLAMA_NUM_CTX", 1536, 512, 4096))
    num_predict: int = field(default_factory=lambda: _bounded_int("OLLAMA_NUM_PREDICT", 120, 48, 256))
    keep_alive: str = field(default_factory=lambda: os.getenv("OLLAMA_KEEP_ALIVE", "2m").strip() or "2m")
    num_thread: int | None = field(default_factory=_optional_thread_count)

    def __post_init__(self):
        if not 512 <= self.num_ctx <= 4096:
            raise ValueError("OLLAMA_NUM_CTX must be between 512 and 4096")
        if not 48 <= self.num_predict <= 256:
            raise ValueError("OLLAMA_NUM_PREDICT must be between 48 and 256")
        if self.num_thread is not None and not 1 <= self.num_thread <= 8:
            raise ValueError("OLLAMA_NUM_THREAD must be between 1 and 8")

    def generate(self, system, payload, schema):
        options = {"temperature": 0, "num_ctx": self.num_ctx, "num_predict": self.num_predict}
        if self.num_thread is not None:
            options["num_thread"] = self.num_thread
        try:
            # Ignore proxy environment variables for local traffic.
            with requests.Session() as session:
                session.trust_env = False
                response = session.post(f"{self.base_url}/api/chat", json={
                    "model": self.model, "stream": False, "format": schema,
                    "keep_alive": self.keep_alive,
                    "options": options,
                    "messages": [{"role": "system", "content": system},
                                 {"role": "user", "content": payload}],
                }, timeout=(3, self.timeout), allow_redirects=False)
                response.raise_for_status()
                content = response.json()["message"]["content"]
                if not isinstance(content, str) or not content.strip():
                    raise ProviderError("llm_unavailable")
                return content
        except requests.Timeout as error:
            raise ProviderError("llm_timeout") from error
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            raise ProviderError("llm_unavailable") from error
