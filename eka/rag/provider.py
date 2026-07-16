"""Generation provider adapter.

One small interface so the generation backend is swappable without touching
the pipeline: BytePlus ModelArk (whose runtime API is OpenAI-compatible,
base URL like https://ark.<region>.bytepluses.com/api/v3), OpenAI, or any
self-hosted OpenAI-compatible server (vLLM, Ollama, ...).

When no provider is configured the pipeline falls back to a deterministic
extractive composer (see answer.py), so the demo runs fully offline.
"""

import os
from pathlib import Path

import requests
from dotenv import load_dotenv


class OpenAICompatGenerator:
    def __init__(self, base_url: str, api_key: str, model: str, timeout: float = 90.0):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.name = f"openai-compat:{model}"

    def generate(self, system: str, user: str) -> str:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if "api.openai.com" in self.base_url:
            payload["max_completion_tokens"] = 800
        else:
            payload.update({"temperature": 0, "max_tokens": 800})
        r = requests.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=payload,
            timeout=self.timeout,
        )
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


def generator_from_env() -> OpenAICompatGenerator | None:
    """Configured via EKA_LLM_BASE_URL, EKA_LLM_API_KEY, EKA_LLM_MODEL."""
    # Local development convenience.  The file is ignored by Git and loading
    # it here keeps Streamlit, CLI scripts and tests consistent.
    load_dotenv(Path(__file__).resolve().parents[2] / ".env.local", override=False)
    key = os.environ.get("EKA_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY", "")
    base = os.environ.get("EKA_LLM_BASE_URL")
    model = os.environ.get("EKA_LLM_MODEL")
    if key and not base and not model:
        base, model = "https://api.openai.com/v1", "gpt-5.4-mini"
    if base and model:
        return OpenAICompatGenerator(base, key, model)
    return None
