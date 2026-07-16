"""Text utilities shared by ingestion, retrieval, generation and evaluation."""

import re
import unicodedata

STOPWORDS = frozenset(
    """
    a about an and any are as at be been but by can could did do does for from
    had has have how i if in into is it its may me my no not of on or our own
    per shall should so some such that the their them then there these they
    this to under up was we were what when where which who whom why will with
    would you your
    """.split()
)

# Hyphen/underscore-joined identifiers (e.g. "atlc-4012") are kept whole so
# exact product and error codes stay searchable; parts are added separately.
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)+|[a-z0-9]+")

_CODE_RE = re.compile(r"(?:[a-z]+[-_]?\d)|(?:\d[-_]?[a-z]+)")


def tokenize(text: str) -> list[str]:
    """Lowercased tokens; joined identifiers contribute both whole and parts."""
    tokens: list[str] = []
    for tok in _TOKEN_RE.findall(text.lower()):
        tokens.append(tok)
        if "-" in tok or "_" in tok:
            tokens.extend(p for p in re.split(r"[-_]", tok) if p)
    return tokens


def stem_lite(token: str) -> str:
    """Very light suffix stripping: 'supports'~'support', 'approved'~'approve'-ish."""
    for suffix in ("ing", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[: len(token) - len(suffix)]
    return token


def index_tokens(text: str) -> list[str]:
    """Token stream used for BM25 and TF-IDF: raw tokens plus distinct stems."""
    toks = tokenize(text)
    out = list(toks)
    for t in toks:
        s = stem_lite(t)
        if s != t:
            out.append(s)
    return out


def content_terms(text: str) -> list[str]:
    """Deduplicated non-stopword query terms, in first-seen order."""
    seen: list[str] = []
    for t in tokenize(text):
        if t in STOPWORDS or len(t) <= 1:
            continue
        if t not in seen:
            seen.append(t)
    return seen


def term_weight(token: str) -> float:
    """Exact identifiers matter most, then numbers, then plain words."""
    if _CODE_RE.search(token):
        return 3.0
    if any(ch.isdigit() for ch in token):
        return 2.0
    return 1.0


_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
_LIST_ITEM_RE = re.compile(r"^(?:[-*•]|\d+[.)])\s")


def split_units(text: str) -> list[str]:
    """Split markdown-ish text into citable units: sentences, bullets, table rows."""
    units: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("|") or _LIST_ITEM_RE.match(line):
            units.append(line)
        else:
            units.extend(s.strip() for s in _SENT_SPLIT.split(line) if s.strip())
    return units


def is_table_separator(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("|") and set(stripped) <= set("|-: ")


def is_list_item(line: str) -> bool:
    return bool(_LIST_ITEM_RE.match(line.strip()))


def normalize_for_match(text: str) -> str:
    """Normalization used for fact matching in evaluation.

    Lowercase, drop currency signs and digit-group commas, split digit/letter
    runs ("50GB" -> "50 gb") and collapse whitespace, so "$2,500", "2500" and
    "2,500" all compare equal.
    """
    t = unicodedata.normalize("NFKC", text).lower()
    t = t.replace("$", "").replace("–", "-").replace("—", "-")
    t = re.sub(r"(?<=\d),(?=\d)", "", t)
    t = re.sub(r"(?<=\d)(?=[a-z])", " ", t)
    t = re.sub(r"(?<=[a-z])(?=\d)", " ", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def fact_present(fact: str, text: str) -> bool:
    """True if `fact` occurs in `text` after normalization, respecting word
    boundaries so "200" does not match inside "1200"."""
    f = normalize_for_match(fact)
    t = normalize_for_match(text)
    if not f:
        return False
    pattern = re.escape(f)
    if re.match(r"\w", f):
        pattern = r"\b" + pattern
    if re.search(r"\w\Z", f):
        pattern = pattern + r"\b"
    return re.search(pattern, t) is not None
