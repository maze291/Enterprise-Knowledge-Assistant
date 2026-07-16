"""Pipeline configurations, roles and project paths.

Two named configurations power the baseline-vs-improved experiment that the
evaluation suite reports on. Everything that differs between them is captured
here so a run is fully described by its config name.
"""

from dataclasses import asdict, dataclass, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CORPUS_SRC_DIR = ROOT / "corpus_src"   # authored markdown sources (tracked)
CORPUS_DIR = ROOT / "corpus"           # built corpus: markdown + rendered PDFs
INDEX_DIR = ROOT / "var" / "index"     # persisted indexes, one per chunker variant
RESULTS_DIR = ROOT / "results"         # evaluation outputs
TRACES_DIR = ROOT / "runs" / "traces"  # per-query observability traces
EVAL_FILE = ROOT / "eval" / "questions.json"
NASA_DEVELOPMENT_FILE = ROOT / "eval" / "nasa_questions.json"
NASA_HOLDOUT_FILE = ROOT / "eval" / "nasa_holdout_questions.json"
SOURCES_DIR = ROOT / "sources"
NASA_MANIFEST = SOURCES_DIR / "nasa.yaml"
NASA_LOCK = SOURCES_DIR / "nasa.lock.json"
NASA_RAW_DIR = CORPUS_DIR / "nasa" / "raw"
NASA_INDEX_DIR = INDEX_DIR / "nasa"
LIFECYCLE_DIR = ROOT / "var" / "lifecycle"


def nasa_lifecycle_profile(variant: str) -> str:
    """Return the lifecycle profile paired with a NASA index variant."""
    if variant not in {"fixed", "heading"}:
        raise ValueError(f"Unknown NASA index variant: {variant}")
    return "nasa" if variant == "heading" else f"nasa-{variant}"

# Which document audiences each UI role may retrieve from. Simulates
# enterprise document-level access control without a real identity provider.
ROLE_AUDIENCES: dict[str, frozenset[str]] = {
    "employee": frozenset({"all"}),
    "hr": frozenset({"all", "hr"}),
    "engineering": frozenset({"all", "engineering"}),
    "it-admin": frozenset({"all", "engineering", "it"}),
}
DEFAULT_ROLE = "employee"


@dataclass(frozen=True)
class PipelineConfig:
    name: str
    description: str
    chunker: str                     # "fixed" | "heading"
    chunk_size: int                  # fixed: window chars; heading: max section chars
    chunk_overlap: int               # fixed chunker only
    retrieval: str                   # "dense" | "hybrid"
    top_k_retrieve: int              # candidate pool size
    top_k_final: int                 # evidence passed to generation
    rerank: bool                     # heuristic term-coverage rerank
    evidence_threshold: float | None # abstain below this support score; None = never
    validate_citations: bool         # strip citations not backed by retrieved evidence
    version_aware: bool              # filter superseded docs when active version present

    @property
    def index_variant(self) -> str:
        """Indexes depend only on how documents were chunked."""
        return self.chunker

    def to_dict(self) -> dict:
        return asdict(self)


BASELINE = PipelineConfig(
    name="baseline",
    description=(
        "Fixed-size chunks, dense-only retrieval, top-3 evidence, no evidence "
        "threshold, no citation validation, no version handling."
    ),
    chunker="fixed",
    chunk_size=500,
    chunk_overlap=80,
    retrieval="dense",
    top_k_retrieve=3,
    top_k_final=3,
    rerank=False,
    evidence_threshold=None,
    validate_citations=False,
    version_aware=False,
)

IMPROVED = PipelineConfig(
    name="improved",
    description=(
        "Heading-aware chunks, hybrid dense+BM25 retrieval fused with RRF, "
        "heuristic rerank to top-8 evidence, evidence-based abstention, "
        "validated citations, version-aware filtering."
    ),
    chunker="heading",
    chunk_size=1400,
    chunk_overlap=0,
    retrieval="hybrid",
    top_k_retrieve=24,
    top_k_final=8,
    rerank=True,
    # Calibrated on the labelled eval set (see results/calibration.md); with a
    # 20-question set this is indicative, not a production-grade calibration.
    evidence_threshold=0.365,
    validate_citations=True,
    version_aware=True,
)

CONFIGS: dict[str, PipelineConfig] = {c.name: c for c in (BASELINE, IMPROVED)}

# NASA thresholds are calibrated only on NASA_DEVELOPMENT_FILE.  The holdout
# command refuses to run until the calibration record is frozen.
NASA_BASELINE = replace(BASELINE, name="nasa_development_baseline")
NASA_IMPROVED = replace(
    IMPROVED,
    name="nasa_development_improved",
    # Frozen from the 34-question NASA development support scan.  The lowest
    # answerable multi-document case scored 0.3579; the holdout was not run.
    evidence_threshold=0.34,
)
