"""Build the 12-document Halden corpus, with every defect planted on purpose.

    uv run python week03-04-capstone/corpus/build_corpus.py

Reads data/raw/*.csv (real SKUs, pincodes, ticket ids). Writes:
  corpus/docs/           the 12 documents
  corpus/ground_truth/   source text and expected counts, for checking only
  corpus/ANSWER_KEY.md   planted defects and key facts (never index this)
Seeded: the content is the same on every run.
"""
from __future__ import annotations

import collections
import io
import json
import random
from datetime import date, datetime
from pathlib import Path

import docx
import numpy as np
import pandas as pd
import pymupdf
from docx.shared import Inches
from PIL import Image, ImageFilter

import content as C
from answer_key import write_answer_key

SEED = 42
HERE = Path(__file__).resolve().parent
RAW = HERE.parents[1] / "data" / "raw"
DOCS, TRUTH = HERE / "docs", HERE / "ground_truth"
W, H, M = 595, 842, 60  # A4 in points, margin
KL_WINDOW, TN_WINDOW = ("2024-08-01", "2024-12-31"), ("2024-12-01", "2025-03-31")  # inclusive, as printed
FIXED_TIME = datetime(2026, 12, 31)


# =============================================================================
# PDF drawing helpers
# =============================================================================
def wrap(text: str, width: float, size: float, font: str = "helv") -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and pymupdf.get_text_length(trial, font, size) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + [cur] if cur else lines


def item_lines(item, width) -> list[tuple[str, str, float, float]]:
    """(text, font, size, line height) for one content item. Height 0 text "" = gap."""
    kind = item[0]
    if kind == "title":
        return [(item[1], "hebo", 20, 30)]
    if kind == "sec":
        return [(f"Section {item[1]} {item[2]}", "hebo", 14, 22), ("", "helv", 10, 8)]
    if kind == "sch":
        return [(f"Schedule {item[1]} {item[2]}", "hebo", 14, 22), ("", "helv", 10, 8)]
    if kind == "p":
        return [(t, "helv", 10, 14) for t in wrap(item[1], width, 10)] + [("", "helv", 10, 10)]
    if kind == "cl":
        return ([(f"{item[1]} {item[2]}", "hebo", 11, 18)]
                + [(t, "helv", 10, 14) for t in wrap(item[3], width, 10)] + [("", "helv", 10, 12)])
    raise ValueError(kind)


def draw(page, items, x=M, y=90, width=W - 2 * M) -> float:
    for item in items:
        for text, font, size, height in item_lines(item, width):
            if text:
                page.insert_text((x, y), text, fontname=font, fontsize=size)
            y += height
    assert y < H - 50, f"page overflow: {items[0]}"
    return y


def draw_two_columns(page, items) -> None:
    """PLANTED DEFECT: both columns are written one row at a time, straight across,
    as some layout tools do. Reading in file order splices the two columns."""
    y = draw(page, items[:1])
    gap = 30
    width = (W - 2 * M - gap) / 2
    body = items[1:]
    half = len(body) // 2
    left = [ln for it in body[:half] for ln in item_lines(it, width)]
    right = [ln for it in body[half:] for ln in item_lines(it, width)]
    yl = yr = y
    for i in range(max(len(left), len(right))):
        if i < len(left):
            text, font, size, height = left[i]
            page.insert_text((M, yl), text, fontname=font, fontsize=size) if text else None
            yl += height
        if i < len(right):
            text, font, size, height = right[i]
            page.insert_text((M + width + gap, yr), text, fontname=font, fontsize=size) if text else None
            yr += height


def save_pdf(doc, name: str, title: str) -> None:
    doc.set_metadata({"title": title, "creationDate": "D:20261231000000Z", "modDate": "D:20261231000000Z"})
    doc.save(DOCS / f"{name}.pdf", garbage=3, deflate=True, no_new_id=True)


# =============================================================================
# Policies
# =============================================================================
def build_policy(name, title, pages, two_col_page=None, header=False) -> None:
    doc = pymupdf.open()
    for n, items in enumerate(pages, 1):
        page = doc.new_page(width=W, height=H)
        if header:  # PLANTED DEFECT: same line at the top and bottom of every page
            line = f"HALDEN CONFIDENTIAL \u00b7 Page {n} of {len(pages)}"
            page.insert_text((M, 40), line, fontname="helv", fontsize=8)
        draw_two_columns(page, items) if n == two_col_page else draw(page, items)
        if header:
            page.insert_text((M, H - 30), line, fontname="helv", fontsize=8)
    save_pdf(doc, name, title)


# =============================================================================
# ANX-B: image-only scan
# =============================================================================
ANX_COLS = ["SKU", "Category", "Product", "Main part", "Main part months", "PCB months", "Other parts", "Labour"]
MAIN_PART = {"AC": "compressor", "fridge": "compressor", "washer": "motor", "purifier": "pump"}


def annex_rows(products: pd.DataFrame) -> list[list[str]]:
    rows = []
    for i, p in enumerate(products.itertuples()):
        base = int(p.warranty_months)
        main = {"AC": [60, 120][i % 2], "fridge": [60, 84][i % 2], "washer": 60, "purifier": base}[p.category]
        pcb = 24 if p.category == "AC" else base
        rows.append([p.sku, p.category, str(base), MAIN_PART[p.category], str(main), str(pcb), str(base), str(base)])
    return rows


def scan(page, angle: float, rng) -> Image.Image:
    """Turn a clean page into a grey, tilted, noisy scan."""
    pix = page.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
    img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    img = img.rotate(angle, resample=Image.BICUBIC, fillcolor=255).filter(ImageFilter.GaussianBlur(0.7))
    arr = np.asarray(img, dtype=float) * 0.94 + rng.normal(0, 14, (pix.height, pix.width))
    specks = rng.random(arr.shape)
    arr[specks < 0.0006] = 40
    return Image.fromarray(np.clip(arr, 0, 255).astype("uint8"))


def build_annex(rows) -> None:
    rng = np.random.default_rng(SEED)
    split = 22  # PLANTED DEFECT: rows 1-22 on p. 1, 23-40 on p. 2 with no column names
    xs = [M, 135, 195, 250, 325, 400, 455, 505, 550]
    intro = ["Annex B: Parts coverage matrix", "Document: ANX-B   Version: 1.0   Effective from: 1 January 2023",
             "All figures are months from the purchase date. Applies to all regions."]
    notes = ["Main part is the compressor, motor or pump.",
             "After the product warranty ends, only the part is free and the visit is chargeable.",
             "Consumables (filters, RO membranes, UV lamps) have no cover."]
    out = pymupdf.open()
    header = ["SKU", "Category", "Product", "Main part", "Main part", "PCB", "Other", "Labour"]
    header2 = ["", "", "months", "", "months", "months", "months", "months"]
    for n, chunk in enumerate((rows[:split], rows[split:]), 1):
        tmp = pymupdf.open()
        page = tmp.new_page(width=W, height=H)
        y, truth = 80, []
        if n == 1:
            for i, t in enumerate(intro):
                page.insert_text((M, y), t, fontname="hebo" if i == 0 else "helv", fontsize=15 if i == 0 else 10)
                truth.append(" ".join(t.split()))
                y += 24 if i == 0 else 17
            y += 12
            top = y - 14
            for cells in (header, header2):
                for x, t in zip(xs, cells):
                    page.insert_text((x + 4, y), t, fontname="hebo", fontsize=9)
                truth.append(" ".join(t for t in cells if t))
                y += 12
            y += 5
        else:
            top = y - 14
        ys = [top] + ([y - 13] if n == 1 else [])
        for r in chunk:
            for x, t in zip(xs, r):
                page.insert_text((x + 4, y), t, fontname="helv", fontsize=10)
            truth.append(" ".join(r))
            y += 22
            ys.append(y - 14)
        for yy in ys:
            page.draw_line((xs[0], yy), (xs[-1], yy), width=0.5)
        for x in xs:
            page.draw_line((x, ys[0]), (x, ys[-1]), width=0.5)
        if n == 2:
            y += 14
            for t in notes:
                page.insert_text((M, y), t, fontname="helv", fontsize=10)
                truth.append(t)
                y += 17
        buf = io.BytesIO()
        scan(page, {1: 1.1, 2: -0.8}[n], rng).save(buf, "JPEG", quality=80)
        p = out.new_page(width=W, height=H)
        p.insert_image(p.rect, stream=buf.getvalue())
        (TRUTH / f"ANX-B_p{n}.txt").write_text("\n".join(truth) + "\n", encoding="utf-8")
    save_pdf(out, "ANX-B", "Annex B")


# =============================================================================
# Circulars
# =============================================================================
def pick_pincodes(customers, tickets):
    """Real pincodes. The most active ones, so the rules have tickets to act on."""
    t = tickets.merge(customers[["customer_id", "pincode"]], on="customer_id")
    day = t.opened_at.str[:10]

    def busiest(pool, lo, hi, k):
        counts = collections.Counter(t.pincode[(day >= lo) & (day <= hi) & t.pincode.isin(pool)])
        return sorted(pool, key=lambda p: (-counts[p], p))[:k]

    pins = set(customers.pincode)
    kerala = busiest([p for p in pins if p[:3] in ("682", "695")], *KL_WINDOW, 24)
    overlap = busiest(kerala, "2024-12-01", "2024-12-31", 6)
    chennai = busiest([p for p in pins if p[:3] == "600"], *TN_WINDOW, 18)
    return sorted(kerala), sorted(overlap), sorted(chennai)


def new_docx(title: str, control: list[str]):
    d = docx.Document()
    d.core_properties.created = d.core_properties.modified = FIXED_TIME
    d.add_heading(title, 0)
    for line in control:
        d.add_paragraph(line)
    return d


def add_sections(d, sections) -> None:
    for head, paras in sections:
        d.add_heading(head, 1)
        for p in paras:
            d.add_paragraph(p)


def pincode_image(pins) -> bytes:
    tmp = pymupdf.open()
    rows = [pins[i:i + 6] for i in range(0, len(pins), 6)]
    page = tmp.new_page(width=430, height=30 + 26 * (len(rows) + 1))
    page.insert_text((20, 30), "Pincodes covered by this circular", fontname="hebo", fontsize=12)
    for r, row in enumerate(rows):
        for c, pin in enumerate(row):
            page.insert_text((20 + c * 66, 58 + r * 26), pin, fontname="helv", fontsize=13)
    return page.get_pixmap(dpi=130).tobytes("png")


def build_circulars(kerala, overlap, chennai) -> None:
    d = new_docx("Regional Circular CIR-KL-2024-07: Kerala flood relief",
                 ["Document: CIR-KL-2024-07", "Version: 1.0", "Issued: 29 July 2024", "Region: Kerala"])
    add_sections(d, [("1 Background", ["Flooding in July 2024 delayed service visits and damaged supply lines in parts of Kerala."]),
                     ("2 Relief", ["Halden extends the product warranty by 6 months for customers in the pincodes listed in part 4.",
                                   "The extension is added to the normal expiry date. All exclusions in the policy still apply."]),
                     ("3 Dates", ["This circular applies to tickets opened from 1 August 2024 to 31 December 2024, both dates included."]),
                     ("4 Pincodes", ["The circular applies only to the pincodes below."])])
    d.add_picture(io.BytesIO(pincode_image(kerala)), width=Inches(5.5))  # PLANTED DEFECT: no text, no alt text
    add_sections(d, [("5 How to apply", ["Check the customer's pincode and the date the ticket was opened. Both must match.",
                                         "Quote this circular number in the decision."])])
    d.save(DOCS / "CIR-KL-2024-07.docx")

    d = new_docx("Regional Circular CIR-TN-2025-02: Chennai cyclone relief",
                 ["Document: CIR-TN-2025-02", "Version: 1.0", "Issued: 3 February 2025", "Region: Chennai and areas served from the Chennai parts depot"])
    add_sections(d, [("1 Background", ["The cyclone of late November 2024 closed the Chennai parts depot and delayed repairs in the areas it serves."]),
                     ("2 Relief", ["Halden extends the product warranty by 3 months for customers in the pincodes listed in part 4.",
                                   "The extension is added to the normal expiry date. All exclusions in the policy still apply."]),
                     ("3 Dates", ["This circular applies to tickets opened from 1 December 2024 to 31 March 2025, both dates included."]),
                     ("4 Pincodes", ["Chennai: " + ", ".join(chennai) + ".",
                                     "Kerala areas served from the Chennai parts depot: " + ", ".join(overlap) + "."]),
                     ("5 How to apply", ["Check the customer's pincode and the date the ticket was opened. Both must match.",
                                         "Quote this circular number in the decision."])])
    d.save(DOCS / "CIR-TN-2025-02.docx")


# =============================================================================
# Manuals
# =============================================================================
FAULT_COLS = ["Code", "System", "Symptom", "Likely cause", "Action", "Part"]


def build_manual(name, spec, products) -> None:
    doc = pymupdf.open()
    p1 = doc.new_page(width=W, height=H)
    draw(p1, [("title", f"Halden {spec['name']}"), ("title", "Service Manual"), ("p", f"Document: {name}"), ("p", "Version: 1.0"),
              ("p", "Effective from: 1 January 2023"), ("p", "Applies to: all regions"), ("sec", 1, "Safety and readings"), *C.MANUAL_SAFETY])
    p2 = doc.new_page(width=W, height=H)
    models = products[products.category == spec["category"]]
    draw(p2, [("sec", 2, "Models"), *[("p", f"{r.sku}: {r.name}") for r in models[["sku", "name"]].itertuples(index=False)]])
    p3 = doc.new_page(width=W, height=H)
    y = draw(p3, [("sec", 3, "Fault codes"), ("p", f"These codes apply to {spec['name'].lower()}s only. The same code means a different fault on other products.")])
    xs, rh, rows = [45, 80, 160, 280, 395, 490, 555], 34, spec["rows"]
    top = y

    def cell(x0, x1, y0, y1, text, bold=False):
        p3.draw_rect(pymupdf.Rect(x0, y0, x1, y1), width=0.5)
        lines = wrap(text, x1 - x0 - 8, 9, "hebo" if bold else "helv")
        ty = (y0 + y1) / 2 - (len(lines) - 1) * 5.5 + 3
        for ln in lines:
            p3.insert_text((x0 + 4, ty), ln, fontname="hebo" if bold else "helv", fontsize=9)
            ty += 11

    for j, c in enumerate(FAULT_COLS):
        cell(xs[j], xs[j + 1], top, top + 22, c, bold=True)
    top += 22
    for j in range(6):
        i = 0
        while i < len(rows):
            k = i + 1  # PLANTED DEFECT: one merged cell for a run of equal systems / shared actions
            while k < len(rows) and ((j == 1 and rows[k][1] == rows[i][1]) or (j == 4 and rows[k][4] is None)):
                k += 1
            cell(xs[j], xs[j + 1], top + i * rh, top + k * rh, rows[i][j])
            i = k
    p4 = doc.new_page(width=W, height=H)
    draw(p4, [("sec", 4, "Closing the job"), *C.MANUAL_AFTER])
    save_pdf(doc, name, f"{spec['name']} service manual")


# =============================================================================
# Goodwill log, email, FAQ
# =============================================================================
APPROVERS = {
    "Raghav Menon": ["Raghav Menon", "R. Menon", "raghav menon", "Menon R", "Raghav M."],
    "Lakshmi Iyer": ["Lakshmi Iyer", "L Iyer", "Laxmi Iyer", "Lakshmi  Iyer", "LAKSHMI IYER"],
    "Harpreet Gill": ["Harpreet Gill", "H. Gill", "Harprit Gill", "Gill (RSM North)"],
    "Debashis Paul": ["Debashis Paul", "D Paul", "Debasish Paul", "debashis.paul"],
    "Nilesh Patil": ["Nilesh Patil", "N. Patil", "Nilesh P", "Patil, Nilesh"],
}
REASONS = ["warranty {d} din pehle khatam hua, old customer, approved", "out by {d} days only, cust very upset, one time ok",
           "repeat visit {n} baar, part delay our side", "Goodwill - social media complaint, pls close fast",
           "loyal cust, {n} Halden products at home", "delay in part aane mein, warranty expired meanwhile",
           "senior citizen, RSM ne phone pe bola ok", "as discussed", "50% part cost only, visit charge cust dega",
           "dealer ne galat warranty bataya tha", "voltage issue but cust had stabilizer, old policy so not covered", "ok"]


def build_goodwill(tickets, regs, products) -> list[dict]:
    rng = random.Random(SEED)
    t = tickets.merge(regs[["registration_id", "sku", "purchase_date"]], on="registration_id").merge(products, on="sku")
    end = [d + pd.DateOffset(months=int(m)) for d, m in zip(parse_dates(t.purchase_date), t.warranty_months)]
    opened = pd.to_datetime(t.opened_at)
    late = (opened.dt.normalize() - pd.Series(end)).dt.days
    pool = t[(late > 0) & (late <= 120) & (t.opened_at >= "2023")].assign(late=late)
    pool = pool.sample(120, random_state=SEED).sort_values("opened_at")
    rows = []
    for i, r in enumerate(pool.itertuples(), 1):
        true = rng.choice(list(APPROVERS))
        amount = rng.choice([450, 850, 1200, 1450, 2300, 3800, 4600])
        if true == "Raghav Menon" and rng.random() < 0.5:
            amount = rng.choice([5600, 7200, 8900])
        rows.append({"Exception No": f"GW-{i:03d}", "Date": str(pd.Timestamp(r.opened_at).date()), "Ticket": r.ticket_id, "SKU": r.sku,
                     "Amount (Rs)": amount, "Reason": rng.choice([x for x in REASONS if "old policy" not in x or r.opened_at < "2025-04-01"]).format(d=r.late, n=rng.randint(2, 5)),
                     "Approved By": rng.choice(APPROVERS[true])})
    pd.DataFrame(rows).to_excel(DOCS / "GW-EXC.xlsx", index=False, sheet_name="Goodwill")
    return rows


def parse_dates(s: pd.Series) -> pd.Series:
    out = pd.to_datetime(s, format="%d/%m/%Y", errors="coerce")
    for fmt in ("%Y-%m-%d", "%d-%b-%y"):
        out = out.fillna(pd.to_datetime(s, format=fmt, errors="coerce"))
    assert out.notna().all()
    return out


def build_email() -> None:
    """PLANTED DEFECT: every reply quotes the whole thread, so the first message is quoted 5 times."""
    parts, history = [], []
    for i, (name, role, addr, when, sents) in enumerate(C.EMAILS):
        body = [*sents, "", "-- ", name, f"{role}, Halden Appliances", addr]
        quoted = [f"On {C.EMAILS[i-1][3]}, {C.EMAILS[i-1][0]} wrote:"] + [f"> {ln}" if not ln.startswith(">") else f">{ln}" for ln in history] if i else []
        parts.append("\n".join([f"From: {name} <{addr}>", f"Date: {when}", f"Subject: {'Re: ' if i else ''}AMC customers and clause 7.3", "", *body, "", *quoted]))
        history = body + ([""] + quoted if quoted else [])
    (DOCS / "EML-AMC.txt").write_text("\n\n======== NEXT MESSAGE ========\n\n".join(parts) + "\n", encoding="utf-8")


def build_faq() -> None:
    lines = ["# Call-centre FAQ", "", "Document: FAQ-CC", "Version: 1.0", "Last updated: 10 March 2024", ""]
    for q, a in C.FAQ:
        lines += [f"## {q}", "", a, ""]
    (DOCS / "FAQ-CC.md").write_text("\n".join(lines), encoding="utf-8")


def expected_sections(pages) -> list[str]:
    out, sec, front = [], None, False
    for page in pages:
        for it in page:
            if it[0] == "sec":
                sec = f"{it[1]} {it[2]}"
            elif it[0] == "cl":
                out.append(f"{sec} > {it[1]} {it[2]}")
            elif it[0] == "sch":
                out.append(f"Schedule {it[1]} {it[2]}")
            elif not out and not front:
                out.append("Front matter")
                front = True
    return out


def main() -> None:
    DOCS.mkdir(parents=True, exist_ok=True)
    TRUTH.mkdir(exist_ok=True)
    read = lambda n: pd.read_csv(RAW / f"{n}.csv", dtype=str, keep_default_na=False)
    products, customers, tickets, regs = map(read, ("products", "customers", "service_tickets", "warranty_registrations"))
    assert len(C.POL32_PAGES) == 18 and len(C.POL40_PAGES) == 22

    build_policy("POL-3.2", "Warranty Policy v3.2", C.POL32_PAGES, two_col_page=6)
    build_policy("POL-4.0", "Warranty Policy v4.0", C.POL40_PAGES, header=True)
    rows = annex_rows(products)
    build_annex(rows)
    kerala, overlap, chennai = pick_pincodes(customers, tickets)
    build_circulars(kerala, overlap, chennai)
    for name, spec in C.MANUALS.items():
        build_manual(name, spec, products)
    goodwill = build_goodwill(tickets, regs, products)
    build_email()
    build_faq()

    truth = {
        "sections": {"POL-3.2": expected_sections(C.POL32_PAGES), "POL-4.0": expected_sections(C.POL40_PAGES)},
        "annex_columns": ANX_COLS, "annex_rows": rows,
        "kerala_pincodes": kerala, "overlap_pincodes": overlap, "chennai_pincodes": chennai,
        "fault_rows": {k: [list(r) for r in v["rows"]] for k, v in C.MANUALS.items()},
        "email_unique_sentences": [s for e in C.EMAILS for s in e[4]],
        "goodwill_rows": len(goodwill), "faq_questions": [q for q, _ in C.FAQ],
    }
    (TRUTH / "expected.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    write_answer_key(HERE / "ANSWER_KEY.md", truth, goodwill, APPROVERS, customers, tickets,
                     regs.assign(purchase=parse_dates(regs.purchase_date)), products, HERE.parents[1] / "discovery")
    print(f"Wrote {len(list(DOCS.iterdir()))} documents to {DOCS}")


if __name__ == "__main__":
    main()
