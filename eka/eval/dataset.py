"""Evaluation dataset loading.

Each question is labelled with: whether the system should answer or abstain,
the facts a correct answer must (and must not) contain, which document
sections constitute relevant evidence, and which documents are acceptable to
cite. Groups: "core" (the headline 20), "access" (permission checks),
"stress" (documented hard negatives, reported separately).
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..config import EVAL_FILE


@dataclass
class EvalQuestion:
    id: str
    category: str                  # direct | multi | exact | ambiguous | unanswerable
    question: str
    role: str = "employee"
    should_answer: bool = True
    reference_answer: str = ""
    required_facts: list[str] = field(default_factory=list)
    forbidden_facts: list[str] = field(default_factory=list)
    # Each target: {"doc_id": ..., "sections": [substring, ...]}; a retrieved
    # chunk covers a target when doc_id matches and any section string occurs
    # in the chunk's heading or text (case-insensitive).
    targets: list[dict] = field(default_factory=list)
    acceptable_citation_docs: list[str] = field(default_factory=list)
    group: str = "core"
    notes: str = ""
    split: str = "development"
    authority_case: bool = False
    version_case: bool = False
    access_case: bool = False
    forbidden_citation_docs: list[str] = field(default_factory=list)
    expected_abstention_reason: str = ""


def load_questions(path: Path = EVAL_FILE) -> list[EvalQuestion]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [EvalQuestion(**q) for q in data["questions"]]


def load_dataset(path: Path = EVAL_FILE) -> tuple[dict, list[EvalQuestion]]:
    """Load dataset metadata and questions without discarding provenance."""
    data = json.loads(path.read_text(encoding="utf-8"))
    metadata = {key: value for key, value in data.items() if key != "questions"}
    return metadata, [EvalQuestion(**q) for q in data["questions"]]
