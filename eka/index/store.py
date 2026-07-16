"""Build, persist and load retrieval indexes.

An index is one chunking variant of the corpus: chunk records, dense vectors,
the fitted embedder, and a BM25 model rebuilt at load time (cheap at this
scale). The on-disk layout under var/index/<variant>/ is plain JSON + NPZ so
everything is inspectable. Swapping this store for a managed vector database
(BytePlus VikingDB, Qdrant, ...) means reimplementing this module's interface
only; nothing above it changes.
"""

import json
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..config import CORPUS_DIR, INDEX_DIR
from ..ingest.chunker import Chunk, embed_text, fixed_chunks, heading_chunks
from ..ingest.parser import DocMeta, load_corpus
from ..textutil import index_tokens
from .dense import get_embedder, load_embedder
from .sparse import BM25

# Chunker parameters per index variant (mirrors config.BASELINE / IMPROVED).
VARIANT_PARAMS = {
    "fixed": {"size": 500, "overlap": 80},
    "heading": {"max_chars": 1400, "min_chars": 200},
}


@dataclass
class Index:
    variant: str
    chunks: list[Chunk]
    docs: dict[str, DocMeta]
    dense: np.ndarray            # (n_chunks, dim), rows L2-normalized
    embedder: object
    bm25: BM25
    source_snapshot: str = ""
    generation_id: str = ""
    _by_id: dict[str, Chunk] = None

    def __post_init__(self):
        self._by_id = {c.id: c for c in self.chunks}

    def chunk_by_id(self, chunk_id: str) -> Chunk | None:
        return self._by_id.get(chunk_id)


def chunk_documents(parsed: list[tuple[DocMeta, list]], variant: str) -> list[Chunk]:
    params = VARIANT_PARAMS[variant]
    chunks: list[Chunk] = []
    for meta, blocks in parsed:
        if variant == "fixed":
            chunks.extend(fixed_chunks(meta, blocks, **params))
        elif variant == "heading":
            chunks.extend(heading_chunks(meta, blocks, **params))
        else:
            raise ValueError(f"Unknown chunker variant: {variant}")
    return chunks


def build_index(variant: str, corpus_dir: Path = CORPUS_DIR,
                out_root: Path = INDEX_DIR,
                metadata_by_filename: dict[str, dict] | None = None,
                out_dir: Path | None = None) -> Index:
    parsed = load_corpus(corpus_dir, metadata_by_filename)
    if not parsed:
        raise FileNotFoundError(
            f"No documents found in {corpus_dir}. Run scripts/build_corpus.py first."
        )
    chunks = chunk_documents(parsed, variant)
    texts = [embed_text(c) for c in chunks]

    embedder = get_embedder()
    t0 = time.perf_counter()
    dense = embedder.fit_transform(texts)
    fit_ms = (time.perf_counter() - t0) * 1000

    destination = out_dir or (out_root / variant)
    destination.mkdir(parents=True, exist_ok=True)
    payload = {
        "variant": variant,
        "embedder": embedder.name,
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "fit_ms": round(fit_ms, 1),
        "docs": [meta.to_dict() for meta, _ in parsed],
        "chunks": [c.to_dict() for c in chunks],
    }
    (destination / "chunks.json").write_text(
        json.dumps(payload, indent=1), encoding="utf-8"
    )
    np.save(destination / "dense.npy", dense)
    embedder.save(destination)

    docs = {meta.doc_id: meta for meta, _ in parsed}
    bm25 = BM25([index_tokens(t) for t in texts])
    return Index(variant, chunks, docs, dense, embedder, bm25)


def load_index(variant: str, root: Path = INDEX_DIR) -> Index:
    out_dir = _resolved_index_dir(variant, root)
    payload = json.loads((out_dir / "chunks.json").read_text(encoding="utf-8"))
    chunks = [Chunk.from_dict(d) for d in payload["chunks"]]
    docs = {d["doc_id"]: DocMeta.from_dict(d) for d in payload["docs"]}
    dense = np.load(out_dir / "dense.npy")
    embedder = load_embedder(out_dir)
    bm25 = BM25([index_tokens(embed_text(c)) for c in chunks])
    generation = {}
    if (out_dir / "generation.json").exists():
        generation = json.loads((out_dir / "generation.json").read_text(encoding="utf-8"))
    source_snapshot = generation.get("source_snapshot") or next(
        (doc.source_snapshot for doc in docs.values() if doc.source_snapshot), ""
    )
    return Index(
        variant, chunks, docs, dense, embedder, bm25,
        source_snapshot=source_snapshot,
        generation_id=generation.get("generation_id", ""),
    )


def index_exists(variant: str, root: Path = INDEX_DIR) -> bool:
    return (_resolved_index_dir(variant, root) / "chunks.json").exists()


def _resolved_index_dir(variant: str, root: Path) -> Path:
    variant_dir = root / variant
    pointer = variant_dir / "current.json"
    if not pointer.exists():
        return variant_dir
    try:
        generation_id = json.loads(pointer.read_text(encoding="utf-8"))["generation_id"]
    except (json.JSONDecodeError, KeyError) as exc:
        raise RuntimeError(f"Invalid index generation pointer: {pointer}") from exc
    generation_dir = variant_dir / "generations" / generation_id
    if not generation_dir.is_dir():
        raise FileNotFoundError(f"Active index generation is missing: {generation_dir}")
    return generation_dir
