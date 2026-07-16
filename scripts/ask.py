"""Ask a single question from the command line.

Usage:
  python scripts/ask.py "How much is the home-office stipend?"
  python scripts/ask.py "What does SWE-002 require?" --corpus nasa
  python scripts/ask.py "What are the disciplinary steps?" --role hr --config improved
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eka.config import (CONFIGS, NASA_BASELINE, NASA_IMPROVED, NASA_INDEX_DIR,
                        ROLE_AUDIENCES)
from eka.index.store import load_index
from eka.rag.answer import answer
from eka.rag.provider import generator_from_env


def resolve_runtime(corpus: str, config: str):
    """Resolve the named CLI profile without changing legacy defaults."""
    if corpus == "nasa":
        cfg = {"baseline": NASA_BASELINE, "improved": NASA_IMPROVED}[config]
        return cfg, NASA_INDEX_DIR
    return CONFIGS[config], None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--role", choices=sorted(ROLE_AUDIENCES), default="employee")
    ap.add_argument("--config", choices=sorted(CONFIGS), default="improved")
    ap.add_argument("--corpus", choices=("meridian", "nasa"), default="meridian")
    ap.add_argument("--llm", action="store_true")
    args = ap.parse_args()

    cfg, root = resolve_runtime(args.corpus, args.config)
    index = load_index(cfg.index_variant, root=root) if root else load_index(cfg.index_variant)
    generator = generator_from_env() if args.llm else None
    res = answer(index, args.question, args.role, cfg, generator=generator, save_trace=True)

    print(f"\n[{res.status.upper()}] support={res.support}  "
          f"(retrieval {res.timings['retrieval_ms']} ms, total {res.timings['total_ms']} ms)\n")
    print(res.text)
    if res.citations:
        print("\nCitations:")
        for c in res.citations:
            page = f", p. {c.page_start}" if c.page_start else ""
            print(f"  [{c.n}] {c.title}: {c.heading} (v{c.version}{page})")


if __name__ == "__main__":
    main()
