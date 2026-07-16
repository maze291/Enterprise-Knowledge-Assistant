"""Build the demo corpus: copy markdown sources into corpus/ and render two
documents to PDF so the PDF ingestion path (pages, font-size headings,
repeated footers, metadata) is exercised for real.

Usage: python scripts/build_corpus.py
"""

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eka.config import CORPUS_DIR, CORPUS_SRC_DIR
from eka.ingest.pdfgen import markdown_to_pdf

# These two exist ONLY as PDFs in the built corpus (no duplicate markdown).
RENDER_TO_PDF = {"code-of-conduct.md", "incident-response-procedure.md"}


def main() -> None:
    if CORPUS_DIR.exists():
        shutil.rmtree(CORPUS_DIR)
    n_md = n_pdf = 0
    for src in sorted(CORPUS_SRC_DIR.rglob("*.md")):
        rel = src.relative_to(CORPUS_SRC_DIR)
        if src.name in RENDER_TO_PDF:
            out = CORPUS_DIR / rel.with_suffix(".pdf")
            markdown_to_pdf(src, out)
            n_pdf += 1
            print(f"  pdf  {rel.with_suffix('.pdf')}")
        else:
            out = CORPUS_DIR / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, out)
            n_md += 1
            print(f"  md   {rel}")
    print(f"Built corpus at {CORPUS_DIR}: {n_md} markdown + {n_pdf} PDF documents.")


if __name__ == "__main__":
    main()
