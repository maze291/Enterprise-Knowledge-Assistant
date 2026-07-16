import json
import textwrap
from pathlib import Path

import pytest

from eka.ingest.parser import metadata_from_lock, parse_any, parse_html, parse_markdown, parse_pdf
from eka.ingest.pdfgen import markdown_to_pdf

MD = """\
---
doc_id: sample-doc
title: Sample Policy
policy_code: POL-X
department: test
version: "1.1"
status: active
audience: [all, hr]
---

# Sample Policy (POL-X)

Intro paragraph with enough words to be a block.

## Section One

Body of section one. It has two sentences.

- item alpha
- item beta

## Section Two

| name | limit |
| --- | --- |
| gadget | $10 |

Closing paragraph.
"""


def test_parse_markdown_front_matter_and_structure(tmp_path):
    p = tmp_path / "sample.md"
    p.write_text(textwrap.dedent(MD), encoding="utf-8")
    meta, blocks = parse_markdown(p)
    assert meta.doc_id == "sample-doc"
    assert meta.version == "1.1"
    assert meta.audience == ["all", "hr"]
    kinds = [b.kind for b in blocks]
    assert "table" in kinds and "list" in kinds and "para" in kinds
    s1 = [b for b in blocks if b.heading_path[-1:] == ("Section One",)]
    assert s1, "blocks under Section One expected"


def test_pdf_roundtrip_preserves_metadata_headings_pages(tmp_path):
    src = tmp_path / "sample.md"
    # Filler sections push the PDF past one page. Tokens are all unique letters:
    # repeated identical lines would (correctly) be stripped as boilerplate.
    letters = "abcdefghijklmnopqrstuvwxyz"
    long_md = textwrap.dedent(MD) + "".join(
        f"\n## Filler {letters[i]}\n\n"
        + " ".join(f"seg{letters[i]}{letters[j // 26]}{letters[j % 26]}" for j in range(140))
        for i in range(8)
    )
    src.write_text(long_md, encoding="utf-8")
    pdf_path = tmp_path / "sample.pdf"
    markdown_to_pdf(src, pdf_path)

    meta, blocks = parse_pdf(pdf_path)
    assert meta.doc_id == "sample-doc"          # metadata via PDF subject JSON
    assert meta.policy_code == "POL-X"
    assert all(b.page is not None for b in blocks)
    assert max(b.page for b in blocks) >= 2      # multi-page
    headings = {h for b in blocks for h in b.heading_path}
    assert "Section One" in headings             # font-size heading detection
    text = " ".join(b.text for b in blocks)
    assert "Internal Use Only" not in text       # repeated footer removed


def test_nodis_html_metadata_and_section_preservation():
    fixture = Path(__file__).parent / "fixtures" / "nasa" / "npr-7150-2d-sample.html"
    meta, blocks = parse_html(fixture)
    assert meta.directive_number == "NPR 7150.2D"
    assert meta.effective_date == "March 08, 2022"
    assert meta.expiration_date == "March 08, 2027"
    assert meta.responsible_office == "Office of the Chief Engineer"
    requirement = next(block for block in blocks if "SWE-002" in block.text)
    assert requirement.heading_path[-1] == "2.1 Roles and Responsibilities Associated with this Directive"
    assert "Unrelated Navigation" not in " ".join(block.text for block in blocks)


def test_parse_any_rejects_unsupported_or_empty_html(tmp_path):
    unsupported = tmp_path / "document.txt"
    unsupported.write_text("not supported", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported document type"):
        parse_any(unsupported)
    empty = tmp_path / "empty.html"
    empty.write_text("<html><script>ignored()</script></html>", encoding="utf-8")
    with pytest.raises(ValueError, match="no parseable content"):
        parse_html(empty)


def test_lock_metadata_preserves_current_and_historical_versions(tmp_path):
    lock = {
        "snapshot_id": "fixture-lock",
        "documents": [
            {"source_id": "nasa:npr:7150-2d", "stable_document_id": "NPR-7150.2",
             "directive_number": "NPR 7150.2D", "title": "Current", "revision": "D",
             "status": "current", "local_source_filename": "current.pdf",
             "content_type": "application/pdf", "content_hash": "a" * 64},
            {"source_id": "nasa:npr:7150-2c", "stable_document_id": "NPR-7150.2",
             "directive_number": "NPR 7150.2C", "title": "Historical", "revision": "C",
             "status": "historical", "local_source_filename": "historical.html",
             "content_type": "text/html", "content_hash": "b" * 64,
             "superseded_by": "nasa:npr:7150-2d"},
        ],
    }
    path = tmp_path / "lock.json"
    path.write_text(json.dumps(lock), encoding="utf-8")
    metadata = metadata_from_lock(path)
    assert metadata["current.pdf"]["status"] == "current"
    assert metadata["historical.html"]["status"] == "historical"
    assert metadata["historical.html"]["superseded_by"] == "nasa:npr:7150-2d"
