"""Render a markdown source document to a simple, structured PDF.

Used by scripts/build_corpus.py so the demo corpus genuinely contains PDFs
(with pages, font-size headings and repeated footers) and the PDF ingestion
path (heading detection, page mapping, boilerplate removal) is exercised
for real. Document metadata is embedded in the PDF `subject` field as JSON.
"""

import json
from pathlib import Path

import fitz  # PyMuPDF

from .parser import parse_markdown

PAGE_W, PAGE_H = 595, 842  # A4 in points
MARGIN_X = 54
TOP_Y = 64
BOTTOM_Y = 770


def markdown_to_pdf(md_path: Path, out_path: Path) -> None:
    meta, blocks = parse_markdown(md_path)
    doc = fitz.open()
    fonts = {"helv": fitz.Font("helv"), "hebo": fitz.Font("hebo"), "cour": fitz.Font("cour")}
    state = {"page": None, "y": TOP_Y}

    def new_page() -> None:
        state["page"] = doc.new_page(width=PAGE_W, height=PAGE_H)
        state["y"] = TOP_Y

    def ensure(height: float) -> None:
        if state["page"] is None or state["y"] + height > BOTTOM_Y:
            new_page()

    def wrap(text: str, fontname: str, size: float, width: float) -> list[str]:
        font = fonts[fontname]
        words = text.split()
        lines: list[str] = []
        cur = ""
        for w in words:
            cand = (cur + " " + w).strip()
            if font.text_length(cand, size) <= width:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines or [""]

    def put(text: str, size: float = 10.0, bold: bool = False, indent: float = 0.0,
            gap_after: float = 6.0) -> None:
        fontname = "hebo" if bold else "helv"
        width = PAGE_W - 2 * MARGIN_X - indent
        line_h = size * 1.4
        lines = wrap(text, fontname, size, width)
        ensure(line_h * min(len(lines), 2))
        for ln in lines:
            ensure(line_h)
            state["page"].insert_text((MARGIN_X + indent, state["y"]), ln,
                                      fontsize=size, fontname=fontname)
            state["y"] += line_h
        state["y"] += gap_after

    rendered: tuple[str, ...] = ()
    for blk in blocks:
        hp = blk.heading_path
        for level in range(len(hp)):
            if level < len(rendered) and rendered[level] == hp[level]:
                continue
            htext = hp[level]
            if not htext:
                continue
            if level == 0:
                put(htext, size=16, bold=True, gap_after=10)
            elif level == 1:
                state["y"] += 4
                put(htext, size=13, bold=True, gap_after=7)
            else:
                put(htext, size=11.5, bold=True, gap_after=6)
        rendered = hp

        if blk.kind == "list":
            for line in blk.text.splitlines():
                put(line, size=10, indent=14, gap_after=2)
            state["y"] += 5
        elif blk.kind == "table":
            for line in blk.text.splitlines():
                ensure(11)
                state["page"].insert_text((MARGIN_X, state["y"]), line,
                                          fontsize=8.5, fontname="cour")
                state["y"] += 11
            state["y"] += 6
        else:
            put(blk.text, size=10)

    if state["page"] is None:
        new_page()

    total = doc.page_count
    for idx, page in enumerate(doc, start=1):
        page.insert_text(
            (MARGIN_X, PAGE_H - 30),
            f"Meridian Systems - Internal Use Only | Page {idx} of {total}",
            fontsize=8, fontname="helv", color=(0.45, 0.45, 0.45),
        )

    payload = {k: v for k, v in meta.to_dict().items() if k not in ("source_path", "source_type")}
    doc.set_metadata({"title": meta.title, "subject": json.dumps(payload)})
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    doc.close()
