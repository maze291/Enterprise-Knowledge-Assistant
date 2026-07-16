"""Chunking strategies.

- `fixed_chunks`: character windows with overlap. The baseline. Splits blindly
  across headings, list items and sentences.
- `heading_chunks`: structure-aware sections. One chunk per heading section;
  tiny sections merge into the previous chunk; oversized sections split at
  block (never mid-table) or sentence boundaries.
"""

import bisect
import re
from dataclasses import asdict, dataclass, field

from .parser import Block, DocMeta


@dataclass
class Chunk:
    id: str
    doc_id: str
    ord: int
    text: str
    heading: str
    page_start: int | None
    page_end: int | None
    meta: dict = field(default_factory=dict)

    def section(self) -> str:
        """Leaf section name; the document H1 (usually the title) is dropped."""
        leaf = self.heading.split(" > ")[-1] if self.heading else ""
        title = self.meta.get("title", "")
        return "" if not leaf or leaf.startswith(title) else leaf

    def label(self) -> str:
        parts = [self.meta.get("title", self.doc_id)]
        if self.section():
            parts.append(self.section())
        loc = []
        if self.page_start:
            loc.append(f"p. {self.page_start}" if self.page_start == self.page_end
                       else f"pp. {self.page_start}-{self.page_end}")
        if self.meta.get("version"):
            loc.append(f"v{self.meta['version']}")
        if self.meta.get("status") == "superseded":
            loc.append("SUPERSEDED")
        tail = f" ({', '.join(loc)})" if loc else ""
        return " — ".join(parts) + tail

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Chunk":
        return cls(**d)


def chunk_meta(meta: DocMeta) -> dict:
    return {
        "title": meta.title,
        "department": meta.department,
        "version": meta.version,
        "status": meta.status,
        "audience": list(meta.audience),
        "doc_type": meta.doc_type,
        "effective_date": meta.effective_date,
        "policy_code": meta.policy_code,
        "superseded_by": meta.superseded_by,
        "source_type": meta.source_type,
        "stable_document_id": meta.stable_document_id,
        "directive_number": meta.directive_number,
        "original_source_url": meta.original_source_url,
        "retrieval_timestamp": meta.retrieval_timestamp,
        "expiration_date": meta.expiration_date,
        "cancellation_date": meta.cancellation_date,
        "revision": meta.revision,
        "responsible_office": meta.responsible_office,
        "authority_type": meta.authority_type,
        "content_type": meta.content_type,
        "local_source_filename": meta.local_source_filename,
        "content_hash": meta.content_hash,
        "parser_version": meta.parser_version,
        "ingestion_config_version": meta.ingestion_config_version,
        "source_snapshot": meta.source_snapshot,
        "public_use_note": meta.public_use_note,
        "metadata_note": meta.metadata_note,
    }


def heading_str(path: tuple[str, ...]) -> str:
    return " > ".join(p for p in path if p)


def embed_text(chunk: Chunk) -> str:
    """Text used for embedding/BM25: title and heading boost topical matching."""
    return f"{chunk.meta.get('title', '')}\n{chunk.heading}\n{chunk.text}"


# ---------------------------------------------------------------------------
# Heading-aware chunker
# ---------------------------------------------------------------------------

_SENT_BOUNDARY = re.compile(r"(?<=[.!?])\s+")


def _split_long_text(text: str, max_chars: int) -> list[str]:
    """Split a single oversized paragraph at sentence boundaries."""
    sentences = _SENT_BOUNDARY.split(text)
    parts: list[str] = []
    cur = ""
    for s in sentences:
        if cur and len(cur) + len(s) + 1 > max_chars:
            parts.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        parts.append(cur)
    return parts or [text]


def heading_chunks(meta: DocMeta, blocks: list[Block],
                   max_chars: int = 1400, min_chars: int = 200) -> list[Chunk]:
    # Group consecutive blocks that share a heading path into sections.
    sections: list[tuple[tuple[str, ...], list[Block]]] = []
    for blk in blocks:
        if sections and sections[-1][0] == blk.heading_path:
            sections[-1][1].append(blk)
        else:
            sections.append((blk.heading_path, [blk]))

    chunks: list[Chunk] = []
    counter = [0]

    def emit(path: tuple[str, ...], text: str, pages: list[int], suffix: str = "") -> None:
        i = counter[0]
        counter[0] += 1
        chunks.append(Chunk(
            id=f"{meta.doc_id}::c{i:03d}",
            doc_id=meta.doc_id,
            ord=i,
            text=text.strip(),
            heading=heading_str(path) + suffix,
            page_start=min(pages) if pages else None,
            page_end=max(pages) if pages else None,
            meta=chunk_meta(meta),
        ))

    for path, blks in sections:
        sec_len = sum(len(b.text) for b in blks)
        pages = [b.page for b in blks if b.page]
        body = "\n\n".join(b.text for b in blks)

        # Tiny section: fold into the previous chunk (keeps its sub-heading inline).
        if sec_len < min_chars and chunks and len(chunks[-1].text) + sec_len <= max_chars:
            last = chunks[-1]
            sub = next((p for p in reversed(path) if p), "")
            addition = (f"{sub}: " if sub and sub not in last.heading else "") + body
            last.text = f"{last.text}\n\n{addition}".strip()
            if pages:
                last.page_end = max(pages + [last.page_end or 0]) or None
            continue

        if sec_len <= max_chars:
            emit(path, body, pages)
            continue

        # Oversized section: pack blocks (tables kept whole) into parts.
        parts: list[list[str]] = []
        acc: list[str] = []
        acc_len = 0
        for b in blks:
            pieces = ([b.text] if len(b.text) <= max_chars or b.kind == "table"
                      else _split_long_text(b.text, max_chars))
            for piece in pieces:
                if acc and acc_len + len(piece) > max_chars:
                    parts.append(acc)
                    acc, acc_len = [], 0
                acc.append(piece)
                acc_len += len(piece)
        if acc:
            parts.append(acc)
        for j, part in enumerate(parts):
            suffix = "" if len(parts) == 1 else f" (part {j + 1})"
            emit(path, "\n\n".join(part), pages, suffix)

    return chunks


# ---------------------------------------------------------------------------
# Fixed-size chunker (baseline)
# ---------------------------------------------------------------------------

def fixed_chunks(meta: DocMeta, blocks: list[Block],
                 size: int = 500, overlap: int = 80) -> list[Chunk]:
    marks_pos: list[int] = []
    marks_info: list[tuple[int | None, str]] = []
    pieces: list[str] = []
    pos = 0
    for b in blocks:
        marks_pos.append(pos)
        marks_info.append((b.page, heading_str(b.heading_path)))
        pieces.append(b.text)
        pos += len(b.text) + 2
    full = "\n\n".join(pieces)

    def locate(p: int) -> tuple[int | None, str]:
        if not marks_pos:
            return None, ""
        idx = bisect.bisect_right(marks_pos, p) - 1
        return marks_info[max(idx, 0)]

    chunks: list[Chunk] = []
    i = 0
    start = 0
    while start < len(full):
        end = min(len(full), start + size)
        if end < len(full):
            floor = start + int(size * 0.6)
            snap = max(full.rfind(" ", floor, end), full.rfind("\n", floor, end))
            if snap > start:
                end = snap
        text = full[start:end].strip()
        if text:
            page, heading = locate(start)
            chunks.append(Chunk(
                id=f"{meta.doc_id}::c{i:03d}",
                doc_id=meta.doc_id,
                ord=i,
                text=text,
                heading=heading,
                page_start=page,
                page_end=page,
                meta=chunk_meta(meta),
            ))
            i += 1
        if end >= len(full):
            break
        start = max(start + 1, end - overlap)
    return chunks
