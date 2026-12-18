"""Day 7: Week 1 Definition of Done, as one chaos test.

Run from the repo root, with nothing else on ports 8000 or 8001:

    uv run python scripts/chaos_test.py        # or `make chaos-test` where make exists
    uv run python scripts/chaos_test.py --phases D    # only some phases, e.g. D or AB

Phase D alone starts no servers and doesn't need ports 8000/8001.

It starts the mock CRM and webhook receiver v2 with the chaos dials on, then:
    A  sync_client.py --full, SIGINT after page 50, then a plain re-run that must
       resume from the checkpoint, reconcile (exit 0), and hold exactly the
       server's tickets, each once
    B  create_client.py --count 500 --key-mode business; if any creates are
       missing, re-run the same batch once (same business keys). Then 0
       duplicates and 0 missing across both runs. The first run's give-ups
       are always reported (as INFO lines, which never fail the test)
    C  churn off, 1000 webhook events over 100 tickets, wait for the sender and
       receiver to drain, then compare.py: 0 status differences, 0 versions
       behind/ahead, 0 duplicate messages, 0 dead events
    D  ADR-001, ADR-002 and ADR-003 are tracked by git. Uses the first git that
       answers `--version`: `git` on PATH (on a Mac without Command Line
       Tools that is Apple's stub, which fails), then GitHub Desktop's own
       bundled git

A failed check doesn't stop later phases. Prints PASS/FAIL per check and the
total time, writes the same summary to
week01-integrations/chaos_runs/<timestamp>/results.md (next to every process's
log), and exits 1 if any check failed (2 if it refused to start or
--phases was invalid).
Expect about an hour; Phase B alone takes 30-40 minutes (twice that if it
needs the re-run).

Both servers are always stopped on exit: normal end, failure, Ctrl+C or SIGTERM.
"""

from __future__ import annotations

import argparse
import atexit
import contextlib
import os
import queue
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import duckdb
import httpx

REPO = Path(__file__).resolve().parents[1]
W1 = REPO / "week01-integrations"
RUNS_DIR = W1 / "chaos_runs"

# 127.0.0.1, not localhost: the local proxy (LOG.md Day 3).
MOCK_URL = "http://127.0.0.1:8000"
RECEIVER_URL = "http://127.0.0.1:8001"
PORTS = {8000: "mock CRM", 8001: "webhook receiver v2"}

MOCK_DIALS = {
    "CHAOS_500": "0.2",
    "CHAOS_503": "0.1",
    "CHAOS_HANG": "0.05",
    "CHURN_EVERY_S": "10",
    "WEBHOOK_DUP": "1",
    "WEBHOOK_SHUFFLE": "20",
    "WEBHOOK_BAD_SIG": "0.05",
    "WEBHOOK_URL": f"{RECEIVER_URL}/webhooks/halden",
}
# Knobs that stay at their defaults (LATENCY_MS among them). Removed from the
# inherited environment, so a stray `export` in your shell can't change the test.
DEFAULTED_KNOBS = ("MOCK_API_KEYS", "LATENCY_MS", "HANG_S", "WEBHOOK_SECRET",
                   "BSP_FAIL_RATE", "SLOW_HANDLER_S", "RECEIVER_DB", "SYNC_DB")

ALL_PHASES = "ABCD"
SERVER_PHASES = set("ABC")  # D needs only git

# Tried in order; the first that answers `--version` is used.
GIT_CANDIDATES = (
    "git",
    "/Applications/GitHub Desktop.app/Contents/Resources/app/git/bin/git",
)
NO_GIT = "no working git found (install Command Line Tools or GitHub Desktop)"

HEALTH_TIMEOUT_S = 30
A_KILL_AFTER_PAGE = 50
A_FIRST_TIMEOUT_S = 15 * 60    # pages 1-50 at 25 requests/min under chaos: ~3-5 min
A_RESUME_TIMEOUT_S = 30 * 60   # the other ~200 of 250 pages: ~10-15 min
B_COUNT = 500
B_TIMEOUT_S = 60 * 60          # per create_client run; ~30-40 min expected
C_EVENTS, C_TICKETS = 1000, 100
C_TIMEOUT_S = 15 * 60
C_POLL_S = 3
COMPARE_TIMEOUT_S = 120
PROGRESS_EVERY_S = 60


# --------------------------------------------------------------------------
# Checks and output
# --------------------------------------------------------------------------

@dataclass
class Check:
    name: str
    ok: bool | None         # None = INFO: reported, never counted as pass or fail
    detail: str = ""

    @property
    def label(self) -> str:
        return "INFO" if self.ok is None else ("PASS" if self.ok else "FAIL")


checks: list[Check] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    _record(Check(name, bool(ok), detail))


def info(name: str, detail: str) -> None:
    _record(Check(name, None, detail))


def _record(c: Check) -> None:
    checks.append(c)
    say(f"  {c.label}  {c.name}" + (f"  ({c.detail})" if c.detail else ""))


def say(msg: str) -> None:
    print(msg, flush=True)


def minutes_since(t0: float) -> str:
    return f"{(time.monotonic() - t0) / 60:.1f} min"


# --------------------------------------------------------------------------
# Child processes. Each starts in its own session (process group), so a
# terminal Ctrl+C reaches only this script, which then stops them all itself.
# --------------------------------------------------------------------------

_procs: list[subprocess.Popen] = []
_servers: dict[str, tuple[subprocess.Popen, Path]] = {}


def child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    for k in DEFAULTED_KNOBS:
        env.pop(k, None)
    env["PYTHONUNBUFFERED"] = "1"  # line by line, so "page 50" is seen when it happens
    env.update(extra or {})
    return env


def stop(p: subprocess.Popen, sig: int = signal.SIGTERM, grace_s: float = 10.0) -> None:
    """Send sig to the child's process group; SIGKILL if still alive after grace_s."""
    if p.poll() is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        os.killpg(p.pid, sig)
    try:
        p.wait(grace_s)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(p.pid, signal.SIGKILL)
        p.wait()


def stop_clients() -> None:
    servers = {p for p, _ in _servers.values()}
    for p in reversed(_procs):
        if p not in servers:
            stop(p, signal.SIGINT)


_cleaned_up = False


def cleanup() -> None:
    """Stop every child, clients first, then receiver, then mock. Idempotent."""
    global _cleaned_up
    if _cleaned_up:
        return
    _cleaned_up = True
    for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(s, signal.SIG_IGN)  # a second Ctrl+C must not cut cleanup short
    stop_clients()
    for p in reversed(_procs):
        stop(p)


def _raise_interrupt(signum, frame) -> None:
    raise KeyboardInterrupt  # SIGTERM / SIGHUP take the same path as Ctrl+C


class Watched:
    """A client script whose output goes to a log file and, line by line, to us."""

    def __init__(self, args: list[str], log_path: Path, env: dict[str, str]) -> None:
        self.log_path = log_path
        self.output: list[str] = []
        self._lines: queue.Queue[str | None] = queue.Queue()
        self.proc = subprocess.Popen(
            args, cwd=REPO, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1, start_new_session=True,
        )
        _procs.append(self.proc)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        with open(self.log_path, "w") as log:
            for line in self.proc.stdout:
                log.write(line)
                log.flush()
                self.output.append(line)
                self._lines.put(line)
        self._lines.put(None)  # end of output

    def run_until(self, deadline: float, on_line: Callable[[str], bool] | None = None,
                  tick_every_s: float | None = None,
                  on_tick: Callable[[], None] | None = None) -> str:
        """Feed each line to on_line. Returns "exited" when the child ends,
        "stopped" when on_line returns True, "timeout" at the deadline."""
        next_tick = time.monotonic() + tick_every_s if tick_every_s else None
        while True:
            now = time.monotonic()
            if now >= deadline:
                return "timeout"
            if next_tick is not None and now >= next_tick:
                on_tick()
                next_tick += tick_every_s
            try:
                line = self._lines.get(timeout=0.5)
            except queue.Empty:
                continue
            if line is None:
                self.proc.wait()
                return "exited"
            if on_line is not None and on_line(line):
                return "stopped"

    def stop(self, sig: int = signal.SIGINT, grace_s: float = 10.0) -> None:
        stop(self.proc, sig, grace_s)

    def text(self) -> str:
        return "".join(self.output)


# --------------------------------------------------------------------------
# Servers
# --------------------------------------------------------------------------

def port_in_use(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        if s.connect_ex(("127.0.0.1", port)) == 0:
            return True
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def start_server(name: str, app: str, port: int, log_path: Path,
                 env: dict[str, str], *extra: str) -> None:
    log = open(log_path, "w")  # closed when this script exits
    p = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", app, "--app-dir", "week01-integrations",
         "--host", "127.0.0.1", "--port", str(port), *extra],
        cwd=REPO, env=env, stdin=subprocess.DEVNULL, stdout=log,
        stderr=subprocess.STDOUT, start_new_session=True,
    )
    _procs.append(p)
    _servers[name] = (p, log_path)


def wait_ready(http: httpx.Client, name: str, url: str) -> None:
    p, log_path = _servers[name]
    deadline = time.monotonic() + HEALTH_TIMEOUT_S
    while time.monotonic() < deadline:
        if p.poll() is not None:
            raise RuntimeError(f"{name} exited with code {p.returncode} before it was "
                               f"ready; see {log_path.name}")
        with contextlib.suppress(httpx.HTTPError):
            if http.get(url, timeout=2).status_code == 200:
                return
        time.sleep(0.5)
    raise RuntimeError(f"{name} not ready after {HEALTH_TIMEOUT_S}s; see {log_path.name}")


def server_down() -> str | None:
    for name, (p, log_path) in _servers.items():
        if p.poll() is not None:
            return f"{name} exited with code {p.returncode}; see {log_path.name}"
    return None


def start_servers(http: httpx.Client, run_dir: Path) -> None:
    start_server("mock", "mock_crm.app:app", 8000, run_dir / "mock.log",
                 child_env(MOCK_DIALS), "--no-access-log")  # the mock logs requests itself
    start_server("receiver", "webhooks.receiver_v2:app", 8001, run_dir / "receiver.log",
                 child_env({"RECEIVER_DB": str(run_dir / "receiver.duckdb")}))
    wait_ready(http, "mock", f"{MOCK_URL}/health")
    # receiver_v2 has no /health; /debug/state answers once its DB is open.
    wait_ready(http, "receiver", f"{RECEIVER_URL}/debug/state")
    check("setup: mock and receiver v2 up", True, "fresh receiver DB in the run folder")


# --------------------------------------------------------------------------
# Phase A: sync with a forced kill
# --------------------------------------------------------------------------

def phase_a(http: httpx.Client, run_dir: Path) -> None:
    env = child_env({"SYNC_DB": str(run_dir / "sync.duckdb")})
    sync = [sys.executable, str(W1 / "sync_client.py")]
    page_re = re.compile(r"^page (\d+): ")
    t0 = time.monotonic()
    last_page = 0

    def track(stop_at: int | None) -> Callable[[str], bool]:
        def on_line(line: str) -> bool:
            nonlocal last_page
            m = page_re.match(line)
            if m:
                last_page = int(m.group(1))
                return stop_at is not None and last_page >= stop_at
            return False
        return on_line

    def tick() -> None:
        say(f"  [A] {minutes_since(t0)}: page {last_page}")

    # 1. Full sync, interrupted with SIGINT (what Ctrl+C sends) after page 50.
    say(f"  sync_client.py --full, SIGINT after page {A_KILL_AFTER_PAGE}")
    first = Watched([*sync, "--full"], run_dir / "phaseA_sync_full.log", env)
    outcome = first.run_until(t0 + A_FIRST_TIMEOUT_S, track(A_KILL_AFTER_PAGE),
                              PROGRESS_EVERY_S, tick)
    name = f"A: first sync interrupted after page {A_KILL_AFTER_PAGE}"
    if outcome != "stopped":
        first.stop()
        why = (f"timed out after {A_FIRST_TIMEOUT_S // 60} min" if outcome == "timeout"
               else f"exited by itself with code {first.proc.returncode}")
        check(name, False, f"{why} at page {last_page}; see phaseA_sync_full.log")
        return
    first.stop(signal.SIGINT, grace_s=30)
    check(name, True, f"SIGINT at page {last_page}, exit code {first.proc.returncode}")

    # 2. Plain re-run: must resume from the checkpoint, finish and reconcile.
    say("  sync_client.py (no flags): must resume from the checkpoint")
    last_page = 0
    second = Watched(sync, run_dir / "phaseA_sync_resume.log", env)
    outcome = second.run_until(time.monotonic() + A_RESUME_TIMEOUT_S, track(None),
                               PROGRESS_EVERY_S, tick)
    if outcome == "timeout":
        second.stop()
    lines = second.text().splitlines()
    resume = next((l.strip() for l in lines if "resuming from checkpoint" in l), "")
    check("A: re-run says 'resuming from checkpoint'", bool(resume),
          resume or "not printed; see phaseA_sync_resume.log")
    if outcome == "timeout":
        check("A: re-run exits 0 (reconciliation OK)", False,
              f"timed out after {A_RESUME_TIMEOUT_S // 60} min at page {last_page}")
    else:
        recon = next((l.strip() for l in lines if l.startswith("reconciliation")),
                     "no reconciliation line")
        rc = second.proc.returncode
        check("A: re-run exits 0 (reconciliation OK)", rc == 0, f"exit code {rc}; {recon}")

    # 3. Exactly the server's tickets, each once. Churn only changes existing
    # tickets, so the server count is stable until Phase B creates more.
    with duckdb.connect(str(run_dir / "sync.duckdb"), read_only=True) as con:
        count, distinct = con.execute(
            "SELECT COUNT(*), COUNT(DISTINCT ticket_id) FROM tickets").fetchone()
    server = http.get(f"{MOCK_URL}/health").raise_for_status().json()["rows"]["service_tickets"]
    check("A: COUNT(*) = COUNT(DISTINCT ticket_id) = server count",
          count == distinct == server,
          f"COUNT(*) {count}, DISTINCT {distinct}, server {server}")


# --------------------------------------------------------------------------
# Phase B: 500 creates under chaos
# --------------------------------------------------------------------------

@dataclass
class CreateRun:
    outcome: str            # "exited" or "timeout"
    returncode: int | None
    done: int               # creates the client finished (ok or gave up)
    gave_up: int            # creates the client gave up on
    found: int | None = None    # from create_client's server-side summary;
    missing: int | None = None  # None if it never printed one
    duped: int | None = None
    extra: int | None = None

    @property
    def summarised(self) -> bool:
        return self.found is not None and self.duped is not None


def run_create(label: str, batch: str, log_path: Path) -> CreateRun:
    """One create_client.py run of `batch`, with a progress line every minute."""
    say(f"  {label}: create_client.py --count {B_COUNT} --key-mode business --batch {batch}")
    t0 = time.monotonic()
    done = gave_up = 0
    verifying = False
    create_re = re.compile(r"^create #\d+: (GAVE UP)?")

    def on_line(line: str) -> bool:
        nonlocal done, gave_up, verifying
        m = create_re.match(line)
        if m:
            done += 1
            gave_up += bool(m.group(1))
        elif line.startswith("reading tickets changed since"):
            verifying = True
        return False

    def tick() -> None:
        stage = "reading back from the server" if verifying else f"{done}/{B_COUNT} creates"
        say(f"  [B {label}] {minutes_since(t0)}: {stage}"
            + (f", gave up on {gave_up}" if gave_up else ""))

    w = Watched([sys.executable, str(W1 / "create_client.py"), "--count", str(B_COUNT),
                 "--key-mode", "business", "--batch", batch], log_path, child_env())
    outcome = w.run_until(t0 + B_TIMEOUT_S, on_line, PROGRESS_EVERY_S, tick)
    if outcome == "timeout":
        w.stop()
        return CreateRun("timeout", None, done, gave_up)

    run = CreateRun("exited", w.proc.returncode, done, gave_up)
    out = w.text()
    if m := re.search(r"distinct creates found: (\d+), missing: (-?\d+)", out):
        run.found, run.missing = int(m.group(1)), int(m.group(2))
    if m := re.search(r"creates with duplicates: (\d+), extra tickets: (\d+)", out):
        run.duped, run.extra = int(m.group(1)), int(m.group(2))
    say(f"  {label}: {minutes_since(t0)}")
    return run


def describe(run: CreateRun, log_name: str) -> str:
    if run.outcome == "timeout":
        return f"timed out after {B_TIMEOUT_S // 60} min at {run.done}/{B_COUNT} creates"
    if not run.summarised:
        return f"create_client's summary not found (exit code {run.returncode}); see {log_name}"
    return (f"gave up on {run.gave_up}; server holds {run.found}/{B_COUNT} creates, "
            f"{run.missing} missing, {run.duped} duplicated ({run.extra} extra tickets)")


def phase_b(http: httpx.Client, run_dir: Path, run_id: str) -> None:
    # Unique per test run, so no earlier test's keys can replay. The re-run
    # reuses it on purpose: same business keys, so it creates only what's
    # missing, and create_client then counts duplicates across both runs.
    batch = f"chaos-{run_id}"

    first = run_create("first run", batch, run_dir / "phaseB_create.log")
    # Shown in the results whatever happens next, so give-ups stay visible
    # even when the re-run makes the end state clean.
    info("B: first run", describe(first, "phaseB_create.log"))

    final, log_name, scope = first, "phaseB_create.log", "first run only"
    if first.summarised and first.missing:
        rerun = run_create("re-run", batch, run_dir / "phaseB_create_rerun.log")
        info("B: re-run of the same batch (first run had missing creates)",
             describe(rerun, "phaseB_create_rerun.log"))
        final, log_name, scope = rerun, "phaseB_create_rerun.log", "across both runs"
    elif first.summarised:
        scope = "first run, no re-run needed"

    if final.outcome == "timeout" or not final.summarised:
        why = describe(final, log_name)
        check("B: 0 duplicate tickets", False, why)
        check("B: 0 missing tickets", False, why)
        return
    check("B: 0 duplicate tickets", final.duped == 0 and final.extra == 0,
          f"{final.duped} creates duplicated, {final.extra} extra tickets ({scope})")
    check("B: 0 missing tickets", final.missing == 0,
          f"{final.found}/{B_COUNT} on the server ({scope})")


# --------------------------------------------------------------------------
# Phase C: webhooks
# --------------------------------------------------------------------------

def phase_c(http: httpx.Client, run_dir: Path) -> None:
    r = http.post(f"{MOCK_URL}/admin/churn", params={"every_s": 0}).raise_for_status().json()
    say(f"  churn off (mock reports churn_every_s={r['churn_every_s']})")
    r = http.post(f"{MOCK_URL}/admin/emit", params={"n": C_EVENTS, "tickets": C_TICKETS},
                  timeout=120).raise_for_status().json()
    say(f"  emitted {r['events']} events over {r['tickets']} tickets; waiting for delivery")

    # Drained = nothing queued, nothing in flight, every queued delivery ended
    # as delivered or dead, and the receiver has processed its whole inbox.
    # The delivered+dead test covers the gap where the sender has taken an
    # event off the queue but hasn't counted it as in flight yet. Two
    # consecutive drained polls are required.
    t0 = time.monotonic()
    next_report = t0 + 30
    settled = 0
    while True:
        s = http.get(f"{MOCK_URL}/admin/webhook_stats").raise_for_status().json()
        pending = http.get(f"{RECEIVER_URL}/debug/state").raise_for_status().json()["inbox_pending"]
        accounted = s["delivered"] + s["dead"]
        state = (f"queue_size {s['queue_size']}, in_flight {s['in_flight']}, "
                 f"delivered+dead {accounted}/{s['queued']}, inbox_pending {pending}")
        drained = (s["queue_size"] == 0 and s["in_flight"] == 0
                   and accounted == s["queued"] and pending == 0)
        settled = settled + 1 if drained else 0
        if settled >= 2:
            check("C: sender queue and receiver inbox drained", True,
                  f"after {minutes_since(t0)}; {state}")
            break
        now = time.monotonic()
        if now >= t0 + C_TIMEOUT_S:
            check("C: sender queue and receiver inbox drained", False,
                  f"not drained after {C_TIMEOUT_S // 60} min: {state}")
            break  # compare anyway: its numbers show what's off
        if now >= next_report:
            say(f"  [C] {minutes_since(t0)}: {state}")
            next_report += 30
        time.sleep(C_POLL_S)

    w = Watched([sys.executable, str(W1 / "webhooks" / "compare.py")],
                run_dir / "phaseC_compare.log", child_env())
    if w.run_until(time.monotonic() + COMPARE_TIMEOUT_S) == "timeout":
        w.stop()
    out = w.text()

    def number(pattern: str) -> int | None:
        m = re.search(pattern, out, re.MULTILINE)
        return int(m.group(1)) if m else None

    results = [
        ("C: 0 status differences", number(r"^status differs from server\s*: (\d+)")),
        ("C: 0 versions behind server", number(r"^version behind server\s*: (\d+)")),
        ("C: 0 versions ahead of server", number(r"^version ahead of server\s*: (\d+)")),
        ("C: 0 duplicate messages", number(r"duplicate messages: (-?\d+)")),
        ("C: 0 dead events", number(r"\bdead=(\d+)")),
    ]
    for name, value in results:
        if value is None:
            check(name, False, f"not in compare.py output (exit code {w.proc.returncode}); "
                               "see phaseC_compare.log")
        else:
            check(name, value == 0, f"{value}")


# --------------------------------------------------------------------------
# Phase D: ADRs tracked by git
# --------------------------------------------------------------------------

def find_git() -> str | None:
    """The first of GIT_CANDIDATES whose `--version` works, or None.

    Apple's /usr/bin/git stub exits non-zero ("No developer tools were found")
    when Command Line Tools aren't installed, so it's skipped like a missing one.
    """
    for git in GIT_CANDIDATES:
        try:
            r = subprocess.run([git, "--version"], capture_output=True, text=True,
                               stdin=subprocess.DEVNULL, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0 and r.stdout.startswith("git version"):
            return git
    return None


def phase_d() -> None:
    git = find_git()
    if git is None:
        check("D: ADRs tracked by git", False, NO_GIT)
        return
    say(f"  using {git}")
    for n in (1, 2, 3):
        r = subprocess.run([git, "ls-files", "--", f"decisions/ADR-00{n}*"],
                           cwd=REPO, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=30)
        files = r.stdout.split()
        ok = r.returncode == 0 and bool(files)
        check(f"D: ADR-00{n} tracked by git", ok,
              ", ".join(files) if ok else (r.stderr.strip() or "no tracked file matches"))


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def run_phase(label: str, title: str, fn: Callable, *args) -> None:
    say(f"\n== Phase {label}: {title} ==")
    if label in SERVER_PHASES:
        down = server_down()
        if down:
            check(f"{label}: servers still running", False, down)
            return
    t0 = time.monotonic()
    try:
        fn(*args)
    except Exception as exc:  # a crash fails this phase; later phases still run
        check(f"{label}: phase finished without crashing", False,
              f"{type(exc).__name__}: {exc}")
    finally:
        stop_clients()
    say(f"  phase {label}: {minutes_since(t0)}")


def write_summary(run_dir: Path, run_id: str, phases: str, started_at: str,
                  total: str) -> bool:
    graded = [c for c in checks if c.ok is not None]
    failed = [c for c in graded if not c.ok]
    passed = bool(graded) and not failed
    verdict = "PASS" if passed else f"FAIL ({len(failed)} of {len(graded)} checks failed)"

    say(f"\n==== Chaos test {run_id}: {verdict} ====")
    for c in checks:
        say(f"{c.label}  {c.name}" + (f"  ({c.detail})" if c.detail else ""))
    say(f"phases: {phases}, total time: {total}")

    def cell(s: str) -> str:
        return s.replace("|", "\\|")

    logs = sorted(p.name for p in run_dir.iterdir() if p.suffix == ".log")
    md = [
        f"# Chaos test {run_id}: {verdict}",
        "",
        f"- Phases: {phases}",
        f"- Started: {started_at}",
        f"- Total time: {total}",
        *(["- Mock dials: " + ", ".join(f"{k}={v}" for k, v in MOCK_DIALS.items())
           + " (LATENCY_MS default)"] if set(phases) & SERVER_PHASES else []),
        f"- Logs in this folder (not committed): {', '.join(logs) or 'none'}",
        "",
        "| Result | Check | Detail |",
        "| --- | --- | --- |",
        *(f"| {c.label} | {cell(c.name)} | {cell(c.detail)} |" for c in checks),
        "",
    ]
    (run_dir / "results.md").write_text("\n".join(md))
    say(f"results: {(run_dir / 'results.md').relative_to(REPO)}")
    return passed


def parse_phases(argv: list[str] | None = None) -> str:
    parser = argparse.ArgumentParser(description="Week 1 Definition of Done chaos test.")
    parser.add_argument("--phases", default=ALL_PHASES,
                        help="phases to run, any of A B C D, e.g. D or AB (default ABCD). "
                             "They always run in A-D order.")
    raw = parser.parse_args(argv).phases.upper()
    bad = sorted(set(raw) - set(ALL_PHASES))
    if not raw or bad:
        parser.error(f"--phases takes letters from {ALL_PHASES}, got {raw!r}")  # exits 2
    return "".join(p for p in ALL_PHASES if p in raw)


def main() -> int:
    phases = parse_phases()
    needs_servers = bool(set(phases) & SERVER_PHASES)
    if needs_servers:
        busy = [f"{port} ({name})" for port, name in PORTS.items() if port_in_use(port)]
        if busy:
            say("Refusing to start: port in use: " + ", ".join(busy))
            say("Find the process with: lsof -nP -iTCP:<port> -sTCP:LISTEN")
            return 2

    run_id = base_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    for n in range(2, 100):  # two runs in the same second get -2, -3, ...
        run_dir = RUNS_DIR / run_id
        try:
            run_dir.mkdir(parents=True)
            break
        except FileExistsError:
            run_id = f"{base_id}-{n}"
    started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    t0 = time.monotonic()
    say(f"Chaos test {run_id}: phases {phases}, run folder {run_dir.relative_to(REPO)}")
    if needs_servers:
        say("Mock dials: " + ", ".join(f"{k}={v}" for k, v in MOCK_DIALS.items()))

    atexit.register(cleanup)
    signal.signal(signal.SIGTERM, _raise_interrupt)
    signal.signal(signal.SIGHUP, _raise_interrupt)

    http = httpx.Client(timeout=30, trust_env=False)  # local only: ignore http_proxy
    try:
        servers_up = False
        if needs_servers:
            try:
                start_servers(http, run_dir)
                servers_up = True
            except Exception as exc:
                check("setup: mock and receiver v2 up", False, str(exc))
        if servers_up:
            if "A" in phases:
                run_phase("A", "sync with a forced kill", phase_a, http, run_dir)
            if "B" in phases:
                run_phase("B", f"{B_COUNT} creates, business keys", phase_b,
                          http, run_dir, run_id)
            if "C" in phases:
                run_phase("C", "webhooks", phase_c, http, run_dir)
        if "D" in phases:
            run_phase("D", "decisions tracked", phase_d)
    except KeyboardInterrupt:
        say("\nInterrupted: stopping all processes...")
        check("run completed", False, "interrupted (Ctrl+C or SIGTERM)")
    finally:
        cleanup()
        http.close()

    passed = write_summary(run_dir, run_id, phases, started_at, minutes_since(t0))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
