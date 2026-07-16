"""Document parsing: markdown and PDF into cleaned, structured blocks.

Both parsers produce the same output shape, a DocMeta plus a list of Blocks
carrying text, a heading path and (for PDFs) a page number, so everything
downstream is format-agnostic.
"""

import dataclasses
import json
import re
import statistics
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

import yaml

PARSER_VERSION = "eka-parser-2"


@dataclass
class DocMeta:
    doc_id: str
    title: str
    department: str = "general"
    version: str = "1.0"
    status: str = "active"            # active | superseded
    audience: list[str] = field(default_factory=lambda: ["all"])
    doc_type: str = "policy"
    effective_date: str = ""
    policy_code: str = ""             # shared across versions of one policy
    supersedes: str = ""
    superseded_by: str = ""
    owner: str = ""
    source_path: str = ""
    source_type: str = "markdown"     # markdown | html | pdf
    stable_document_id: str = ""
    directive_number: str = ""
    original_source_url: str = ""
    retrieval_timestamp: str = ""
    expiration_date: str = ""
    cancellation_date: str = ""
    revision: str = ""
    responsible_office: str = ""
    authority_type: str = ""
    content_type: str = ""
    local_source_filename: str = ""
    content_hash: str = ""
    parser_version: str = PARSER_VERSION
    ingestion_config_version: str = ""
    source_snapshot: str = ""
    public_use_note: str = ""
    metadata_note: str = ""

    @classmethod
    def from_dict(cls, d: dict, **overrides) -> "DocMeta":
        known = {f.name for f in dataclasses.fields(cls)}
        merged = {**d, **overrides}
        clean = {k: v for k, v in merged.items() if k in known and v is not None}
        for key in (
            "version", "effective_date", "expiration_date", "cancellation_date", "policy_code"
        ):
            if key in clean:
                clean[key] = str(clean[key])
        if "audience" in clean and isinstance(clean["audience"], str):
            clean["audience"] = [a.strip() for a in clean["audience"].split(",")]
        return cls(**clean)

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclass
class Block:
    text: str
    heading_path: tuple[str, ...] = ()
    page: int | None = None
    kind: str = "para"                # para | table | list


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("­", "")                 # soft hyphens
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)      # de-hyphenate line wraps
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return text.strip()


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------

def _split_front_matter(raw: str) -> tuple[dict, str]:
    stripped = raw.lstrip()
    if stripped.startswith("---"):
        parts = stripped.split("---", 2)
        if len(parts) >= 3:
            try:
                meta = yaml.safe_load(parts[1])
            except yaml.YAMLError:
                meta = None
            if isinstance(meta, dict):
                return meta, parts[2]
    return {}, raw


_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_LIST_RE = re.compile(r"^(?:[-*]|\d+[.)])\s")


def parse_markdown(path: Path, metadata: dict | None = None) -> tuple[DocMeta, list[Block]]:
    raw = path.read_text(encoding="utf-8")
    meta_dict, body = _split_front_matter(raw)
    meta_dict.setdefault("doc_id", re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-"))
    meta_dict.setdefault("title", path.stem)
    supplied = metadata or {}
    overrides = {
        **supplied, "source_path": str(path), "source_type": "markdown",
        "content_type": supplied.get("content_type", "text/markdown"),
        "local_source_filename": supplied.get("local_source_filename", path.name),
        "parser_version": PARSER_VERSION,
    }
    meta = DocMeta.from_dict(meta_dict, **overrides)

    blocks: list[Block] = []
    heading_path: list[str] = []
    para: list[str] = []

    def flush_para() -> None:
        nonlocal para
        if para:
            blocks.append(Block(clean_text(" ".join(para)), tuple(heading_path), None, "para"))
            para = []

    lines = body.splitlines()
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        m = _HEADING_RE.match(stripped)
        if m:
            flush_para()
            level = len(m.group(1))
            del heading_path[level - 1:]
            while len(heading_path) < level - 1:
                heading_path.append("")
            heading_path.append(m.group(2).strip())
            i += 1
            continue
        if stripped.startswith("|"):
            flush_para()
            table_lines = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_lines.append(lines[i].strip())
                i += 1
            blocks.append(Block("\n".join(table_lines), tuple(heading_path), None, "table"))
            continue
        if _LIST_RE.match(stripped):
            flush_para()
            list_lines = []
            while i < len(lines) and _LIST_RE.match(lines[i].strip()):
                list_lines.append(clean_text(lines[i].strip()))
                i += 1
            blocks.append(Block("\n".join(list_lines), tuple(heading_path), None, "list"))
            continue
        if not stripped:
            flush_para()
            i += 1
            continue
        para.append(stripped)
        i += 1
    flush_para()
    return meta, blocks


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

def _norm_repeat(text: str) -> str:
    """Normalize digits so 'Page 1 of 3' and 'Page 2 of 3' compare equal."""
    return re.sub(r"\d+", "#", text.lower()).strip()


def parse_pdf(path: Path, metadata: dict | None = None) -> tuple[DocMeta, list[Block]]:
    import fitz  # PyMuPDF

    doc = fitz.open(path)
    pdf_meta = doc.metadata or {}
    meta_dict: dict = {}
    subject = pdf_meta.get("subject") or ""
    if subject:
        try:
            loaded = json.loads(subject)
            if isinstance(loaded, dict):
                meta_dict = loaded
        except json.JSONDecodeError:
            pass
    meta_dict.setdefault("title", pdf_meta.get("title") or path.stem)
    meta_dict.setdefault("doc_id", re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-"))
    supplied = metadata or {}
    overrides = {
        **supplied, "source_path": str(path), "source_type": "pdf",
        "content_type": supplied.get("content_type", "application/pdf"),
        "local_source_filename": supplied.get("local_source_filename", path.name),
        "parser_version": PARSER_VERSION,
    }
    meta = DocMeta.from_dict(meta_dict, **overrides)

    # Pass 1: collect (text, font size, y) lines per page.
    pages: list[list[tuple[str, float, float]]] = []
    sizes: list[float] = []
    for page in doc:
        lines: list[tuple[str, float, float]] = []
        d = page.get_text("dict")
        for blk in d.get("blocks", []):
            for ln in blk.get("lines", []):
                text = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
                if not text:
                    continue
                size = round(max((sp.get("size", 0.0) for sp in ln.get("spans", [])), default=0.0), 1)
                y = float(ln.get("bbox", (0, 0, 0, 0))[1])
                lines.append((text, size, y))
                sizes.append(size)
        lines.sort(key=lambda t: t[2])
        pages.append(lines)
    doc.close()
    body_size = statistics.mode(sizes) if sizes else 10.0

    # Boilerplate: lines whose digit-normalized text repeats on >=60% of pages.
    counts: dict[str, int] = {}
    for lines in pages:
        for key in {_norm_repeat(t) for t, _, _ in lines}:
            counts[key] = counts.get(key, 0) + 1
    n_pages = len(pages)
    boiler = {k for k, c in counts.items() if n_pages > 1 and c / n_pages >= 0.6}

    blocks: list[Block] = []
    heading_path: list[str] = []
    for pageno, lines in enumerate(pages, start=1):
        para: list[str] = []
        last_y: float | None = None

        def flush(page: int = pageno) -> None:
            nonlocal para
            if para:
                blocks.append(Block(clean_text(" ".join(para)), tuple(heading_path), page, "para"))
                para = []

        for text, size, y in lines:
            if _norm_repeat(text) in boiler:
                continue
            if size >= body_size + 4:                       # h1 / document title
                flush()
                heading_path[:] = [text]
                last_y = y
                continue
            if size >= body_size + 1.5:                     # h2 / section heading
                flush()
                del heading_path[1:]
                if not heading_path:
                    heading_path.append("")
                heading_path.append(text)
                last_y = y
                continue
            if re.match(r"^(?:\d+[.)]|[-•*])\s", text):     # list / numbered step
                flush()
                blocks.append(Block(clean_text(text), tuple(heading_path), pageno, "list"))
                last_y = y
                continue
            if para and last_y is not None and (y - last_y) > body_size * 1.9:
                flush()                                     # paragraph gap
            para.append(text)
            last_y = y
        flush()
    return meta, blocks


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

class _StructuredHTMLParser(HTMLParser):
    """Extract semantic headings and content blocks without a browser or crawler."""

    CAPTURE = {"p", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}
    IGNORE = {"script", "style", "svg", "noscript", "nav", "footer"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items: list[tuple[str, str]] = []
        self._tag: str | None = None
        self._parts: list[str] = []
        self._ignore_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag in self.IGNORE:
            self._ignore_depth += 1
            return
        if self._ignore_depth:
            return
        if tag == "br" and self._tag:
            self._parts.append("\n")
        if tag in self.CAPTURE and self._tag is None:
            self._tag = tag
            self._parts = []

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in self.IGNORE and self._ignore_depth:
            self._ignore_depth -= 1
            return
        if self._ignore_depth:
            return
        if self._tag == tag:
            text = clean_text(" ".join(self._parts))
            if text:
                self.items.append((tag, text))
            self._tag = None
            self._parts = []

    def handle_data(self, data: str) -> None:
        if not self._ignore_depth and self._tag:
            self._parts.append(data)


def _html_inferred_metadata(items: list[tuple[str, str]]) -> dict:
    joined = "\n".join(text for _, text in items)
    inferred = {}
    directive = re.search(r"\b(NPR\s+\d{4}\.\d+[A-Z]?)\b", joined, re.IGNORECASE)
    effective = re.search(r"Effective Date:\s*([^\n]+)", joined, re.IGNORECASE)
    expiration = re.search(r"(?:Expiration|Cancellation) Date:\s*([^\n]+)", joined, re.IGNORECASE)
    office = re.search(r"Responsible Office:\s*([^\n]+)", joined, re.IGNORECASE)
    subject = re.search(r"Subject:\s*([^\n]+)", joined, re.IGNORECASE)
    if directive:
        inferred["directive_number"] = directive.group(1).upper()
        inferred["doc_id"] = re.sub(r"[^a-z0-9]+", "-", directive.group(1).lower()).strip("-")
        inferred["revision"] = directive.group(1).split(".")[-1]
    if effective:
        inferred["effective_date"] = effective.group(1).strip()
    if expiration:
        inferred["expiration_date"] = expiration.group(1).strip()
    if office:
        inferred["responsible_office"] = office.group(1).strip()
        inferred["department"] = office.group(1).strip()
    if subject:
        inferred["title"] = subject.group(1).strip()
    if re.search(r"\b(?:document is obsolete|obsolete and is no longer used)\b", joined, re.I):
        inferred["status"] = "historical"
    return inferred


def parse_html(path: Path, metadata: dict | None = None) -> tuple[DocMeta, list[Block]]:
    parser = _StructuredHTMLParser()
    parser.feed(path.read_text(encoding="utf-8", errors="replace"))
    inferred = _html_inferred_metadata(parser.items)
    inferred.setdefault("doc_id", re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-"))
    inferred.setdefault("title", path.stem)
    supplied = metadata or {}
    overrides = {
        **supplied, "source_path": str(path), "source_type": "html",
        "content_type": supplied.get("content_type", "text/html"),
        "local_source_filename": supplied.get("local_source_filename", path.name),
        "parser_version": PARSER_VERSION,
    }
    meta = DocMeta.from_dict(inferred, **overrides)

    blocks: list[Block] = []
    heading_path: list[str] = []
    for tag, text in parser.items:
        if tag.startswith("h"):
            level = int(tag[1])
            del heading_path[level - 1:]
            while len(heading_path) < level - 1:
                heading_path.append("")
            heading_path.append(text)
            continue
        kind = "list" if tag == "li" else "table" if tag == "tr" else "para"
        if not blocks or blocks[-1].text != text or blocks[-1].heading_path != tuple(heading_path):
            blocks.append(Block(text, tuple(heading_path), None, kind))
    if not blocks:
        raise ValueError(f"HTML document contains no parseable content: {path}")
    return meta, blocks


# ---------------------------------------------------------------------------
# Corpus loading
# ---------------------------------------------------------------------------

def parse_any(path: Path, metadata: dict | None = None) -> tuple[DocMeta, list[Block]]:
    suffix = path.suffix.lower()
    if suffix in (".md", ".markdown"):
        return parse_markdown(path, metadata)
    if suffix in (".html", ".htm"):
        return parse_html(path, metadata)
    if suffix == ".pdf":
        return parse_pdf(path, metadata)
    raise ValueError(f"Unsupported document type: {path}")


def load_corpus(corpus_dir: Path, metadata_by_filename: dict[str, dict] | None = None
                ) -> list[tuple[DocMeta, list[Block]]]:
    docs = []
    for path in sorted(corpus_dir.rglob("*")):
        if path.is_file() and not path.name.startswith("_") and path.suffix.lower() in (
            ".md", ".markdown", ".html", ".htm", ".pdf"
        ):
            metadata = (metadata_by_filename or {}).get(path.name)
            docs.append(parse_any(path, metadata))
    return docs


def metadata_from_lock(lock_path: Path) -> dict[str, dict]:
    """Translate a source lock into parser metadata keyed by local filename."""
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    snapshot = str(lock.get("snapshot_id", ""))
    result = {}
    for item in lock.get("documents", []):
        status = str(item.get("status", "current"))
        result[item["local_source_filename"]] = {
            "doc_id": item["source_id"],
            "stable_document_id": item.get("stable_document_id", ""),
            "policy_code": item.get("stable_document_id", ""),
            "directive_number": item.get("directive_number", ""),
            "title": item.get("title", item["source_id"]),
            "original_source_url": item.get("source_url", ""),
            "retrieval_timestamp": item.get("retrieved_at", ""),
            "effective_date": item.get("effective_date", ""),
            "expiration_date": item.get("expiration_date", ""),
            "cancellation_date": item.get("cancellation_date", ""),
            "revision": item.get("revision", ""),
            "version": item.get("revision", ""),
            "status": status,
            "responsible_office": item.get("responsible_office", ""),
            "authority_type": item.get("authority_type", "procedural_directive"),
            "department": item.get("responsible_office", "general"),
            "content_type": item.get("content_type", ""),
            "local_source_filename": item.get("local_source_filename", ""),
            "content_hash": item.get("content_hash", ""),
            "parser_version": item.get("parser_version", PARSER_VERSION),
            "ingestion_config_version": item.get("ingestion_config_version", ""),
            "source_snapshot": snapshot,
            "supersedes": item.get("supersedes", ""),
            "superseded_by": item.get("superseded_by", ""),
            "public_use_note": item.get("public_use_note", ""),
            "metadata_note": item.get("metadata_note", ""),
            "audience": item.get("audience", ["all"]),
            "source_type": "pdf" if item.get("content_type") == "application/pdf" else "html",
        }
    return result
