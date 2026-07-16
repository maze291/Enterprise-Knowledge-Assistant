"""Dense embedding providers behind one small interface.

The default `LsaEmbedder` is a TF-IDF + truncated-SVD (latent semantic
analysis) model fitted on the ingested corpus: fully offline, deterministic
and dependency-light, so the whole demo runs without any API key. It is an
honest stand-in, not a state-of-the-art embedding; production deployments
swap in `OpenAICompatEmbedder` (works with BytePlus ModelArk's OpenAI-
compatible endpoint) or a sentence-transformers model via the same interface.
"""

import json
import math
import os
from collections import Counter
from pathlib import Path

import numpy as np

from ..textutil import index_tokens


def _l2(x: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(x, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return x / norms


class LsaEmbedder:
    name = "lsa-local"

    def __init__(self) -> None:
        self.vocab: dict[str, int] = {}
        self.idf: np.ndarray | None = None
        self.components: np.ndarray | None = None  # (k, |V|)

    def _tfidf(self, tokenized: list[list[str]]) -> np.ndarray:
        X = np.zeros((len(tokenized), len(self.vocab)))
        for i, toks in enumerate(tokenized):
            counts = Counter(t for t in toks if t in self.vocab)
            for t, c in counts.items():
                j = self.vocab[t]
                X[i, j] = (1.0 + math.log(c)) * self.idf[j]
        return _l2(X)

    def fit_transform(self, texts: list[str], k: int = 256) -> np.ndarray:
        tokenized = [index_tokens(t) for t in texts]
        df: dict[str, int] = {}
        for toks in tokenized:
            for t in set(toks):
                df[t] = df.get(t, 0) + 1
        terms = sorted(df)
        self.vocab = {t: i for i, t in enumerate(terms)}
        n = max(len(texts), 1)
        self.idf = np.array([math.log((1 + n) / (1 + df[t])) + 1.0 for t in terms])
        X = self._tfidf(tokenized)
        k = max(2, min(k, min(X.shape) - 1))
        _, _, vt = np.linalg.svd(X, full_matrices=False)
        self.components = vt[:k]
        return _l2(X @ self.components.T)

    def embed(self, texts: list[str]) -> np.ndarray:
        if self.components is None:
            raise RuntimeError("LsaEmbedder is not fitted/loaded")
        return _l2(self._tfidf([index_tokens(t) for t in texts]) @ self.components.T)

    def save(self, dir_path: Path) -> None:
        dir_path.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(dir_path / "lsa.npz", idf=self.idf, components=self.components)
        (dir_path / "vocab.json").write_text(json.dumps(self.vocab), encoding="utf-8")

    @classmethod
    def load(cls, dir_path: Path) -> "LsaEmbedder":
        obj = cls()
        data = np.load(dir_path / "lsa.npz")
        obj.idf = data["idf"]
        obj.components = data["components"]
        obj.vocab = json.loads((dir_path / "vocab.json").read_text(encoding="utf-8"))
        return obj


class OpenAICompatEmbedder:
    """Embeddings from any OpenAI-compatible `/embeddings` endpoint.

    Works with BytePlus ModelArk (`https://ark.<region>.bytepluses.com/api/v3`),
    OpenAI, or a self-hosted server. Selected by setting:
        EKA_EMBED_BASE_URL, EKA_EMBED_API_KEY, EKA_EMBED_MODEL
    before running `scripts/ingest.py`.
    """

    def __init__(self, base_url: str, api_key: str, model: str):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.name = f"openai-compat:{model}"

    def _call(self, texts: list[str]) -> np.ndarray:
        import requests

        vectors: list[list[float]] = []
        for i in range(0, len(texts), 64):
            batch = texts[i:i + 64]
            r = requests.post(
                f"{self.base_url}/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "input": batch},
                timeout=120,
            )
            r.raise_for_status()
            data = sorted(r.json()["data"], key=lambda d: d["index"])
            vectors.extend(d["embedding"] for d in data)
        return _l2(np.array(vectors, dtype=np.float64))

    def fit_transform(self, texts: list[str], k: int = 0) -> np.ndarray:
        return self._call(texts)

    def embed(self, texts: list[str]) -> np.ndarray:
        return self._call(texts)

    def save(self, dir_path: Path) -> None:
        dir_path.mkdir(parents=True, exist_ok=True)
        (dir_path / "remote_embedder.json").write_text(
            json.dumps({"base_url": self.base_url, "model": self.model}), encoding="utf-8"
        )

    @classmethod
    def load(cls, dir_path: Path) -> "OpenAICompatEmbedder":
        cfg = json.loads((dir_path / "remote_embedder.json").read_text(encoding="utf-8"))
        return cls(cfg["base_url"], os.environ.get("EKA_EMBED_API_KEY", ""), cfg["model"])


def get_embedder():
    """Factory: remote embedder when configured via env, local LSA otherwise."""
    base = os.environ.get("EKA_EMBED_BASE_URL")
    model = os.environ.get("EKA_EMBED_MODEL")
    if base and model:
        return OpenAICompatEmbedder(base, os.environ.get("EKA_EMBED_API_KEY", ""), model)
    return LsaEmbedder()


def load_embedder(dir_path: Path):
    if (dir_path / "remote_embedder.json").exists():
        return OpenAICompatEmbedder.load(dir_path)
    return LsaEmbedder.load(dir_path)
