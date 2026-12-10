"""Per-provider, per-day LLM usage counter with daily limits.

Usage:
    from halden_fdpm_lab import llm_budget
    llm_budget.check("groq", "openai/gpt-oss-120b", est_tokens=2500)  # before the call
    resp = client.chat.completions.create(...)
    llm_budget.record("groq", "openai/gpt-oss-120b", resp.usage.total_tokens)
    print(llm_budget.summary())

Counts persist in data/llm_usage.duckdb (gitignored by *.duckdb), one row per
UTC day + provider + model. Only DAILY limits are enforced here; the per-minute
limits are recorded for reference (pacing is the caller's job, e.g. a token bucket).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import duckdb

# Limits from LOG.md (Dec 2026). None = no known limit (usage is still tracked).
# Keys are (provider, model); model "*" matches any model of that provider.
# Groq limits are per model, so each model has its own budget.
LIMITS: dict[tuple[str, str], dict[str, int | None]] = {
    ("openrouter", "openrouter/free"): {
        "req_per_min": 20, "req_per_day": 50, "tok_per_min": None, "tok_per_day": None,
    },
    ("groq", "openai/gpt-oss-120b"): {
        "req_per_min": 30, "req_per_day": 1000, "tok_per_min": 8000, "tok_per_day": 200_000,
    },
    ("groq", "openai/gpt-oss-20b"): {
        "req_per_min": 30, "req_per_day": 1000, "tok_per_min": 8000, "tok_per_day": 200_000,
    },
    ("gemini", "*"): {  # limits not checked yet (ai.dev/rate-limit): track only
        "req_per_min": None, "req_per_day": None, "tok_per_min": None, "tok_per_day": None,
    },
}
NO_LIMITS = {"req_per_min": None, "req_per_day": None, "tok_per_min": None, "tok_per_day": None}
WARN_AT = 0.80

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = REPO_ROOT / "data" / "llm_usage.duckdb"


class BudgetExceeded(RuntimeError):
    """Raised by check() when a call would exceed a daily limit."""


def today_utc() -> date:
    # Provider limits reset by the provider's clock, not ours. We count by UTC date
    # as the common reference; local IST midnight is 18:30 UTC, so counting by local
    # date would split one provider day across two of ours. Treat counts near the
    # day boundary as approximate.
    return datetime.now(timezone.utc).date()


def limits_for(provider: str, model: str) -> dict[str, int | None]:
    return LIMITS.get((provider, model)) or LIMITS.get((provider, "*")) or NO_LIMITS


class Budget:
    def __init__(self, db_path: str | Path = DEFAULT_DB) -> None:
        self.db_path = str(db_path)
        # ":memory:" needs one long-lived connection; a file is opened per call
        # so the DuckDB lock isn't held between calls.
        self._mem = duckdb.connect(":memory:") if self.db_path == ":memory:" else None
        if self._mem is None:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._run(
            "CREATE TABLE IF NOT EXISTS usage (day DATE, provider VARCHAR, model VARCHAR, "
            "requests INTEGER, tokens INTEGER, PRIMARY KEY (day, provider, model))"
        )

    def _run(self, sql: str, params: list | None = None) -> list[tuple]:
        con = self._mem or duckdb.connect(self.db_path)
        try:
            cur = con.execute(sql, params or [])
            return cur.fetchall() if cur.description else []
        finally:
            if con is not self._mem:
                con.close()

    def usage(self, provider: str, model: str, day: date | None = None) -> tuple[int, int]:
        rows = self._run(
            "SELECT requests, tokens FROM usage WHERE day = ? AND provider = ? AND model = ?",
            [day or today_utc(), provider, model],
        )
        return rows[0] if rows else (0, 0)

    def check(self, provider: str, model: str, est_tokens: int = 0) -> None:
        """Raise BudgetExceeded if this call would pass a daily limit; warn past 80%."""
        lim = limits_for(provider, model)
        reqs, toks = self.usage(provider, model)
        name = f"{provider}/{model}"
        checks = [
            ("requests", reqs, reqs + 1, lim["req_per_day"]),
            ("tokens", toks, toks + est_tokens, lim["tok_per_day"]),
        ]
        for what, used, after, cap in checks:
            if cap is None:
                continue
            if after > cap:
                raise BudgetExceeded(
                    f"{name}: daily {what} limit reached ({used:,}/{cap:,} used today UTC, "
                    f"this call needs {after - used:,} more). Resets on the provider's daily clock."
                )
            if after > WARN_AT * cap:
                print(f"WARNING {name}: {what} at {after:,}/{cap:,} "
                      f"({after / cap:.0%}) of today's limit after this call")

    def record(self, provider: str, model: str, tokens: int | None) -> None:
        """Add one request and its tokens (the API response's usage.total_tokens)."""
        self._run(
            "INSERT INTO usage VALUES (?, ?, ?, 1, ?) "
            "ON CONFLICT (day, provider, model) DO UPDATE "
            "SET requests = usage.requests + 1, tokens = usage.tokens + excluded.tokens",
            [today_utc(), provider, model, int(tokens or 0)],
        )

    def summary(self) -> str:
        """One line per provider/model used today (UTC)."""
        rows = self._run(
            "SELECT provider, model, requests, tokens FROM usage WHERE day = ? "
            "ORDER BY provider, model",
            [today_utc()],
        )
        if not rows:
            return f"no LLM usage recorded for {today_utc()} (UTC)"
        lines = []
        for provider, model, reqs, toks in rows:
            lim = limits_for(provider, model)
            req_cap, tok_cap = lim["req_per_day"], lim["tok_per_day"]
            req_part = f"{reqs}/{req_cap} requests" if req_cap else f"{reqs} requests"
            tok_part = f"{toks:,}/{tok_cap:,} tokens" if tok_cap else f"{toks:,} tokens"
            shares = [u / c for u, c in ((reqs, req_cap), (toks, tok_cap)) if c]
            pct = f"{max(shares):.0%}" if shares else "no limit"  # the closer of the two limits
            lines.append(f"{provider}/{model}: {req_part}, {tok_part} ({pct})")
        return "\n".join(lines)


_default: Budget | None = None


def _budget() -> Budget:
    global _default
    if _default is None:
        _default = Budget()
    return _default


def check(provider: str, model: str, est_tokens: int = 0) -> None:
    _budget().check(provider, model, est_tokens)


def record(provider: str, model: str, tokens: int | None) -> None:
    _budget().record(provider, model, tokens)


def summary() -> str:
    return _budget().summary()


if __name__ == "__main__":
    # Demo on an in-memory DB, so it never touches the real data/llm_usage.duckdb.
    demo = Budget(":memory:")
    P, M = "openrouter", "openrouter/free"
    demo.record(P, M, 412)
    demo.record(P, M, 388)
    print("after two fake calls:")
    print(" ", demo.summary())

    print("filling up to 50 requests ...")
    for _ in range(48):
        demo.record(P, M, 400)
    print(" ", demo.summary())

    print("checking a 51st request:")
    try:
        demo.check(P, M, est_tokens=400)
        print("  allowed (unexpected)")
    except BudgetExceeded as e:
        print(f"  refused: {e}")
