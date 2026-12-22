"""Day 14.6 - how often do I agree with myself? The label-noise ceiling.

Run from the repo root once both sheets are filled:  uv run python discovery/agreement.py
Prints agreement %, Cohen's kappa and the disagreements, and appends them to DATA_AUDIT.md.
"""

from __future__ import annotations

import csv
import math
import sys
from collections import Counter
from datetime import date

from common import AGREEMENT_MARKER, AUDIT_MD, LABELS, ROUND1, ROUND2


def load(path) -> dict[str, dict]:
    if not path.exists():
        sys.exit(f"STOP: {path.name} not found. Run make_label_sheets.py first.")
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out, problems = {}, []
    for r in rows:
        tid = r["ticket_id"].strip()
        label = (r["coverage_decision"] or "").strip().lower()
        if tid in out:
            problems.append(f"{tid}: appears twice")
        if label not in LABELS:
            problems.append(f"{tid}: " + (f"unknown label '{label}'" if label else "blank"))
        out[tid] = {**r, "label": label, "reason": (r["reason"] or "").strip()}
    if problems:
        sys.exit(f"STOP: {path.name} is not ready ({len(problems)} problems). Allowed labels: "
                 f"{', '.join(LABELS)}\n  " + "\n  ".join(problems))
    return out


def cohen_kappa(a: list[str], b: list[str]) -> float | None:
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb[k] for k in ca) / n**2
    return None if expected == 1 else (observed - expected) / (1 - expected)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p, d = k / n, 1 + z**2 / n
    mid, half = (p + z**2 / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / d
    return mid - half, mid + half


def cell(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def main() -> None:
    r1, r2 = load(ROUND1), load(ROUND2)
    if set(r1) != set(r2):
        sys.exit(f"STOP: the sheets hold different tickets: {sorted(set(r1) ^ set(r2))}")
    if not AUDIT_MD.exists() or AGREEMENT_MARKER not in AUDIT_MD.read_text(encoding="utf-8"):
        sys.exit("STOP: DATA_AUDIT.md is missing. Run data_audit.py first.")

    ids = sorted(r1)
    a, b = [r1[i]["label"] for i in ids], [r2[i]["label"] for i in ids]
    n, same = len(ids), sum(x == y for x, y in zip(a, b))
    lo, hi = wilson(same, n)
    kappa = cohen_kappa(a, b)
    k_text = "undefined (every ticket got the same label)" if kappa is None else f"{kappa:.2f}"
    c1, c2 = Counter(a), Counter(b)

    L = [f"## Self-agreement ({date.today().isoformat()})", "",
         f"- **Agreement: {100 * same / n:.1f}%** ({same} of {n}). With only {n} tickets, the true "
         f"rate could plausibly be {100 * lo:.0f}-{100 * hi:.0f}%.",
         f"- **Cohen's kappa: {k_text}** (agreement beyond chance; 1 is perfect, 0 is chance).",
         "- A model scored against these labels cannot meaningfully beat this agreement rate.", "",
         "| Label | Round 1 | Round 2 |", "|---|---|---|"]
    L += [f"| {k} | {c1[k]} | {c2[k]} |" for k in LABELS]
    diff = [i for i in ids if r1[i]["label"] != r2[i]["label"]]
    L += ["", f"### Disagreements ({len(diff)})", ""]
    if diff:
        L += ["| Ticket | In warranty | Notes | Round 1 | Round 1 reason | Round 2 | Round 2 reason |",
              "|---|---|---|---|---|---|---|"]
        L += ["| " + " | ".join(cell(x) for x in (
            i, r1[i]["in_warranty"], r1[i]["tech_notes"], r1[i]["label"], r1[i]["reason"],
            r2[i]["label"], r2[i]["reason"])) + " |" for i in diff]
    else:
        L.append("None.")
    block = "\n".join(L)
    print(block)

    text = AUDIT_MD.read_text(encoding="utf-8")
    if block in text:
        print("\nDATA_AUDIT.md already has this exact result; not added again.")
    else:
        AUDIT_MD.write_text(text.rstrip("\n") + "\n\n" + block + "\n", encoding="utf-8")
        print("\nAppended to DATA_AUDIT.md")


if __name__ == "__main__":
    main()
