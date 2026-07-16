from eka.ingest.chunker import fixed_chunks, heading_chunks
from eka.ingest.parser import Block, DocMeta

META = DocMeta(doc_id="doc-x", title="Doc X", department="test")


def _blocks():
    return [
        Block("Intro paragraph that describes the document purpose in detail and "
              "sets the scene for the sections that follow it in the document.",
              ("Doc X",)),
        Block("Alpha section text " * 20, ("Doc X", "Alpha")),
        Block("| col1 | col2 |\n| --- | --- |\n| a | b |\n| c | d |",
              ("Doc X", "Tables"), kind="table"),
        Block("Tiny.", ("Doc X", "Tiny Section")),
    ]


def test_heading_chunks_carry_heading_and_keep_tables_whole():
    chunks = heading_chunks(META, _blocks(), max_chars=600, min_chars=50)
    assert all(c.doc_id == "doc-x" for c in chunks)
    alpha = [c for c in chunks if "Alpha" in c.heading]
    assert alpha, "expected a chunk for the Alpha section"
    table_chunks = [c for c in chunks if "| col1 | col2 |" in c.text]
    assert len(table_chunks) == 1
    assert "| c | d |" in table_chunks[0].text  # table not split


def test_heading_chunks_merge_tiny_sections_backward():
    chunks = heading_chunks(META, _blocks(), max_chars=2000, min_chars=50)
    assert not any(c.text == "Tiny." for c in chunks)
    assert any("Tiny." in c.text for c in chunks)


def test_heading_chunks_split_oversized_sections():
    blocks = [Block("Long sentence number %d. " % i * 10, ("Doc X", "Big")) for i in range(6)]
    chunks = heading_chunks(META, blocks, max_chars=500, min_chars=50)
    assert len(chunks) > 1
    assert all(len(c.text) <= 700 for c in chunks)
    assert any("part" in c.heading for c in chunks)


def test_fixed_chunks_windows_and_unique_ids():
    chunks = fixed_chunks(META, _blocks(), size=200, overlap=40)
    assert len(chunks) >= 3
    ids = [c.id for c in chunks]
    assert len(ids) == len(set(ids))
    assert all(len(c.text) <= 220 for c in chunks)


def test_chunk_metadata_carries_provenance_and_page_location():
    meta = DocMeta(
        doc_id="nasa:npr:7150-2d", title="NASA Software Engineering Requirements",
        stable_document_id="NPR-7150.2", directive_number="NPR 7150.2D",
        original_source_url="https://nodis3.gsfc.nasa.gov/example",
        revision="D", content_hash="f" * 64, source_snapshot="fixture-snapshot",
    )
    blocks = [Block("The requirement text.", ("Chapter 2", "Responsibilities"), page=11)]
    chunk = heading_chunks(meta, blocks, max_chars=500, min_chars=0)[0]
    assert chunk.page_start == chunk.page_end == 11
    assert chunk.meta["directive_number"] == "NPR 7150.2D"
    assert chunk.meta["content_hash"] == "f" * 64
    assert chunk.meta["source_snapshot"] == "fixture-snapshot"
