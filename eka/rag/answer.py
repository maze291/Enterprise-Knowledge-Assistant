"""The answer pipeline: retrieve -> version resolution -> evidence threshold
-> generation (hosted LLM or offline extractive) -> citation validation.

Every query produces an AnswerResult carrying the answer, validated
citations, an abstention/confidence status, latency breakdown and a full
retrieval trace for observability.
"""

import re
import time
from dataclasses import asdict, dataclass, field

from ..config import TRACES_DIR, PipelineConfig
from ..index.retriever import Candidate, Retrieval, retrieve
from ..index.store import Index
from ..observability.trace import DecisionTrace
from ..textutil import (content_terms, index_tokens, is_list_item,
                        is_table_separator, normalize_for_match, split_units,
                        stem_lite, term_weight)
from .prompts import ABSTAIN_TOKEN, SYSTEM_PROMPT, build_user_prompt

_CITATION_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
_DIRECTIVE_IDENTIFIER = re.compile(r"\b(?:NPR|NPD|NID)\s*\d{3,4}\.\d+[A-Z]?\b", re.I)
_REQUIREMENT_IDENTIFIER = re.compile(r"\b[A-Z]{2,8}-\d{2,4}\b", re.I)
_BOILERPLATE_UNIT = re.compile(
    r"(?i)^(?:NPR\s+[\d.]+[A-Z]?\s+--|NODIS Library\b|NASA:\s*NPR\b)"
)


def answerability_focus_terms(question: str) -> list[str]:
    """Return terms that must co-occur in one passage for narrow fact queries.

    Retrieval can otherwise assemble a convincing answer from two neighboring
    topics: for example, one passage mentions ``Atlas Sync`` while another says
    that ``Atlas Connect`` supports SAML.  These conservative patterns cover
    capability and short fact lookups without constraining genuine
    multi-passage questions.
    """
    q = question.strip().rstrip("?.!")
    requirement_ids = _REQUIREMENT_IDENTIFIER.findall(q)
    if requirement_ids:
        return list(dict.fromkeys(identifier.lower() for identifier in requirement_ids))

    capability = re.match(r"(?i)^does\s+(.+?)\s+support\s+(.+)$", q)
    if capability:
        return content_terms(f"{capability.group(1)} {capability.group(2)}")

    fact = re.match(r"(?i)^what\s+is\s+(.+?)\s+for\s+.+$", q)
    if fact:
        return content_terms(fact.group(1))
    assertion = re.match(r"(?i)^does\s+(.+)$", q)
    if assertion:
        return _answer_terms(assertion.group(1))[-6:]
    if re.search(r"(?i)\b(deadline|maximum|password|subsidy|guarantee)\b", q):
        return _answer_terms(q)[-6:]
    return []


def _answer_terms(text: str) -> list[str]:
    """Terms carrying the requested fact, excluding source coordinates."""
    cleaned = _DIRECTIVE_IDENTIFIER.sub(" ", text)
    ignored = {
        "nasa", "npr", "npd", "nid", "directive", "policy",
        "state", "stated", "show", "shown",
    }
    return [term for term in content_terms(cleaned) if term not in ignored]


def ambiguous_question(question: str) -> bool:
    """Detect underspecified questions only when no source identifier anchors them."""
    if _DIRECTIVE_IDENTIFIER.search(question) or _REQUIREMENT_IDENTIFIER.search(question):
        return False
    meaningful = [term for term in _answer_terms(question) if term not in {"policy", "nasa"}]
    return len(meaningful) <= 1


def focus_supported(question: str, evidence: list[Candidate]) -> tuple[bool, list[str]]:
    """Whether one evidence passage contains every answerability focus term."""
    terms = answerability_focus_terms(question)
    if not terms:
        return True, []
    for cand in evidence:
        searchable = " ".join([
            cand.chunk.meta.get("title", ""), cand.chunk.heading, cand.chunk.text
        ])
        tokens = set(index_tokens(searchable))
        if all(t in tokens or stem_lite(t) in tokens for t in terms):
            return True, terms
    return False, terms


@dataclass
class Citation:
    n: int
    chunk_id: str
    doc_id: str
    title: str
    heading: str
    page_start: int | None
    version: str
    status: str
    quote: str
    directive_number: str
    original_source_url: str
    source_snapshot: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class AnswerResult:
    question: str
    role: str
    config: str
    status: str                       # "answered" | "abstained"
    text: str
    citations: list[Citation]
    support: float
    conflict_note: str
    generator: str                    # "extractive" | provider name
    timings: dict
    validation: dict
    evidence_ids: list[str]           # final evidence chunk ids (even if abstained)
    trace: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


# ---------------------------------------------------------------------------
# Version conflict resolution
# ---------------------------------------------------------------------------

def resolve_versions(evidence: list[Candidate]) -> tuple[list[Candidate], str]:
    """Drop non-current passages when a current version of the same
    policy (same policy_code) is also in evidence; emit a human-readable note."""
    by_code: dict[str, set[str]] = {}
    for c in evidence:
        code = c.chunk.meta.get("policy_code") or ""
        if code:
            by_code.setdefault(code, set()).add(c.chunk.meta.get("status", "active"))

    current_statuses = {"active", "current"}
    non_current_statuses = {"superseded", "historical", "obsolete"}
    conflicted = {
        code for code, statuses in by_code.items()
        if statuses.intersection(current_statuses) and statuses.intersection(non_current_statuses)
    }
    notes = []
    kept: list[Candidate] = []
    for c in evidence:
        meta = c.chunk.meta
        code = meta.get("policy_code") or ""
        if code in conflicted and meta.get("status") in non_current_statuses:
            notes.append(
                f"{meta.get('title', c.chunk.doc_id)} v{meta.get('version')} is superseded; "
                f"this answer follows the current version."
            )
            continue
        kept.append(c)
    note = " ".join(dict.fromkeys(notes))
    return kept, note


# ---------------------------------------------------------------------------
# Extractive (offline) generation
# ---------------------------------------------------------------------------

def _table_context(text: str) -> dict[str, str]:
    """Map each table row to its 'header\\nseparator' so rows render with context."""
    ctx: dict[str, str] = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        if lines[i].strip().startswith("|"):
            j = i
            while j < len(lines) and lines[j].strip().startswith("|"):
                j += 1
            table = [ln.strip() for ln in lines[i:j]]
            if len(table) >= 2 and is_table_separator(table[1]):
                header = f"{table[0]}\n{table[1]}"
                for row in table[2:]:
                    ctx[row] = header
            i = j
        else:
            i += 1
    return ctx


def _unit_score(unit: str, qterms: list[str]) -> float:
    if _BOILERPLATE_UNIT.search(unit.strip()):
        return 0.0
    utoks = set(index_tokens(unit))
    score = 0.0
    for t in qterms:
        if t in utoks or stem_lite(t) in utoks:
            score += term_weight(t)
    if score > 0 and re.search(r"\d", unit):
        score += 0.5
    return score


def _answer_units(text: str) -> list[str]:
    """Keep trailing requirement IDs with the requirement they label.

    NODIS PDF extraction sometimes produces ``sentence. [SWE-002] 2.1...``.
    The general sentence splitter correctly starts a new unit at ``[``, but
    for requirement identifiers the marker semantically closes the preceding
    sentence.  Repair that local source-layout artifact for answer extraction.
    """
    repaired: list[str] = []
    for unit in split_units(text):
        marker = re.match(r"^\[([A-Z]{2,8}-\d{2,4})\]\s*(.*)$", unit, re.I)
        if marker and repaired:
            repaired[-1] = f"{repaired[-1]} [{marker.group(1)}]"
            if marker.group(2):
                repaired.append(marker.group(2))
        else:
            repaired.append(unit)
    return repaired


def extractive_answer(question: str, evidence: list[Candidate]) -> tuple[str, list[int]]:
    """Compose an answer verbatim from the highest-scoring evidence units.

    Deterministic and grounded by construction: every emitted sentence,
    bullet or table row is copied from a retrieved passage and tagged with
    that passage's citation number.
    """
    qterms = _answer_terms(question)
    requirement_ids = [identifier.lower() for identifier in _REQUIREMENT_IDENTIFIER.findall(question)]
    qterms = list(dict.fromkeys(requirement_ids + qterms))
    scored: list[tuple[float, int, int, str, str]] = []  # (score, ev_n, order, unit, kind)
    for n, cand in enumerate(evidence, start=1):
        tables = _table_context(cand.chunk.text)
        for order, unit in enumerate(_answer_units(cand.chunk.text)):
            if is_table_separator(unit):
                continue
            kind = "row" if unit.startswith("|") else "text"
            if kind == "row" and unit in tables.values():
                continue  # skip header rows; they come along with matched rows
            s = _unit_score(unit, qterms)
            if s > 0:
                scored.append((s, n, order, unit, kind))
    if not scored:
        return "", []

    scored.sort(key=lambda t: (-t[0], t[1], t[2]))
    best = scored[0][0]
    # Keep the offline answer concise.  A wider selection looked comprehensive
    # but regularly pulled in merely adjacent passages, lowering citation
    # precision without adding a required fact.
    budget, max_units = 900, 5
    picked: list[tuple[float, int, int, str, str]] = []
    seen_norm: set[str] = set()
    used_chars = 0
    for item in scored:
        s, n, order, unit, kind = item
        if s < max(1.0, 0.45 * best):
            break
        norm = normalize_for_match(unit)
        if norm in seen_norm:
            continue
        if used_chars + len(unit) > budget and picked:
            continue
        picked.append(item)
        seen_norm.add(norm)
        used_chars += len(unit)
        if len(picked) >= max_units:
            break

    # A selected sentence that introduces a list ("...has four steps:") brings
    # its list items along; the items are the actual content being promised.
    expanded = list(picked)
    for s, n, order, unit, kind in picked:
        if kind != "text" or not unit.rstrip().endswith(":"):
            continue
        chunk_units = _answer_units(evidence[n - 1].chunk.text)
        try:
            pos = chunk_units.index(unit)
        except ValueError:
            continue
        for offset, extra in enumerate(chunk_units[pos + 1: pos + 8], start=1):
            if not is_list_item(extra):
                break
            norm = normalize_for_match(extra)
            if norm not in seen_norm:
                expanded.append((s, n, pos + offset, extra, "text"))
                seen_norm.add(norm)
    picked = expanded

    # Group by evidence passage, preserving evidence rank and source order.
    groups: dict[int, list[tuple[int, str, str]]] = {}
    for s, n, order, unit, kind in picked:
        groups.setdefault(n, []).append((order, unit, kind))

    parts: list[str] = []
    used_ns: list[int] = []
    for n in sorted(groups):
        used_ns.append(n)
        cand = evidence[n - 1]
        tables = _table_context(cand.chunk.text)
        items = sorted(groups[n])
        sentences = [u for _, u, k in items if k == "text"]
        rows = [u for _, u, k in items if k == "row"]

        title = cand.chunk.meta.get("title", cand.chunk.doc_id)
        directive_number = cand.chunk.meta.get("directive_number", "")
        if directive_number and directive_number.lower() not in title.lower():
            title = f"{title} ({directive_number})"
        sec = cand.chunk.section()
        head = f"{title} — {sec}" if sec else title
        # Every quoted sentence carries its own citation mark, placed inside
        # the final punctuation ("... $350 per year [1].") so sentence
        # splitting keeps mark and claim together. A table-only section puts
        # the mark on its header instead.
        def _marked(u: str) -> str:
            if u and u[-1] in ".!?":
                return f"{u[:-1]} [{n}]{u[-1]}"
            return f"{u} [{n}]"

        section: list[str] = [f"**{head}**{'' if sentences else f' [{n}]'}:"]
        if sentences:
            joiner = "\n" if any(is_list_item(u) for u in sentences) else " "
            section.append(joiner.join(_marked(u) for u in sentences))
        if rows:
            header = tables.get(rows[0])
            table_lines = ([header] if header else []) + rows
            section.append("\n".join(table_lines))
        parts.append("\n\n".join(section))

    return "\n\n".join(parts), used_ns


# ---------------------------------------------------------------------------
# Citation validation
# ---------------------------------------------------------------------------

def validate_citations(text: str, n_evidence: int) -> tuple[str, list[int], dict]:
    """Strip citation markers that do not point at retrieved evidence and
    measure how completely the answer is cited."""
    valid = set(range(1, n_evidence + 1))
    used: set[int] = set()
    invalid: set[int] = set()

    def repl(m: re.Match) -> str:
        ns = [int(x) for x in re.split(r"\s*,\s*", m.group(1))]
        keep = sorted({n for n in ns if n in valid})
        invalid.update(n for n in ns if n not in valid)
        used.update(keep)
        return f"[{','.join(map(str, keep))}]" if keep else ""

    cleaned = _CITATION_RE.sub(repl, text).strip()
    units = [u for u in split_units(cleaned)
             if len(u) > 50 and not u.startswith("|") and not u.startswith("**")]
    cited = sum(1 for u in units if _CITATION_RE.search(u))
    stats = {
        "invalid_citations_removed": sorted(invalid),
        "citation_completeness": round(cited / len(units), 3) if units else 1.0,
        "n_citation_marks": len(used),
    }
    return cleaned, sorted(used), stats


def _make_citation(n: int, cand: Candidate) -> Citation:
    ch = cand.chunk
    return Citation(
        n=n, chunk_id=ch.id, doc_id=ch.doc_id,
        title=ch.meta.get("title", ch.doc_id), heading=ch.section() or ch.heading,
        page_start=ch.page_start, version=ch.meta.get("version", ""),
        status=ch.meta.get("status", "active"),
        quote=ch.text[:600],
        directive_number=ch.meta.get("directive_number", ""),
        original_source_url=ch.meta.get("original_source_url", ""),
        source_snapshot=ch.meta.get("source_snapshot", ""),
    )


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def _abstain_text(closest: list[Candidate]) -> str:
    lines = [
        "I can't answer that from the approved document set. The retrieved "
        "passages don't provide sufficient supporting evidence."
    ]
    if closest:
        lines.append("\nClosest sections found (shown for reference, not as evidence):")
        for c in closest[:3]:
            lines.append(f"- {c.chunk.label()}")
    lines.append(
        "\nIf this topic should be covered, please check with the document "
        "owner or rephrase the question."
    )
    return "\n".join(lines)


def answer(index: Index, question: str, role: str, cfg: PipelineConfig,
           generator=None, save_trace: bool = False) -> AnswerResult:
    t_start = time.perf_counter()
    decision_trace = DecisionTrace(
        question=question,
        role=role,
        config=cfg.to_dict(),
        source_snapshot=index.source_snapshot,
        index_generation=index.generation_id,
    )
    decision_trace.event(
        "query_normalization", "normalized",
        {**decision_trace.data["query"]},
    )
    ret: Retrieval = retrieve(index, question, role, cfg)
    decision_trace.event(
        "access_filter", "applied_before_scoring",
        {
            "initial_candidate_count": ret.trace.get("initial_candidate_count", len(index.chunks)),
            "allowed_candidate_count": ret.trace.get("access_allowed_count", 0),
            "removed_candidate_count": ret.filtered_out,
            "role": role,
        },
    )
    decision_trace.event(
        "candidate_retrieval", cfg.retrieval,
        {
            "retrieval_method": cfg.retrieval,
            "pool_count": len(ret.pool),
            "dense_scores_recorded": True,
            "sparse_scores_recorded": cfg.retrieval == "hybrid",
            "combined_scores_recorded": True,
        },
    )
    decision_trace.event(
        "reranking", "applied" if cfg.rerank else "not_configured",
        {"reranking_ms": round(ret.reranking_ms, 2), "selected_count": len(ret.candidates)},
    )

    evidence = list(ret.candidates)
    pre_version_count = len(evidence)
    conflict_note = ""
    if cfg.version_aware:
        evidence, conflict_note = resolve_versions(evidence)
    version_removed = pre_version_count - len(evidence)
    decision_trace.event(
        "version_filter", "removed_non_current" if version_removed else "no_conflict_removed",
        {
            "enabled": cfg.version_aware,
            "input_count": pre_version_count,
            "removed_count": version_removed,
            "output_count": len(evidence),
        },
    )

    focus_ok, focus_terms = focus_supported(question, evidence)

    timings = {
        "retrieval_ms": round(ret.retrieval_ms, 2),
        "reranking_ms": round(ret.reranking_ms, 2),
        "generation_ms": 0.0,
    }
    validation: dict = {}
    citations: list[Citation] = []
    gen_name = "extractive" if generator is None else generator.name

    is_ambiguous = ambiguous_question(question)
    if not evidence:
        abstention_reason = "no_accessible_evidence"
    elif is_ambiguous:
        abstention_reason = "ambiguous_question"
    elif cfg.evidence_threshold is not None and ret.support < cfg.evidence_threshold:
        abstention_reason = "evidence_below_threshold"
    elif cfg.evidence_threshold is not None and not focus_ok:
        abstention_reason = "answerability_focus_not_co_located"
    else:
        abstention_reason = ""
    abstain = bool(abstention_reason)
    threshold_passed = (
        True if cfg.evidence_threshold is None
        else ret.support >= cfg.evidence_threshold
    )
    decision_trace.event(
        "evidence_threshold", "passed" if threshold_passed else "failed",
        {
            "support": round(ret.support, 4),
            "threshold": cfg.evidence_threshold,
            "threshold_passed": threshold_passed,
        },
    )
    decision_trace.event(
        "answerability", "abstain" if abstain else "answerable",
        {
            "focus_terms": focus_terms,
            "focus_matched": focus_ok,
            "ambiguous_question": is_ambiguous,
            "gate_reason": abstention_reason,
            "heuristic_result_not_semantic_truth": True,
        },
    )

    if abstain:
        status, text = "abstained", _abstain_text(evidence or ret.candidates)
        decision_trace.event(
            "generation", "skipped_due_to_abstention",
            {"generator": gen_name, "reason": abstention_reason},
        )
    else:
        t_gen = time.perf_counter()
        if generator is not None:
            raw = generator.generate(SYSTEM_PROMPT, build_user_prompt(question, evidence))
            timings["generation_ms"] = round((time.perf_counter() - t_gen) * 1000, 2)
            if ABSTAIN_TOKEN in raw:
                status, text = "abstained", _abstain_text(evidence)
                abstention_reason = "model_provider_abstention"
            else:
                status = "answered"
                if cfg.validate_citations:
                    text, used_ns, validation = validate_citations(raw, len(evidence))
                else:
                    text = raw
                    used_ns = sorted({int(x) for m in _CITATION_RE.finditer(raw)
                                      for x in re.split(r"\s*,\s*", m.group(1))
                                      if int(x) <= len(evidence)})
                citations = [_make_citation(n, evidence[n - 1]) for n in used_ns]
            decision_trace.event(
                "generation", "provider_abstained" if status == "abstained" else "provider_answered",
                {
                    "generator": gen_name,
                    "generation_ms": timings["generation_ms"],
                    "prompt_and_full_output_omitted": True,
                },
                event_type="model_generated_interpretation",
            )
        else:
            text, used_ns = extractive_answer(question, evidence)
            timings["generation_ms"] = round((time.perf_counter() - t_gen) * 1000, 2)
            if not text:
                status, text = "abstained", _abstain_text(evidence)
                abstention_reason = "no_extractive_units_selected"
            else:
                status = "answered"
                citations = [_make_citation(n, evidence[n - 1]) for n in used_ns]
                _, _, validation = validate_citations(text, len(evidence))
                validation["mode"] = "extractive (citations grounded by construction)"
            decision_trace.event(
                "generation", "extractive_abstention" if status == "abstained" else "extractive_answered",
                {
                    "generator": gen_name,
                    "generation_ms": timings["generation_ms"],
                    "selected_citation_numbers": used_ns,
                },
            )

    if status == "answered" and conflict_note:
        text = f"{text}\n\n*{conflict_note}*"

    timings["total_ms"] = round((time.perf_counter() - t_start) * 1000, 2)
    pool_rows = [c.trace_row() for c in ret.pool]
    selected_rows = [
        {
            "chunk_id": c.chunk.id,
            "doc_id": c.chunk.doc_id,
            "directive_number": c.chunk.meta.get("directive_number", ""),
            "status": c.chunk.meta.get("status", ""),
            "heading": c.chunk.heading,
            "page_start": c.chunk.page_start,
            "score": round(c.score, 4),
        }
        for c in evidence
    ]
    decision_trace.event(
        "citation_validation",
        "completed" if status == "answered" else "not_applicable",
        {
            "validation": validation,
            "citation_count": len(citations),
        },
    )
    decision_trace.section("retrieval", {
        **ret.trace,
        "version_removed_count": version_removed,
        "candidate_scores": pool_rows,
        "selected_evidence": selected_rows,
    })
    decision_trace.section("answerability", {
        "support": round(ret.support, 4),
        "threshold": cfg.evidence_threshold,
        "focus_terms": focus_terms,
        "focus_matched": focus_ok,
        "result": "abstain" if abstention_reason else "answerable",
        "reason": abstention_reason,
    })
    decision_trace.section("citation_validation", validation)
    decision_trace.section("generation", {
        "generator": gen_name,
        "mode": "model_generated_interpretation" if generator else "deterministic_extractive",
        "latency_ms": timings["generation_ms"],
        "hidden_prompt_omitted": True,
    })
    # Compatibility fields retained for the existing UI and regression tests.
    decision_trace.section("access_filtered_chunks", ret.filtered_out)
    decision_trace.section("pool", pool_rows)
    decision_trace.section("evidence", [c.chunk.id for c in evidence])
    decision_trace.section("support", round(ret.support, 4))
    decision_trace.section("threshold", cfg.evidence_threshold)
    decision_trace.section("answerability_focus_terms", focus_terms)
    decision_trace.section("answerability_focus_matched", focus_ok)
    decision_trace.section("status", status)
    decision_trace.section("timings", timings)
    trace = decision_trace.finalize(
        status=status, abstention_reason=abstention_reason, timings=timings,
    )
    result = AnswerResult(
        question=question, role=role, config=cfg.name, status=status, text=text,
        citations=citations, support=round(ret.support, 4),
        conflict_note=conflict_note, generator=gen_name, timings=timings,
        validation=validation, evidence_ids=[c.chunk.id for c in evidence],
        trace=trace,
    )
    if save_trace:
        decision_trace.save(TRACES_DIR)
    return result
