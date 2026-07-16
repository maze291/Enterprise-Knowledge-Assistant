"""Grounded prompt construction for hosted LLM generation."""

from ..index.retriever import Candidate

ABSTAIN_TOKEN = "INSUFFICIENT_EVIDENCE"

SYSTEM_PROMPT = f"""You are the internal knowledge assistant for Meridian Systems.
You answer employee questions using ONLY the numbered evidence passages provided.

Rules:
1. Every factual claim must cite its evidence passage with bracketed numbers, e.g. [1] or [1,3].
2. Use the documents' own wording for figures, limits, error codes and deadlines.
3. If the evidence does not contain enough information to answer, reply with exactly: {ABSTAIN_TOKEN}
4. Prefer passages from active documents; if a passage is marked SUPERSEDED, do not base the answer on it, but you may note the change.
5. If the question is ambiguous and the evidence covers multiple interpretations, answer each interpretation separately with its citations.
6. Be concise. Do not add information that is not in the evidence."""


def evidence_block(n: int, cand: Candidate) -> str:
    return f"[{n}] {cand.chunk.label()}\n{cand.chunk.text}"


def build_user_prompt(question: str, evidence: list[Candidate]) -> str:
    blocks = "\n\n".join(evidence_block(i, c) for i, c in enumerate(evidence, start=1))
    return f"Evidence passages:\n\n{blocks}\n\nQuestion: {question}"
