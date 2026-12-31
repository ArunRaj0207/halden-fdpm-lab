"""Parse the Halden corpus into rag/documents.jsonl, one record per section or table row.

    uv run python week03-04-capstone/ingest/parse.py [--ocr auto|saved]

Dates are half-open: effective_from <= opened_at < effective_to. A document that says
"to 31 December 2024, both dates included" is stored as effective_to 2025-01-01.
null dates mean the document states no validity period, NOT that it is always valid.
region_scope is ["all"], a list of pincodes, or ["UNKNOWN"] if the list could not be read.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import docx
import pandas as pd
import pymupdf

import ocr

ROOT = Path(__file__).resolve().parents[1]
DOCS, OUT = ROOT / "corpus" / "docs", ROOT / "rag" / "documents.jsonl"
FIELDS = ["doc_id", "doc_type", "version", "effective_from", "effective_to", "region_scope", "section_path", "page", "text"]
DOC_TYPES = {"POL": "policy", "ANX": "annex", "CIR": "circular", "MAN": "manual", "GW-": "goodwill_log", "EML": "email", "FAQ": "faq"}
DATE = r"(\d{1,2} [A-Z][a-z]+ \d{4})"
PINCODE = r"(?<!\d)[1-9]\d{5}(?!\d)"
REPEAT_SHARE = 0.60
# Printed names are split over two header lines in the scan, so they are fixed here, not read from OCR.
ANNEX_COLUMNS = ["SKU", "Category", "Product months", "Main part", "Main part months", "PCB months", "Other parts months", "Labour months"]


# =============================================================================
# PDF text: columns, repeated lines, sections
# =============================================================================
def find_gutter(page) -> tuple[float, float, float] | None:
    """(x of the gap, top, bottom) if the page has two columns, else None."""
    rows = collections.defaultdict(list)
    for x0, y0, x1, y1, *_ in page.get_text("words"):
        rows[round(y1)].append((x0, x1, y0, y1))
    mid, gaps, ys = page.rect.width / 2, [], []
    for words in rows.values():
        words.sort()
        for a, b in zip(words, words[1:]):
            if b[0] - a[1] >= 15 and a[1] < mid + 20 and b[0] > mid - 20:
                gaps.append((a[1], b[0]))
                ys += [a[2], b[3]]
    if len(gaps) < 5:
        return None
    left, right = max(g[0] for g in gaps), min(g[1] for g in gaps)
    return ((left + right) / 2, min(ys), max(ys)) if left < right else None


def page_lines(page, skip=()) -> list[str]:
    """Lines in reading order, from get_text("blocks").

    PyMuPDF puts both columns of a row into ONE block, so sorting blocks by x cannot separate
    them. Blocks are therefore extracted per column (clip), then sorted by y."""
    r, gutter = page.rect, None if skip else find_gutter(page)
    if gutter:
        x, top, bottom = gutter
        top, bottom = top - 1, page.rect.height if bottom > page.rect.height - 60 else bottom + 1
        clips = [pymupdf.Rect(0, 0, r.width, top), pymupdf.Rect(0, top, x, bottom),
                 pymupdf.Rect(x, top, r.width, bottom), pymupdf.Rect(0, bottom, r.width, r.height)]
    else:
        clips = [r]
    lines = []
    for clip in clips:
        blocks = [b for b in page.get_text("blocks", clip=clip) if b[6] == 0]
        blocks = [b for b in blocks if not any(pymupdf.Rect(b[:4]).intersects(s) for s in skip)]
        for b in sorted(blocks, key=lambda b: (round(b[1]), b[0])):
            lines += [ln.strip() for ln in b[4].splitlines() if ln.strip()]
    return lines


def mask(line: str) -> str:
    """'Page 4 of 22' and 'Page 5 of 22' must count as the same line."""
    return re.sub(r"\d+", "#", line)


def drop_repeated(pages: list[list[str]]) -> tuple[list[list[str]], int]:
    """Drop lines that repeat on more than 60% of a document's pages."""
    if len(pages) < 3:
        return pages, 0
    seen = collections.Counter(m for p in pages for m in {mask(ln) for ln in p if re.search("[A-Za-z]", ln)})
    bad = {m for m, n in seen.items() if n / len(pages) > REPEAT_SHARE}
    out = [[ln for ln in p if mask(ln) not in bad] for p in pages]
    return out, sum(map(len, pages)) - sum(map(len, out))


def split_sections(pages: list[list[str]]) -> list[tuple[str, int, str]]:
    """(section_path, first page, text) by numbered heading."""
    out, sec, path, start, buf = [], None, "Front matter", 1, []

    def flush():
        if buf:
            out.append((path, start, " ".join(buf)))
            buf.clear()

    for n, lines in enumerate(pages, 1):
        for ln in lines:
            if m := re.match(r"Section (\d{1,2}) ([A-Z].*)$", ln):
                flush()
                sec, start = (m[1], f"{m[1]} {m[2]}"), n
                path = sec[1]
            elif m := re.match(r"(Schedule [A-Z]) ([A-Z].*)$", ln):
                flush()
                sec, path, start = None, ln, n
            elif sec and (m := re.match(r"(\d{1,2})\.\d{1,2} [A-Z].*$", ln)) and m[1] == sec[0]:
                flush()
                path, start = f"{sec[1]} > {ln}", n
            else:
                buf.append(ln)
    flush()
    return out


# =============================================================================
# Metadata from the document's own text
# =============================================================================
def iso(text: str, plus_days: int = 0) -> str:
    return (datetime.strptime(text, "%d %B %Y") + timedelta(days=plus_days)).date().isoformat()


def metadata(doc_id: str, text: str) -> dict:
    def find(pat):
        m = re.search(pat, text)
        return m[1] if m else None

    meta = {"doc_id": doc_id, "doc_type": DOC_TYPES[doc_id[:3]], "version": find(r"Version: ?(\d+\.\d+)"),
            "effective_from": None, "effective_to": None, "region_scope": ["all"]}
    if d := find(rf"Effective from: ?{DATE}"):
        meta["effective_from"] = iso(d)
    if m := re.search(rf"opened from {DATE} to {DATE}, both dates included", text):
        meta["effective_from"], meta["effective_to"] = iso(m[1]), iso(m[2], plus_days=1)
    stated = find(r"Document: ?([A-Z]+-[A-Z0-9.\-]+)")
    assert stated in (None, doc_id), f"{doc_id}: the document calls itself {stated}"
    return meta


def record(meta: dict, section_path: str, page: int | None, text: str) -> dict:
    return {**meta, "section_path": section_path, "page": page, "text": re.sub(r"\s+", " ", text).strip()}


# =============================================================================
# One parser per format
# =============================================================================
def fault_rows(table) -> list[dict]:
    """Merged cells come back as None: fill them from the row above."""
    cols, *rows = [[None if c is None else " ".join(c.split()) for c in r] for r in table.extract()]
    above = [None] * len(cols)
    out = []
    for r in rows:
        above = [c if c is not None else a for c, a in zip(r, above)]
        out.append(dict(zip(cols, above)))
    return out


def parse_pdf(path: Path, stats: dict) -> list[dict]:
    with pymupdf.open(path) as pdf:
        # use_layout=False: by default find_tables() uses the pymupdf-layout model when it is installed.
        tables = {n: page.find_tables(use_layout=False).tables for n, page in enumerate(pdf, 1)} if path.stem.startswith("MAN") else {}
        pages = [page_lines(p, skip=[pymupdf.Rect(t.bbox) for t in tables.get(n, [])]) for n, p in enumerate(pdf, 1)]
        pages, removed = drop_repeated(pages)
        stats["repeated_lines_removed"][path.stem] = removed
        meta = metadata(path.stem, "\n".join(pages[0]))
        recs = [record(meta, *s) for s in split_sections(pages)]
        product = re.search(r"Halden (.+?) Service Manual", " ".join(pages[0]))
        for n, found in tables.items():
            for t in found:
                at = next(i for i, r in enumerate(recs) if r["section_path"].startswith("4 "))
                recs[at:at] = [record(meta, f"3 Fault codes > {row['Code']}", n,
                                      f"Product: {product[1]}; " + "; ".join(f"{k}: {v}" for k, v in row.items())) for row in fault_rows(t)]
        return recs


def annex_table_rows(pages: list[str]) -> tuple[list[tuple[int, list[str]]], list[str], list[tuple[int, str]]]:
    """Re-join the table across pages. Returns (rows, SKU lines that failed, other lines)."""
    rows, failed, other = [], [], []
    for n, text in enumerate(pages, 1):
        for ln in filter(None, map(str.strip, text.splitlines())):
            if m := re.search(r"HAL-[A-Z]{2}-\d{3}", ln):
                cells = re.findall(r"[A-Za-z]+|\d+", ln[m.end():])  # drops | _ and specks from ruling lines
                kinds = "".join("d" if c.isdigit() else "a" for c in cells)
                rows.append((n, [m[0], *cells])) if kinds == "adadddd" else failed.append(ln)
            else:
                other.append((n, ln))
    return rows, failed, other


def parse_annex(path: Path, stats: dict, mode: str) -> list[dict]:
    pages, stats["ocr_source"]["ANX-B"] = ocr.get_text(ocr.ANNEX, mode)
    if not pages:
        return []
    meta = metadata("ANX-B", "\n".join(pages))
    rows, failed, other = annex_table_rows(pages)
    stats["annex_failed_lines"] = failed
    prose = [(n, ln) for n, ln in other if len(re.findall(r"[a-z]{2,}", ln)) >= 4 and "months months" not in ln and not ln.startswith("SKU")]
    recs = [record(meta, "Annex B > Notes", prose[0][0], " ".join(ln for _, ln in prose))] if prose else []
    return recs + [record(meta, f"Annex B > {c[0]}", n, "; ".join(f"{k}: {v}" for k, v in zip(ANNEX_COLUMNS, c))) for n, c in rows]


def parse_docx(path: Path, stats: dict, mode: str) -> list[dict]:
    d = docx.Document(str(path))
    sections = [["Front matter", []]]
    for p in d.paragraphs:
        if p.style.name.startswith("Heading"):
            sections.append([p.text, []])
        elif p._p.xpath(".//a:blip"):
            pages, stats["ocr_source"][path.stem] = ocr.get_text(ocr.KERALA, mode)
            pins = [x for t in pages for x in re.findall(PINCODE, t)]
            sections[-1][1].append("Pincodes (read by OCR from an image): " + (", ".join(pins) or "NOT READABLE") + ".")
        elif p.text.strip():
            sections[-1][1].append(p.text)
    full = "\n".join(t for _, ts in sections for t in ts)
    meta = metadata(path.stem, full)
    pins = sorted(set(re.findall(PINCODE, full)))
    # A circular must never fall back to "all": that would give relief to everyone.
    meta["region_scope"] = pins or ["UNKNOWN"]
    return [record(meta, name, None, " ".join(ts)) for name, ts in sections if ts]


def parse_xlsx(path: Path) -> list[dict]:
    df = pd.read_excel(path, dtype=str, keep_default_na=False)
    meta = metadata(path.stem, "")
    return [record(meta, f"Row {r[df.columns[0]]}", None, "; ".join(f"{k}: {v}" for k, v in r.items())) for r in df.to_dict("records")]


def sentences(text: str) -> list[str]:
    """Sentences in an email body, ignoring quote marks at the start of each line."""
    clean = "\n".join(re.sub(r"^[>\s]+", "", ln) for ln in text.splitlines())
    clean = re.sub(r"(?m)^(From|Date|Subject|On) ?.*?(:.*|wrote:)$", "", clean)
    return [s.strip() for ln in clean.splitlines() for s in re.split(r"(?<=[.?!])\s+", ln) if re.search(r"[.?!]$", s.strip())]


def parse_email(path: Path) -> list[dict]:
    meta, recs, seen = metadata(path.stem, ""), [], set()
    for n, msg in enumerate(re.split(r"\n=+ NEXT MESSAGE =+\n", path.read_text(encoding="utf-8")), 1):
        head, _, body = msg.strip().partition("\n\n")
        who = re.search(r"From: (.+?) <", head)[1]
        when = re.search(rf"Date: {DATE}", head)[1]
        keep = []
        for ln in body.splitlines():
            if ln.rstrip() == "--":  # signature starts; quoted history follows it
                break
            if not ln.startswith(">") and not re.match(r"On .+ wrote:$", ln):
                keep.append(ln)
        fresh = [s for s in sentences("\n".join(keep)) if not (s in seen or seen.add(s))]
        recs.append(record(meta, f"Message {n} > {who}, {iso(when)}", None, " ".join(fresh)))
    return recs


def parse_markdown(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    meta = metadata(path.stem, text)
    first, *rest = re.split(r"(?m)^## ", text)
    recs = [record(meta, "Front matter", None, first.lstrip("# "))]
    return recs + [record(meta, q.strip(), None, f"{q.strip()} {a}") for q, _, a in (s.partition("\n") for s in rest)]


# =============================================================================
# Run
# =============================================================================
def parse_all(mode: str = "auto") -> tuple[list[dict], dict]:
    stats = {"repeated_lines_removed": {}, "ocr_source": {}, "annex_failed_lines": []}
    recs = []
    for path in sorted(DOCS.iterdir()):
        if path.name.startswith((".", "~")):
            continue
        if path.stem == "ANX-B":
            recs += parse_annex(path, stats, mode)
        elif path.suffix == ".pdf":
            recs += parse_pdf(path, stats)
        elif path.suffix == ".docx":
            recs += parse_docx(path, stats, mode)
        elif path.suffix == ".xlsx":
            recs += parse_xlsx(path)
        elif path.suffix == ".txt":
            recs += parse_email(path)
        elif path.suffix == ".md":
            recs += parse_markdown(path)
    # The old policy doesn't know its own end date; the new one says what it supersedes.
    for r in [r for r in recs if r["section_path"] == "Front matter"]:
        if m := re.search(r"Supersedes: ?([A-Z]+-[\d.]+\d)", r["text"]):
            for old in recs:
                if old["doc_id"] == m[1]:
                    old["effective_to"] = r["effective_from"]
    return [{k: r[k] for k in FIELDS} for r in recs], stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ocr", choices=["auto", "saved"], default="auto")
    recs, stats = parse_all(ap.parse_args().ocr)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
    counts = collections.Counter(r["doc_id"] for r in recs)
    print(f"Wrote {len(recs)} records from {len(counts)} documents to {OUT}")
    for k, v in counts.items():
        print(f"  {k:16} {v}")
    print("OCR text:", stats["ocr_source"])


if __name__ == "__main__":
    main()
