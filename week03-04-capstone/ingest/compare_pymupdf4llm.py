"""Would pymupdf4llm have fixed each planted failure on its own? Measured, not assumed.

    uv run --with pymupdf4llm python week03-04-capstone/ingest/compare_pymupdf4llm.py

Writes rag/pymupdf4llm_check.json, which report.py quotes. The parser never uses this library.
"""
import json
import re
from importlib.metadata import version

import pymupdf4llm

import parse

truth = json.loads((parse.ROOT / "corpus" / "ground_truth" / "expected.json").read_text(encoding="utf-8"))
md = lambda f, **k: pymupdf4llm.to_markdown(str(parse.DOCS / f), **k)
plain = lambda t: " ".join(re.sub(r"[*#|]|<br>", " ", t).split())
recs, _ = parse.parse_all("saved")
want = lambda doc, page=None: [r["text"] for r in recs if r["doc_id"] == doc and page in (None, r["page"]) and r["section_path"] != "Front matter"]

a = plain(md("POL-3.2.pdf", pages=[5]))
pos = [a.find(t) for t in want("POL-3.2", 6)]
b_default, b_off = md("POL-4.0.pdf"), md("POL-4.0.pdf", header=False, footer=False)
c = md("ANX-B.pdf")
c_right = sum(all(re.search(rf"\|\s*{re.escape(x)}\s*(?=\|)", line) for x in row) for row in truth["annex_rows"] for line in c.splitlines() if row[0] in line)
d = plain(md("EML-AMC.txt").replace(">", " "))
e = md("CIR-KL-2024-07.docx")
fault = "\n".join(md(f"{m}.pdf", pages=[2]) for m in truth["fault_rows"])
rows = [[plain(x) for x in ln.strip("|").split("|")] for ln in fault.splitlines() if re.match(r"\|E\d\|", ln)]
flat, last = [], None
for spec in truth["fault_rows"].values():
    for r in spec:
        last = r[4] or last
        flat.append([*r[:4], last, r[5]])

out = {"version": version("pymupdf4llm"),
       "a_clauses_whole_in_order": f"{sum(p >= 0 for p in pos)} of {len(pos)}", "a_in_order": pos == sorted(pos),
       "b_lines_left_default": b_default.count("HALDEN CONFIDENTIAL"), "b_lines_left_options": b_off.count("HALDEN CONFIDENTIAL"),
       "b_clauses_kept_options": f"{sum(t in plain(b_off) for t in want('POL-4.0'))} of {len(want('POL-4.0'))}",
       "c_skus_found": sum(r[0] in c for r in truth["annex_rows"]), "c_rows_right": c_right,
       "d_key_sentence_count": d.count("AMC customers are exempt from clause 7.3."),
       "e_pincodes": len(set(re.findall(parse.PINCODE, e)) & set(truth["kerala_pincodes"])),
       "f_fault_rows_right": sum(r in rows for r in flat), "f_fault_rows": len(flat)}
(parse.ROOT / "rag" / "pymupdf4llm_check.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
print(json.dumps(out, indent=1))
