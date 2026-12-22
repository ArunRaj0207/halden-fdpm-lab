"""Day 14.5 - ML fluency baseline: predict a repeat visit (reopen within 30 days of first fix).

Run from the repo root:  uv run python fluency/repeat_visit_baseline.py
Writes fluency/pr_curve.png, fluency/threshold_cost.png and fluency/RESULTS.md.
Every number in RESULTS.md comes from this run; nothing is typed by hand.
"""

from __future__ import annotations

import re
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, average_precision_score,
                             precision_recall_curve, roc_auc_score)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

# ---------------------------------------------------------------- assumptions
COST_MISSED_REPEAT = 400   # ₹ per repeat visit we failed to flag (Arun's assumption)
COST_FALSE_ALARM = 25      # ₹ per ticket flagged that did not repeat (Arun's assumption)
REOPEN_WINDOW_DAYS = 30
CENSOR_CUTOFF = "2026-11-01"   # data ends 2026-11-30: later first fixes haven't had 30 days
TRAIN_SHARE = 0.80             # earliest 80% of tickets by opened_at train, latest 20% test
SEED = 42
THRESHOLDS = np.round(np.arange(0.0, 1.0001, 0.01), 2)

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "week02-data" / "halden.duckdb"
OUT = ROOT / "fluency"
CAT_COLS = ["issue_category", "sku_category", "priority"]

# Chart colours: categorical slots 1-2 of the dataviz reference palette (validated, light mode).
BLUE, ORANGE, INK, INK2, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"

R: dict = {}  # every reported number, used to write RESULTS.md


def section(title: str) -> None:
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")


# ================================================================ 1. label
section("1. Label: reopened within 30 days of first fix")
con = duckdb.connect(str(DB), read_only=True)

# Same anchor and failure rule as week02-data/marts/02_first_time_fix.sql (headline):
# first fix = first 'resolved' OR 'closed' event; fail = any 'reopened' within 30 days after it.
LABEL_SQL = f"""
WITH tk AS (
    SELECT t.ticket_id, t.status, t.opened_at, t.priority, t.issue_category, t.tech_notes,
           coalesce(p.category, 'unknown') AS sku_category
    FROM cln_service_tickets t
    LEFT JOIN cln_warranty_registrations w USING (registration_id)
    LEFT JOIN cln_products p USING (sku)
    WHERE t.close_reason IS NULL AND NOT t.closed_before_opened      -- common exclusions
),
ev AS (SELECT e.* FROM cln_ticket_events e JOIN tk USING (ticket_id)),
fix AS (
    SELECT ticket_id,
           min(CASE WHEN to_status IN ('resolved', 'closed') THEN ts END) AS first_fix_ts,
           bool_or(to_status = 'resolved')                               AS has_signoff,
           count(*)                                                      AS n_events
    FROM ev GROUP BY ticket_id
),
lab AS (
    SELECT f.ticket_id,
           coalesce(bool_or(e.to_status = 'reopened' AND e.ts > f.first_fix_ts
                            AND e.ts <= f.first_fix_ts + INTERVAL {REOPEN_WINDOW_DAYS} DAY), false) AS reopened_30d
    FROM fix f JOIN ev e USING (ticket_id) GROUP BY f.ticket_id
)
SELECT tk.*, fix.first_fix_ts, fix.has_signoff, fix.n_events, lab.reopened_30d
FROM tk JOIN fix USING (ticket_id) JOIN lab USING (ticket_id)
WHERE fix.first_fix_ts < TIMESTAMP '{CENSOR_CUTOFF}'                 -- 30-day window has passed
"""
allfix = con.sql(LABEL_SQL).df()

# Day 9 SQL population (check): no status-skipped exclusion.
d9_n = len(allfix)
d9_rate = 100 * (1 - allfix.reopened_30d.mean())
mart = con.sql("SELECT n_headline, ftf_headline_pct FROM mart_first_time_fix "
               "WHERE distributor_id = 'ALL'").fetchall()[0]
print(f"Day 9 SQL population : {d9_n:,} tickets, first-time fix {d9_rate:.2f}%  "
      f"(mart_first_time_fix says {mart[0]:,} / {mart[1]:.2f}%)")
assert d9_n == mart[0] and round(d9_rate, 2) == mart[1], "Day 9 reproduction failed - stop"

# KPI 2 as amended: status-skipped tickets (no 'resolved' sign-off event) are excluded,
# every other ticket with a sign-off counts whatever its current status.
skipped = allfix[~allfix.has_signoff]
df = allfix[allfix.has_signoff].copy()
not_closed = int((df.status != "closed").sum())
print(f"Status-skipped removed: {len(skipped):,} (first-time fix among them "
      f"{100 * (1 - skipped.reopened_30d.mean()):.2f}%: they can never fail)")
print(f"Label population     : {len(df):,} tickets ({not_closed} not currently closed, kept)")
base_rate = df.reopened_30d.mean()
print(f"First-time fix       : {100 * (1 - base_rate):.2f}%")
print(f"BASE RATE (reopened within 30 days): {100 * base_rate:.2f}%  "
      f"({int(df.reopened_30d.sum()):,} of {len(df):,})")
R.update(d9_n=d9_n, d9_rate=d9_rate, n_skipped=len(skipped), n=len(df),
         n_not_closed=not_closed, n_pos=int(df.reopened_30d.sum()),
         ftf=100 * (1 - base_rate), base_rate=100 * base_rate)

# ================================================================ 2./3. features, split, models
section("2-3. Features, time-based split, logistic regression")
df["tech_notes"] = df.tech_notes.fillna("")
df = df.sort_values(["opened_at", "ticket_id"]).reset_index(drop=True)
cut = int(len(df) * TRAIN_SHARE)
train, test = df.iloc[:cut], df.iloc[cut:]
y_tr, y_te = train.reopened_30d.astype(int).values, test.reopened_30d.astype(int).values
print(f"Train: {len(train):,} tickets opened {train.opened_at.min():%Y-%m-%d} .. "
      f"{train.opened_at.max():%Y-%m-%d}  (base rate {100 * y_tr.mean():.2f}%)")
print(f"Test : {len(test):,} tickets opened {test.opened_at.min():%Y-%m-%d} .. "
      f"{test.opened_at.max():%Y-%m-%d}  (base rate {100 * y_te.mean():.2f}%)")
R.update(n_train=len(train), n_test=len(test), test_base=100 * y_te.mean(),
         train_base=100 * y_tr.mean(),
         train_span=f"{train.opened_at.min():%Y-%m-%d} to {train.opened_at.max():%Y-%m-%d}",
         test_span=f"{test.opened_at.min():%Y-%m-%d} to {test.opened_at.max():%Y-%m-%d}")
for c in CAT_COLS:
    print(f"  {c}: {df[c].nunique()} values")


def onehot() -> OneHotEncoder:
    return OneHotEncoder(handle_unknown="ignore")


def lr() -> LogisticRegression:
    return LogisticRegression(max_iter=5000)


VARIANTS = {
    "A: known at opening": ColumnTransformer([("cat", onehot(), CAT_COLS)]),
    "B: A + tech_notes TF-IDF (post-open information)": ColumnTransformer([
        ("cat", onehot(), CAT_COLS),
        ("txt", TfidfVectorizer(ngram_range=(1, 2), min_df=5, sublinear_tf=True), "tech_notes"),
    ]),
}

always_no = accuracy_score(y_te, np.zeros_like(y_te))
print(f"\nAccuracy of always predicting 'no reopen': {100 * always_no:.2f}%")
R["acc_always_no"] = 100 * always_no

models, probs = {}, {}
for name, prep in VARIANTS.items():
    m = Pipeline([("prep", prep), ("lr", lr())]).fit(train, y_tr)
    p = m.predict_proba(test)[:, 1]
    models[name], probs[name] = m, p
    acc = accuracy_score(y_te, (p >= 0.5).astype(int))
    roc, pr = roc_auc_score(y_te, p), average_precision_score(y_te, p)
    print(f"\n[{name}]\n  model accuracy @0.5 : {100 * acc:.2f}%  "
          f"(flags {(p >= 0.5).sum()} of {len(p)} tickets)\n"
          f"  ROC AUC             : {roc:.4f}   (0.5 = guessing)\n"
          f"  PR AUC (avg prec.)  : {pr:.3f}   (guessing = base rate {y_te.mean():.3f})\n"
          f"  max predicted prob  : {p.max():.3f}")
    R[name] = dict(acc=100 * acc, flagged05=int((p >= 0.5).sum()), roc=roc, pr=pr, pmax=p.max())

# What variant B learned from the notes (shows why it's post-open information).
b = models[list(VARIANTS)[1]]
names = b.named_steps["prep"].get_feature_names_out()
coef = b.named_steps["lr"].coef_[0]
txt = [(n.removeprefix("txt__"), c) for n, c in zip(names, coef) if n.startswith("txt__")]
top_b = sorted(txt, key=lambda t: -t[1])[:8]
print("\n  Variant B's strongest 'reopen' words:", ", ".join(f"'{w}' {c:+.2f}" for w, c in top_b))
R["top_b"] = top_b

# ================================================================ 4. precision / recall curve
section("4. Precision and recall across thresholds -> fluency/pr_curve.png")
fig, ax = plt.subplots(figsize=(7.5, 5), dpi=150)
for (name, p), col in zip(probs.items(), [BLUE, ORANGE]):
    prec, rec, _ = precision_recall_curve(y_te, p)
    ax.plot(rec, prec, color=col, lw=2, label=f"{name}  (PR AUC {average_precision_score(y_te, p):.3f})")
ax.axhline(y_te.mean(), color=INK2, lw=1.2, ls="--")
ax.text(0.99, y_te.mean() + 0.012, f"guessing: base rate {100 * y_te.mean():.1f}%",
        color=INK2, ha="right", va="bottom", fontsize=9)
ax.set(xlim=(0, 1), ylim=(0, 1), xlabel="Recall (share of real repeat visits flagged)",
       ylabel="Precision (share of flags that were real)")
ax.set_title("Repeat-visit model: precision vs recall on the later 20% of tickets",
             loc="left", fontsize=11, color=INK)
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
ax.grid(color=GRID, lw=0.8)
ax.legend(frameon=False, fontsize=8.5, loc="upper right")
fig.tight_layout()
fig.savefig(OUT / "pr_curve.png")
plt.close(fig)
for name, p in probs.items():
    print(f"[{name}]")
    print("  threshold  flagged  precision  recall")
    for t in (0.04, 0.06, 0.08, 0.10, 0.15, 0.20, 0.30, 0.50):
        f = p >= t
        tp = int((f & (y_te == 1)).sum())
        print(f"  {t:9.2f}  {f.sum():7d}  {tp / f.sum() if f.sum() else float('nan'):9.3f}  "
              f"{tp / y_te.sum():6.3f}")

# ================================================================ 5. cost per ticket
section(f"5. Expected cost per ticket (missed repeat ₹{COST_MISSED_REPEAT}, "
        f"false alarm ₹{COST_FALSE_ALARM}) -> fluency/threshold_cost.png")


def cost_curve(p: np.ndarray) -> pd.DataFrame:
    rows = []
    for t in THRESHOLDS:
        f = p >= t
        fn, fp = int((~f & (y_te == 1)).sum()), int((f & (y_te == 0)).sum())
        rows.append(dict(threshold=t, cost=(fn * COST_MISSED_REPEAT + fp * COST_FALSE_ALARM) / len(y_te),
                         acc=float((f.astype(int) == y_te).mean()), flagged=int(f.sum()), fn=fn, fp=fp))
    return pd.DataFrame(rows)


cost_nobody = y_te.mean() * COST_MISSED_REPEAT
cost_everyone = (1 - y_te.mean()) * COST_FALSE_ALARM
breakeven = COST_FALSE_ALARM / (COST_FALSE_ALARM + COST_MISSED_REPEAT)
print(f"Flag nobody  : ₹{cost_nobody:.2f} per ticket")
print(f"Flag everyone: ₹{cost_everyone:.2f} per ticket")
print(f"Break-even probability 25/(25+400) = {breakeven:.3f}: flag a ticket if P(reopen) > this")
R.update(cost_nobody=cost_nobody, cost_everyone=cost_everyone, breakeven=breakeven)

curves = {}
for name, p in probs.items():
    cc = cost_curve(p)
    curves[name] = cc
    best = cc.loc[cc.cost.idxmin()].to_dict()
    acc_best = cc.loc[cc.acc.idxmax()].to_dict()
    for d in (best, acc_best):
        for k in ("flagged", "fn", "fp"):
            d[k] = int(d[k])
    best, acc_best = pd.Series(best, dtype=object), pd.Series(acc_best, dtype=object)
    print(f"\n[{name}]\n  cost-minimising threshold    : {best.threshold:.2f} -> ₹{best.cost:.2f}/ticket, "
          f"flags {best.flagged} ({100 * best.flagged / len(y_te):.1f}%), misses {best.fn}, "
          f"false alarms {best.fp}, accuracy {100 * best.acc:.2f}%\n"
          f"  accuracy-maximising threshold: {acc_best.threshold:.2f} -> accuracy "
          f"{100 * acc_best.acc:.2f}%, ₹{acc_best.cost:.2f}/ticket, flags {acc_best.flagged}")
    R[name].update(best_t=best.threshold, best_cost=best.cost, best_flag=int(best.flagged),
                   best_fn=int(best.fn), best_fp=int(best.fp), best_acc=100 * best.acc,
                   acc_t=acc_best.threshold, acc_max=100 * acc_best.acc, acc_cost=acc_best.cost,
                   acc_flag=int(acc_best.flagged))

fig, ax = plt.subplots(figsize=(7.5, 5), dpi=150)
for (name, cc), col in zip(curves.items(), [BLUE, ORANGE]):
    ax.plot(cc.threshold, cc.cost, color=col, lw=2, label=name)
    b_ = cc.loc[cc.cost.idxmin()]
    ax.plot(b_.threshold, b_.cost, "o", ms=8, color=col, mec="white", mew=2)
    ax.annotate(f"₹{b_.cost:.2f} at {b_.threshold:.2f}", (b_.threshold, b_.cost),
                xytext=(10, -14), textcoords="offset points", fontsize=8.5, color=INK)
ax.axhline(cost_nobody, color=INK2, lw=1.2, ls="--")
ax.text(0.3, cost_nobody + 0.4, f"flag nobody ₹{cost_nobody:.2f}", ha="right", fontsize=8.5, color=INK2)
ax.axhline(cost_everyone, color=INK2, lw=1.2, ls=":")
ax.text(0.3, cost_everyone + 0.4, f"flag everyone ₹{cost_everyone:.2f}", ha="right", fontsize=8.5, color=INK2)
ax.set(xlim=(0, 0.3), ylim=(0, None), xlabel="Threshold (flag the ticket if P(reopen) ≥ threshold; flat above 0.3)",
       ylabel="Expected cost per ticket (₹)")
ax.set_title(f"Cost per ticket by threshold (missed repeat ₹{COST_MISSED_REPEAT}, "
             f"false alarm ₹{COST_FALSE_ALARM})", loc="left", fontsize=11, color=INK)
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
ax.grid(color=GRID, lw=0.8)
ax.legend(frameon=False, fontsize=8.5, loc="lower right")
fig.tight_layout()
fig.savefig(OUT / "threshold_cost.png")
plt.close(fig)

# ================================================================ 6. planted leak
section("6. Planted leak: total event count of the ticket")
# Standardise every column so coefficient sizes compare fairly (one-hots included).
dense = FunctionTransformer(lambda X: X.toarray() if hasattr(X, "toarray") else X)


def scaled(cols_num: list[str]) -> Pipeline:
    parts = [("cat", onehot(), CAT_COLS)] + ([("num", "passthrough", cols_num)] if cols_num else [])
    return Pipeline([("ct", ColumnTransformer(parts)), ("dense", dense),
                     ("sc", StandardScaler()), ("lr", lr())])


leak_rows = {}
for label, cols in [("A (clean)", []), ("A + n_events (LEAK)", ["n_events"])]:
    m = scaled(cols).fit(train, y_tr)
    p = m.predict_proba(test)[:, 1]
    cc = cost_curve(p)
    leak_rows[label] = dict(roc=roc_auc_score(y_te, p), pr=average_precision_score(y_te, p),
                            cost=cc.cost.min(), t=cc.loc[cc.cost.idxmin()].threshold,
                            acc=accuracy_score(y_te, (p >= 0.5).astype(int)))
    if cols:
        leak_model = m
for label, v in leak_rows.items():
    print(f"  {label:22s} ROC AUC {v['roc']:.3f}  PR AUC {v['pr']:.3f}  "
          f"accuracy@0.5 {100 * v['acc']:.2f}%  min cost ₹{v['cost']:.2f} (t={v['t']:.2f})")
fn_ = leak_model.named_steps["ct"].get_feature_names_out()
cf = leak_model.named_steps["lr"].coef_[0]
top10 = sorted(zip(fn_, cf), key=lambda t: -abs(t[1]))[:10]
print("\n  Top 10 coefficients by size (standardised features):")
for n_, c_ in top10:
    print(f"    {c_:+.3f}  {n_.replace('cat__', '').replace('num__', '')}")
ev_means = df.groupby("reopened_30d").n_events.mean()
print(f"\n  Why it leaks: mean events per ticket {ev_means[False]:.1f} (not reopened) vs "
      f"{ev_means[True]:.1f} (reopened). A reopen *creates* events, and the count is "
      f"taken at the data cut-off, after the outcome.")
print("  -> n_events removed. Every other number in this run uses the clean features.")
R.update(leak=leak_rows, top10=top10, ev_no=ev_means[False], ev_yes=ev_means[True])

# ================================================================ 7. tokens
section("7. Tokens: English-only vs code-switched technician notes")
# A note is code-switched if it contains any of these romanised words (whole word, any case).
# Words chosen because they never occur as English words in these notes.
HINDI = ["hai", "nahi", "raha", "rahi", "kiya", "diya", "bola", "ko", "se", "pe", "ka", "ke", "ki",
         "mein", "tha", "hua", "ho", "kal", "kam", "kar", "bahut", "hota", "aaya", "naya", "manga",
         "mila", "baar", "paani", "gaya", "theek", "wala", "bhi", "khud", "aane", "lagenge", "dobara",
         "samjhaya", "chuka", "karna", "galat", "mistri", "kharab", "subah", "pahuncha", "bata",
         "utha", "aa"]
TAMIL = ["illa", "romba", "sari", "enna", "vandhu", "panna", "aachu", "irukku", "konjam", "thanni"]
CS_RE = re.compile(r"\b(" + "|".join(HINDI + TAMIL) + r")\b", re.IGNORECASE)
PHONE_RE = re.compile(r"\d[\d\s-]{6,}\d")   # notes with phone numbers are left out of the sample


def mask(s: str) -> str:
    return PHONE_RE.sub("[number]", s)


notes = [r[0] for r in con.sql("SELECT tech_notes FROM cln_service_tickets "
                               "WHERE tech_notes IS NOT NULL ORDER BY ticket_id").fetchall()]
clean_notes = [s for s in notes if not PHONE_RE.search(s)]
cs = [s for s in clean_notes if CS_RE.search(s)]
en = [s for s in clean_notes if not CS_RE.search(s)]
hits = pd.Series([w.lower() for s in cs for w in CS_RE.findall(s)]).value_counts()
tamil_hits = int(hits.reindex(TAMIL).fillna(0).sum())
print(f"Notes: {len(notes):,}; without phone numbers {len(clean_notes):,}; "
      f"code-switched {len(cs):,}; English-only {len(en):,}")
print(f"Tamil words matched: {tamil_hits} (the synthetic notes contain none)")
print("Most-matched words:", ", ".join(f"{w} {n}" for w, n in hits.head(12).items()))

# Sample code-switched notes only from the length range English notes cover, so a close match exists.
lo, hi = min(map(len, en)), max(map(len, en))
cs_in_range = [s for s in cs if lo <= len(s) <= hi]
print(f"English-only notes are {lo}-{hi} chars; {len(cs_in_range):,} code-switched notes fall in that range")
rng = np.random.default_rng(SEED)
cs_sample = [cs_in_range[i] for i in rng.choice(len(cs_in_range), size=min(100, len(cs_in_range)), replace=False)]
en_pool = sorted(range(len(en)), key=lambda i: len(en[i]))
used: set[int] = set()
en_sample = []
for s in cs_sample:   # nearest unused English note by character length
    j = min((i for i in en_pool if i not in used), key=lambda i: abs(len(en[i]) - len(s)))
    used.add(j)
    en_sample.append(en[j])
L_cs, L_en = np.mean([len(s) for s in cs_sample]), np.mean([len(s) for s in en_sample])
print(f"Sample: {len(cs_sample)} code-switched (mean {L_cs:.1f} chars) vs "
      f"{len(en_sample)} English-only (mean {L_en:.1f} chars; {len(set(en_sample))} distinct texts)")
print("Examples (code-switched | matched English):")
for a, b_ in list(zip(cs_sample, en_sample))[:4]:
    print(f"  {mask(a)!r}\n    | {mask(b_)!r}")
R.update(n_notes=len(notes), n_clean=len(clean_notes), n_cs=len(cs), n_en=len(en),
         tamil_hits=tamil_hits, top_hits=hits.head(12), L_cs=L_cs, L_en=L_en,
         n_sample=len(cs_sample), en_lo=lo, en_hi=hi, n_cs_range=len(cs_in_range), en_distinct=len(set(en_sample)),
         examples=list(zip(cs_sample, en_sample))[:3])

tok = {}
try:
    import tiktoken
    for enc_name in ("cl100k_base", "o200k_base"):
        enc = tiktoken.get_encoding(enc_name)
        t_cs = np.mean([len(enc.encode(s)) for s in cs_sample])
        t_en = np.mean([len(enc.encode(s)) for s in en_sample])
        tok[enc_name] = dict(cs=t_cs, en=t_en, ratio=t_cs / t_en,
                             cs_pc=t_cs / L_cs, en_pc=t_en / L_en)
        print(f"  {enc_name:12s} tokens/note: code-switched {t_cs:.1f}, English {t_en:.1f}, "
              f"ratio {t_cs / t_en:.2f}x | tokens/char {t_cs / L_cs:.3f} vs {t_en / L_en:.3f}")
except Exception as e:   # tiktoken downloads its encodings on first use
    print(f"  TOKEN COUNTS NOT RUN: tiktoken could not load its encodings ({type(e).__name__}). "
          "Run on a machine that can reach openaipublic.blob.core.windows.net.")
R["tok"] = tok

# ================================================================ 8. RESULTS.md
A_, B_ = list(VARIANTS)
a, bb = R[A_], R[B_]
f2 = lambda x: f"{x:.2f}"
lines = [
    "# Day 14.5: ML fluency baseline (repeat visits)",
    "",
    "Generated by `fluency/repeat_visit_baseline.py` from `week02-data/halden.duckdb` "
    "(synthetic data, cut-off 2026-11-30). Every number below comes from that run.",
    "",
    "## 1. Label",
    "",
    f"A ticket is a **repeat visit** if a `reopened` event follows its first fix (first `resolved` or "
    f"`closed` event) within {REOPEN_WINDOW_DAYS} days, the same rule as Day 9's `02_first_time_fix.sql`.",
    "",
    "| Population | Tickets | First-time fix |",
    "| --- | --- | --- |",
    f"| Day 9 SQL (cancels and closed-before-opened excluded) | {R['d9_n']:,} | {R['d9_rate']:.2f}% |",
    f"| **KPI 2 as amended: also excludes status-skipped tickets** | **{R['n']:,}** | **{R['ftf']:.2f}%** |",
    "",
    f"- The Day 9 figure reproduces exactly (matches `mart_first_time_fix`).",
    f"- {R['n_skipped']:,} status-skipped tickets (closed with no `resolved` sign-off) removed; "
    f"they can never fail, so they flattered the rate.",
    f"- {R['n_not_closed']} tickets with a sign-off but not currently closed are **kept** "
    "(KPI 2 now says \"tickets with a sign-off, whatever their current status\"). Dropping them would "
    "drop tickets still open because they were reopened.",
    f"- Censored: first fix on or after {CENSOR_CUTOFF} excluded.",
    f"- **Base rate: {R['base_rate']:.2f}%** reopened within 30 days ({R['n_pos']:,} of {R['n']:,}).",
    "",
    "## 2-3. Model",
    "",
    "Logistic regression (scikit-learn defaults, `max_iter=5000`). Time-based split: tickets sorted by "
    f"`opened_at`; the earliest {int(TRAIN_SHARE * 100)}% train ({R['n_train']:,}, {R['train_span']}, base rate "
    f"{R['train_base']:.2f}%), the latest {100 - int(TRAIN_SHARE * 100)}% test ({R['n_test']:,}, {R['test_span']}, "
    f"base rate {R['test_base']:.2f}%).",
    "",
    "- **Variant A, known at opening:** `issue_category`, SKU category (via the warranty registration; "
    "`unknown` when missing), `priority`, one-hot.",
    "- **Variant B, post-open information:** A + TF-IDF of `tech_notes` (word 1-2 grams, min_df 5). "
    "Our data only has the final note, written after the visit, which a real system would not have "
    "at opening. B is an upper bound on what notes could add, not a deployable model.",
    "",
    "| Test set | Accuracy | ROC AUC | PR AUC |",
    "| --- | --- | --- | --- |",
    f"| Always predict \"no reopen\" | {R['acc_always_no']:.2f}% | 0.500 | {R['test_base'] / 100:.3f} (= base rate) |",
    f"| A: known at opening | {a['acc']:.2f}% (flags {a['flagged05']}) | {a['roc']:.3f} | {a['pr']:.3f} |",
    f"| B: + notes (post-open) | {bb['acc']:.2f}% (flags {bb['flagged05']}) | {bb['roc']:.3f} | {bb['pr']:.3f} |",
    "",
    "Accuracy is at threshold 0.5. B's strongest reopen words: "
    + ", ".join(f"`{w}`" for w, _ in R["top_b"]) + ".",
    "",
    "## 4. Precision and recall",
    "",
    "![Precision vs recall](pr_curve.png)",
    "",
    "## 5. Cost",
    "",
    f"Assumptions (Arun's, constants at the top of the script): missed repeat visit ₹{COST_MISSED_REPEAT}, "
    f"false alarm ₹{COST_FALSE_ALARM}. Cost per test ticket = (misses × {COST_MISSED_REPEAT} + false alarms × "
    f"{COST_FALSE_ALARM}) / {R['n_test']:,}. Break-even probability {COST_FALSE_ALARM}/{COST_FALSE_ALARM + COST_MISSED_REPEAT} "
    f"= {R['breakeven']:.3f}.",
    "",
    "| Policy | Threshold | ₹ per ticket | Flagged | Accuracy |",
    "| --- | --- | --- | --- | --- |",
    f"| Flag nobody | - | {f2(R['cost_nobody'])} | 0 | {R['acc_always_no']:.2f}% |",
    f"| Flag everyone | - | {f2(R['cost_everyone'])} | {R['n_test']:,} | {100 - R['acc_always_no']:.2f}% |",
    f"| A, cost-minimising | {a['best_t']:.2f} | {f2(a['best_cost'])} | {a['best_flag']} | {a['best_acc']:.2f}% |",
    f"| A, accuracy-maximising | {a['acc_t']:.2f} | {f2(a['acc_cost'])} | {a['acc_flag']} | {a['acc_max']:.2f}% |",
    f"| B, cost-minimising (post-open) | {bb['best_t']:.2f} | {f2(bb['best_cost'])} | {bb['best_flag']} | {bb['best_acc']:.2f}% |",
    f"| B, accuracy-maximising (post-open) | {bb['acc_t']:.2f} | {f2(bb['acc_cost'])} | {bb['acc_flag']} | {bb['acc_max']:.2f}% |",
    "",
    "Accuracy-maximising picks the lowest threshold with the highest accuracy.",
    "",
    "![Cost by threshold](threshold_cost.png)",
    "",
    "## 6. Planted leak: total event count",
    "",
    "All features standardised here so coefficient sizes compare.",
    "",
    "| Features | ROC AUC | PR AUC | Accuracy @0.5 | Min ₹ per ticket |",
    "| --- | --- | --- | --- | --- |",
]
for label, v in R["leak"].items():
    lines.append(f"| {label} | {v['roc']:.3f} | {v['pr']:.3f} | {100 * v['acc']:.2f}% | {f2(v['cost'])} (t={v['t']:.2f}) |")
lines += ["", "Top 10 coefficients by size (leaky model):", "", "| Coefficient | Feature |", "| --- | --- |"]
lines += [f"| {c:+.3f} | `{n.replace('cat__', '').replace('num__', '')}` |" for n, c in R["top10"]]
lines += [
    "",
    f"Mean events per ticket: {R['ev_no']:.1f} not reopened vs {R['ev_yes']:.1f} reopened. A reopen creates "
    "events, and the count is taken at the data cut-off, after the outcome. **Removed**; all other "
    "results use clean features.",
    "",
    "## 7. Tokens: English-only vs code-switched notes",
    "",
    f"Code-switched = contains one of {len(HINDI)} romanised Hindi or {len(TAMIL)} Tamil words "
    "(list in the script, whole-word, any case). "
    f"{R['n_notes']:,} notes; {R['n_notes'] - R['n_clean']} with phone numbers left out; "
    f"{R['n_cs']:,} code-switched, {R['n_en']:,} English-only. Tamil words matched: {R['tamil_hits']} "
    "(the synthetic notes have none, so this measures Hindi-English only).",
    "",
    f"Sample: {R['n_sample']} random code-switched notes (seed {SEED}) from the {R['n_cs_range']:,} whose length falls "
    f"inside the English-only range ({R['en_lo']}-{R['en_hi']} chars), each paired with the unused "
    f"English-only note closest in length. Mean length {R['L_cs']:.1f} vs {R['L_en']:.1f} characters. "
    f"The English notes come from few templates: {R['en_distinct']} distinct texts in the 100.",
    "",
]
if R["tok"]:
    lines += ["| Encoding | Tokens/note, code-switched | Tokens/note, English | Ratio | Tokens/char (cs vs en) |",
              "| --- | --- | --- | --- | --- |"]
    lines += [f"| `{k}` | {v['cs']:.1f} | {v['en']:.1f} | {v['ratio']:.2f}× | {v['cs_pc']:.3f} vs {v['en_pc']:.3f} |"
              for k, v in R["tok"].items()]
else:
    lines += ["**Token counts not run:** tiktoken could not download its encodings on the machine that "
              "ran this. Re-run the script where `openaipublic.blob.core.windows.net` is reachable."]
lines += [
    "",
    "## Caveats",
    "",
    "- Synthetic data: reopens were generated by a script, so weak signal from category and priority is "
    "expected and says nothing about Halden's real tickets.",
    "- The ₹ costs are assumptions, not Halden figures. The cheapest threshold moves with them.",
    "- Variant B uses the final note, written after the visit: not available at opening.",
]
(OUT / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"\nWrote {OUT / 'RESULTS.md'}, {OUT / 'pr_curve.png'}, {OUT / 'threshold_cost.png'}")
