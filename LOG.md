# LOG.md

## 2026-11-26 · Day 0: Environment setup (macOS)

### 1. Homebrew not writable
- **Symptom:** `brew` errored: `/opt/homebrew is not writable`.
- **Exact error:** `Error: /opt/homebrew is not writable. You should change the ownership and permissions of /opt/homebrew back to your user account`
- **Hypothesis:** The folder was owned by another user, possibly from an install run with `sudo`.
- **Root cause:** Wrong ownership on `/opt/homebrew`.
- **Fix:** `sudo chown -R $(whoami) /opt/homebrew`
- **Lesson:** Never run brew with `sudo`. Fix ownership, not permissions on the command.

### 2. Homebrew crashed on a newer macOS
- **Symptom:** After the ownership fix, `brew` crashed with a Ruby stack trace.
- **Exact error:** `unknown or unsupported macOS version: "26.7.1" (MacOSVersion::Error)`
- **Root cause:** The installed Homebrew was older than my macOS release and didn't recognise it.
- **Attempted fix:** Update Homebrew with git.
- **Blocked by:** Apple's Command Line Tools were missing (entry 3), so git didn't work.

### 3. Command Line Tools missing, download failing
- **Symptom:** Any `git` command failed.
- **Exact error:** `xcrun: error: invalid active developer path (/Library/Developer/CommandLineTools), missing xcrun`
- **Root cause:** The tools were removed or broken, likely by the macOS upgrade. The reinstall download failed on my unreliable internet.
- **Decision:** Stop fighting Homebrew. Install only what Day 0 needs without it: `uv` (curl installer), VS Code and GitHub Desktop (direct downloads). Defer Node, ngrok, Bruno and OCR tools to the days that need them.
- **Lesson:** When a dependency chain is blocked, cut the chain. Ask what the day actually requires.

### 4. Dropped Ollama and Docker
- **Symptom:** Ollama noticeably slowed the Mac after install.
- **Root cause:** It runs resident and holds RAM while models are loaded.
- **Decision:** Replace it with a hosted free provider (OpenRouter) and Google Colab for any local-model work. n8n runs on demand with `npx` instead of Docker.
- **Trade-off:** Lose offline bulk eval runs, so bulk runs must be spread across days to respect free-tier caps.

### 5. Groq not configured yet
- **Symptom:** Not recorded on Nov 26.
- **Resolved:** 2026-12-07, see the follow-up entry below.
- **Status:** Not configured. The Day 0 check passes without it.
- **Decision:** Proceed with OpenRouter and Gemini for now. The pipeline calls providers through the OpenAI-compatible client, so adding Groq later means changing a base URL, key and model name.
- **Why it matters:** Groq is the plan's primary high-volume provider, and OpenRouter's free cap is small (see limits below). Retry Groq before Week 3.
- **Lesson:** Treat the LLM provider as a config value, never a hard dependency.

### 6. OpenRouter 404 (stale model name)
- **Symptom:** The check script failed on OpenRouter.
- **Exact error:** `404 - This model is unavailable for free. The paid version is available now - use this slug instead: openai/gpt-oss-20b`
- **Hypothesis 1:** Bad key. Ruled out, because a 404 is not an auth error.
- **Hypothesis 2:** The free model I defaulted to was retired.
- **First fix failed:** I set `OPENROUTER_MODEL` in `.env`, but the identical error returned.
- **Root cause:** The variable wasn't being read (missing or unsaved), so the script fell back to its hard-coded retired default on line 60.
- **Fix:** Set `OPENROUTER_MODEL=openrouter/free` in `.env` and changed the in-code default to match. Did not use the suggested paid slug, which would spend credits.
- **Lesson:** Free model names retire without notice. Keep them in config, and check that the code actually reads the variable.

### 7. Gemini 503
- **Symptom:** Gemini check failed repeatedly.
- **Exact error:** `503 UNAVAILABLE ... This model is currently experiencing high demand`
- **Root cause:** Provider-side overload on that specific model, not a code or key problem.
- **Action:** Not recorded on Nov 26. Gemini isn't needed until Week 3.
- **Lesson:** A 503 is transient and a 4xx is my mistake. Retry the first, fix the second.

### 8. Supabase connection string rejected
- **Symptom:** The check failed before connecting.
- **Exact error:** `missing "=" after "<password fragment>" in connection info string` *(redacted)*
- **Root cause:** The driver fell back to parsing the value as `key=value` pairs, because it didn't see a valid URL.
- **Verification:** `.env` started with `postgres...`, so I inspected the value with a script that prints only the first 16 characters and counts.
- **Fix:** Not recorded on Nov 26.
- **Security note:** The error text echoed part of my database password, so I reset the password. I redact errors before sharing them.

### 9. Supabase connection timeout
- **Symptom:** The check reached the server and then timed out on port 5432.
- **Exact error:** `connection to server ... port 5432 failed: could not receive data from server: Operation timed out`
- **Hypotheses:** (1) My network blocks 5432. (2) The connection was too slow. (3) The project wasn't ready.
- **Root cause:** Not recorded.
- **Fix:** Not recorded. As of 2026-12-07 the session pooler on port 5432 connects fine from my network.
- **Lesson:** Client networks block database ports. Test the port with `nc -vz` before debugging the app.

### Free-tier limits (checked 2026-11-26)
| Provider | Requests/min | Requests/day | Notes |
| --- | --- | --- | --- |
| OpenRouter (`openrouter/free`) | 20 | 50 | Router picks a random free model, so output varies |
| Gemini | not checked | not checked | Source: ai.dev/rate-limit. Overload 503s seen on Day 0 |
| Groq | not configured | not configured | Configured 2026-12-07 (see below) |

**Planning impact:**
- 50 requests/day on OpenRouter covers connectivity checks and small tests, but not bulk runs. Day 17 (50 tickets per provider), Day 22 (60 golden tickets) and Day 24 (300 tickets) cannot run on it alone.
- Options: get Groq working, spread runs across several days, or cap each run and log how many requests remain.
- Add a request counter to every LLM call from Day 3 onward, so I see the limit before the provider shows it to me.

### Day 0 result
- Passing (Nov 26): OpenRouter, DuckDB, Supabase. Gemini: failing on 503.
- Passing (Dec 7 re-run): Groq, OpenRouter, DuckDB, Supabase.
- Groq: configured 2026-12-07.
- Deferred: ngrok (Day 5), Node.js (Day 6), Bruno (Day 2).
- Security check: `.env` is in `.gitignore` and absent from the published repo.
- Biggest risk going into Week 1: the LLM request budget (50/day on OpenRouter). Week 1 itself needs no LLM calls, so there's time to fix this before Week 3.

### Interview story from today
When tooling is blocked, name the blocker, choose a smaller path that preserves the goal, and log what you traded away.

## 2026-12-07 · Day 0 follow-up: Groq and Supabase

### 1. Groq configured
- **Test:** Groq console curl with the key loaded from `.env` (not typed on the command line).
- **Result:** 200 OK from `openai/gpt-oss-120b`, ~0.6 s total.
- **Change:** Added a Groq check to `scripts/day0_check.py` (`GROQ_MODEL`, default `openai/gpt-oss-120b`). The Week 3 LLM-budget gate is now unblocked.

### 2. Script said GROQ_API_KEY was empty when it wasn't
- **Symptom:** `FAIL Groq: GROQ_API_KEY is empty`, although `.env` held a 56-character `gsk_` key.
- **Root cause:** I had run `set -a; source .env` while the line was still blank, so the shell exported `GROQ_API_KEY=""`. `python-dotenv` does not overwrite variables that already exist, even empty ones.
- **Fix:** `load_dotenv(..., override=True)`, so `.env` always wins.
- **Lesson:** Same class as the OpenRouter 404. Before blaming the provider, check which config value the code actually read.

### 3. Supabase: password authentication failed
- **Exact error:** `FATAL: password authentication failed for user "postgres"` (pooler `aws-1-ap-northeast-2`, port 5432)
- **Hypotheses:** (1) Project paused after a week idle. (2) Wrong password. (3) Malformed URL.
- **Root cause:** The `[ ]` from the dashboard's `[YOUR-PASSWORD]` placeholder were left around the real password, so Supabase received them as part of it.
- **Diagnosis:** A script printed the user, host and port, plus only the password's length and whether it contained brackets. The secret itself never appeared.
- **Gotcha:** My first fix didn't stick, because the edit was unsaved in VS Code (the file's timestamp hadn't changed).
- **Fix:** Removed the brackets. **Result: PASS.**
- **Lesson:** Placeholder syntax in copied connection strings is part of the template, not the value. Check a file's modified time to confirm an edit was saved.

### 4. Secret redaction was missing from day0_check.py
- **Finding:** The progress notes said errors were redacted, but the script didn't do it.
- **Fix:** Added `redact()`, which hides env values ending in `_KEY`, `_TOKEN`, `PASSWORD` or `_DB_URL`, plus the password in Postgres URLs. The Supabase error above printed without the password.

### Free-tier limits (checked 2026-12-07)
| Provider | Requests/min | Requests/day | Tokens/min | Notes |
| --- | --- | --- | --- | --- |
| Groq (`openai/gpt-oss-120b`) | 30 | 1,000 | 8,000 | 200K tokens/day. Primary model |
| Groq (`openai/gpt-oss-20b`) | 30 | 1,000 | 8,000 | 200K tokens/day. Candidate small model for Day 24-25 routing |
| Groq (`qwen/qwen3.8-27b`) | 30 | 1,000 | 8,000 | 200K tokens/day. Different family, candidate judge |
| Groq (`meta-llama/llama-prompt-guard-2-86m`) | 30 | 14,400 | 15,000 | 500K tokens/day. Injection classifier, useful on Day 19 |

Source: Groq console → Settings → Limits, 2026-12-07. Limits are per model, so separate models have separate budgets.

**Planning impact:** requests are no longer the binding limit; tokens are. At 8K tokens/min, a RAG triage call of ~2-3K tokens allows only ~3 tickets/min, so the 300-ticket Day 24 run takes ~1.5-2 hours, and 200K tokens/day caps it at roughly 70-100 tickets per model per day. Keep the Day 3 request counter, and make it count tokens too.

### Day 0 status (2026-12-07)
- Passing: Groq, OpenRouter, DuckDB, Supabase.
- Failing: Gemini, `503 UNAVAILABLE` (high demand) again on 2026-12-07. Same as Nov 26: provider-side, not my key. Not needed until Week 3 (Day 17 schema mode, Day 23 judge); retry then or switch `GEMINI_MODEL`. If it is still failing by Day 23, use `qwen/qwen3.8-27b` on Groq as the different-family judge.
- Next: Day 0.5 (posting classifier on Groq).
## 2026-12-07 · Day 0.5: posting classifier

- **Run:** 11 postings, Groq `openai/gpt-oss-120b`. Role agreement 9/11; trap posting (11) correctly classed solutions_engineer.
- **Evidence verifier:** 1 paraphrased quote (05), corrected on retry; 0 unverified.
- **Bug:** decides/lives agreement showed 0/11. Root cause: labels were converted with `str(bool)` ("True") and compared with the model's "true". Fix: use `csv_bool()` on both sides. Lesson: a 0% or 100% score is a bug until proven otherwise.
- **Model failure pattern:** it treats travel as "lives in the field" (08, 09) and "shapes the roadmap" as "decides what to build" (05). Title and keywords beat duties. For the Day 54 market scan, add a prompt rule that occasional travel is not embedding and influence is not ownership, then re-measure.
- **Note:** Labels were drafted by Claude and reviewed by me, so agreement measures model vs reviewed labels.
- **Recording:** 59 s. To improve next time: <Pacing is slow, too many "eehhh"s gotta work on that>.

## 2026-12-08 · Day 1: Halden dataset

### Predictions (before running)
1. If 5% of the 10,000 customers are duplicate people with phone variants, how many unique people are there?
    The unique people should be around 9500. Because the rest of the 95% is unique excluding the duplicates
2. What share of the 25,000 tickets will have closed_at before opened_at, and how many tickets is that? From the table, the share is 2% amounting to 500 tickets
### Generation
- 6 tables plus duplicate_pairs answer key; deterministic (md5 identical across runs).
- Events: 119,017, avg 4.76 per ticket (Day 9's join-inflation bug will be ~4.8×, not 3.6×).
- Three iterations on the plan: (1) closed share was 14% because the event target
  was treated as hard; added remote-fix and cancel paths plus close_reason.
  (2) Reopens too rare (1.6%); tuned to 7.6%. Stopped there: realistic enough.
- Predictions: unique people 9500 vs 9,500; closed_at defects 500 vs 500 (2%).
### Hour 1 verification (independent counts vs DATA_CARD.md)

Script: `scripts/verify_day1.py` (DuckDB, every column read as text so type inference cannot hide defects).

**Prediction before running:** the un-normalised duplicate count will find 0 of 500, because every duplicate stores its phone in a different format (+91-, leading 0, or a space), so as raw text no two rows match.

| Check | Card | My query | Match? |
| --- | --- | --- | --- |
| Duplicate customer rows (phone normalised to last 10 digits) | 500 | 500 | Yes |
| Duplicates, phone NOT normalised | n/a | **0** | n/a |
| Null email | 300 | 300 | Yes |
| Null serial_no | 480 | 480 | Yes |
| purchase_date formats (DD/MM/YYYY / YYYY-MM-DD / DD-Mon-YY) | 4,011 / 3,926 / 4,063 | 4,011 / 3,926 / 4,063 | Yes |
| Ticket status not in clean vocabulary | 2,500 | 2,500 | Yes |
| closed_at before opened_at | 500 | 500 | Yes |
| tech_notes containing a phone | 1,563 | 1,563 | Yes |
| Event status values not clean | 10,652 | 10,652 | Yes |

**Finding:** a naive `COUNT(DISTINCT phone)` finds 0 of the 500 duplicates, because every duplicate stores its phone in a different format. Without normalising first, Halden would report a clean customer base. Normalise before you count, then check the count against something independent.

**Caveat:** all 9 checks match, but both the generator and these queries were written with AI help from the same spec, so they could share a blind spot. Day 8 re-tests duplicates against the `duplicate_pairs.csv` answer key and a hand-labelled sample.

**What I learned:** Raw data looks clean and ready to work on. But it should always be sanitised. The un normalised count was zero but the actual duplicate count was 500. 

### Hour 2: context diagram and data ownership

- **Artifacts:** `decisions/day01-context.png` (C4 Level 1) and `decisions/day01-data-ownership.md`.
- **Key finding:** three systems create customers (CRM, distributor DMS, call centre) with no shared ID or phone format. This is the root cause of the 500 duplicate customers.
- **Ownership decisions:** CRM owns customers and registrations; DMS owns technicians. Ticket ownership is split: CRM until assignment, then DMS for field-work fields.
- **Conflict found:** with the DMS owning ticket status but syncing nightly, a customer can be told a status that is up to a day old, and a nightly file could overwrite a newer agent update. Proposed fix: version check plus an "as of" timestamp (Day 5 pattern). Not yet validated with the client.
- **Diagram review:** first version missed that Finance Excel is two-way (agents read goodwill exceptions from it) and didn't mark which systems create customers. Fixed in v2. Known gaps: no frequency on CRM, WhatsApp and finance arrows; no legend.
- **Small bug:** saving the PNG as `decisions/day01-context.png` from a Mac save dialog created a file called `decisions:day01-context.png` in the repo root. macOS treats `/` in a file name as part of the name. Pick the folder in the dialog instead.

### Day 1 status
Done.

## 2026-12-09 · Day 2: hostile mock CRM API

### Prediction (before building)
- **Question:** with random 500s on 10% of requests, what's the chance a no-retry client syncs all 25,000 tickets (250 pages) with zero errors?
- **My answer:** ~0%. Each page succeeds 90% of the time, so all 250 succeed with probability 0.9^250 ≈ 4 × 10⁻¹² (about 1 in 280 billion). Adding 503s at 5% makes it worse (0.85^250). And the 30 requests/min rate limit guarantees 429s for any client that doesn't throttle itself.
- **Takeaway:** small per-request failure rates compound into near-certain failure over a long job. Retries and throttling are mandatory. Day 3 tests this.
### Build
- Bug while testing: cursor pagination returned 400 "Invalid cursor". Root cause: copy-paste truncated the cursor in Bruno; a second attempt via terminal failed because bare `python3` is Apple's stub without Command Line Tools (Day 0 issue #3), so the cursor came back empty. Fix: extract it with `uv run python`. Lesson: when a token fails, check the exact bytes that were sent before blaming the server.
- Also fixed: new tickets defaulted to status "OPEN", which is outside the 8-status vocabulary and would have polluted the answer key. Now "new".

### Hour 2: offset-pagination bug

**Setup:** page through 10,000 customers with page numbers (100 per page, newest first). After page 10, insert 50 new customers via a second API key. Server run with chaos off (CHAOS_500=0, CHAOS_503=0, LATENCY_MS=0), so only the pagination bug shows. Script: `week01-integrations/experiments/offset_bug.py`.

**Predictions (before running):**
1. Seen twice: 50. The new customers land on page 1 (newest first), pushing every existing record down 50 places, so page 11 starts with the last 50 records of page 10.
2. Missed entirely: the 50 new customers. They land on pages already read, and the sync never goes back.
3. Existing customers skipped: 0. Inserts only push records down. Deletes would push them up and silently skip real customers, which is the more dangerous case.

**Results:**
- Rows received: 10,050 · Distinct customers seen: 10,000
- Seen twice: 50 · New customers never seen: 50 of 50
- Predictions right? Yes, all three (no existing customer skipped).

**Takeaway:** Offset pagination fails silently on data that changes during the sync: row count went up, so it looked complete, while every new record was missed. Detect by comparing distinct IDs with the source; fix by paging on a stable key (cursor or updated_since) instead of position.

- **ADR-001 written** (`decisions/ADR-001-pagination.md`): cursor for the full copy, then `updated_since` with a 5-minute overlap for changes; upsert by `ticket_id`, keeping the highest `version`. Customers (page numbers only) get a distinct-count check against the server's total after every run.
- **Learned:** I'd asked the API owner for a stable sort key and `updated_since`, which is right for ongoing syncs. For the one-off backfill of 2.1 million historical tickets, a snapshot export is the better ask (Day 3).

### Day 2 status
Done.

## 2026-12-10 · Day 3: sync client that survives

### Step 1: naive client
**Prediction:** crashes around page 6–7 (1 in 7 requests fails, so ~7 requests on average before the first failure). Most likely error: 500 (twice as common as 503). 429 is unlikely to come first, since the client is almost certain to hit a random failure before its 30th request.

**Result:** crashed on page 11 (10 pages, 1,000 tickets stored) with `httpx.HTTPStatusError: Server error '500 Internal Server Error'` from `raise_for_status()`.
**Hypothesis:** a random server error (the mock's 10% CHAOS_500), not a bug in my client: the same request would likely succeed if retried. The client has no retry, so one transient failure kills the whole sync, and with no saved cursor a re-run starts from page 1.
**Prediction check:** error type right; page later than my estimate of 6–7, but within the random range.

### Step 2: retries with backoff
**Prediction:** random 500/503s are now survived. The client still sends as fast as it can, so after ~30 requests (~30 s) it hits 429, which lasts ~30 s. Six retries wait at most ~31 s in total (~15 s on average), so it most likely exhausts its retries and crashes with a final 429 around page 30.

**Result:** crashed on page 54 (5,300 tickets stored) with a final `429 Too Many Requests` after 6 attempts.
- Survived 7 random errors (500 ×5, 503 ×2), each on the first retry. Retries fixed random failures.
- First 429 burst at page 24 (~30 requests), survived only because the 5th random wait happened to be 11.8 s. Died at page 54 when the five random waits summed to only ~12 s.
- **Root cause:** the client guesses how long to wait. The server says exactly how long in `X-RateLimit-Reset`, and the client ignores it. And it never slows down before hitting the limit.
- **Prediction check:** right on the final error; first 429 came at page 24, earlier than my ~30, and the client got further (54) because survival is random.
- **Also:** 5,300 tickets were stored, but a re-run starts from page 1. Needs a checkpoint (step 5).

### Steps 3 + 4: obey server waits, throttle to 25/min
**Prediction:**
1. Finishes. Throttling doesn't speed it up (the rate limit caps throughput either way); it removes the gamble of random waits during 429 bursts.
2. ~11.5 min (250 pages × 1.15 for retries ≈ 288 requests ÷ 25/min), a bit more for re-reads.
3. More than 250 pages, ~255–265: ~120 tickets/min change during a ~12 min sync, and changed tickets jump past the cursor, so ~700 already-read tickets get read again. COUNT(*) still 25,000 because of the version upsert.

**Result:** full sync completed: 258 pages in 12.1 min, 25,743 rows received, COUNT(*) = COUNT(DISTINCT ticket_id) = 25,000.
- Retries: 500 ×27, 503 ×10 (~12.5% of ~295 requests), all survived. **Zero 429s**: throttling at 25/min prevented them entirely.
- 743 tickets re-read because they changed mid-sync and jumped past the cursor; the version upsert stored each once.
- Token wait 320 s (~5 of 12 min): the cost of never being refused.
- **Prediction check:** all three right (finished; 12.1 vs ~11.5 min; 258 pages vs 255–265; 743 re-reads vs ~700).
- **Lesson:** retries handle random failure; only throttling handles a rate limit. Obeying the server's wait headers stops the client from gambling.

### Step 5: checkpoint and resume
**Prediction:**
1. Second run starts at ~page 101: the first page not fully committed (100 if Ctrl+C lands mid-request), never page 1.
2. COUNT(*) still 25,000. Updates during the run change versions, not ticket_ids, and the upsert replaces them; only newly created tickets would raise the count.

**Test A (kill the client at page 100):** re-run printed "resuming from checkpoint after page 100" and continued at 101. Final: COUNT(*) = 25,000, COUNT(DISTINCT) = 25,000, pages = 258 (same as an uninterrupted run, so the kill cost 0 extra pages). Second run: 158 pages, 8.1 min. Client obeyed a 503's Retry-After (waited 3.5 s).

**Test B (kill the server, restart, resume):** resumed after page 49 and finished with no error, but COUNT(*) = 17,041: 7,959 tickets (32%) silently missing.
- **Root cause:** the mock keeps data in memory, so the restart rolled every ticket back to its original updated_at. After hours of churn, most tickets had moved past the cursor; after the rollback, ~8,000 landed behind the saved cursor and were never read. Real-world equivalent: source restored from backup or failed over to a stale replica, which invalidates checkpoints.
- **My first test was invalid:** --reset kept test A's tickets, so the count showed 25,000 and hid the loss. Fixed by testing on an empty table.
- **Fix:** reconcile local count against the server after every sync; mismatch → alert and full re-sync.
- **Side finding:** the 503s while the server was down came from a local proxy (http_proxy=127.0.0.1:3128), because no_proxy lists 127.0.0.1 but not "localhost". Client now uses 127.0.0.1.
**Fix verified (2026-12-10):**
- Clean sync with `--full`: 258 pages, 12.5 min, 25,000 tickets, reconciliation OK.
- Test B repeated on an empty table: server killed at page 51 → client now reports `ConnectError: Connection refused` (proxy bypassed via 127.0.0.1). Resumed after page 50, finished with no error, but **reconciliation FAILED: missing 1,225 tickets**, exit code 1. Silent loss is now a loud failure.
- **Lesson:** a checkpoint makes a sync resumable, not correct. Any time the source can be rolled back (backup restore, failover), verify the result against the source. Count check is the cheap first defence; it catches missing rows but not swapped ones (an ID or checksum comparison would).
### Step 6: LLM budget counter
- `src/halden_fdpm_lab/llm_budget.py`: per-provider, per-day request and token counter in `data/llm_usage.duckdb`, with limits from Day 0 (OpenRouter 50/day; Groq gpt-oss 1,000 req and 200K tokens/day). `check()` refuses a call that would exceed the daily limit; demo refused the 51st OpenRouter request.
- Per-minute limits recorded but not enforced (pacing belongs in a token bucket, as in the sync client). 80% warning not yet seen; verify in Week 3.

### Hour 2: backfill plan
- `decisions/day03-backfill-plan.md`: primary = one-time bulk export over SFTP (point-in-time, so no drift or rollback risk); fallback = off-hours API over 2-3 nights; pilot starts on the last 90 days via API (~1 hour) without waiting.
- Used measured numbers (~21 pages/min → ~17 h for 2.1M) instead of the 11.7 h estimate.

### Day 3 status
Done.

## 2026-12-10 · Day 4: idempotency under partial failure

### Step 1: predictions (before building)
**Setup:** 500 ticket creates. Chaos as on Day 3 (10% 500s, 5% 503s), plus 5% of creates save the ticket and then hang 30 s. Client times out at 10 s, retries up to 6 times, throttled to 25/min.

| # | Question | My answer | Verdict |
| --- | --- | --- | --- |
| 1 | When a request times out, did the create happen? | Yes, it happened; the client just wasn't told. | **Wrong.** |
| 2 | Which failures create a duplicate when retried: 500, 503, 429, timeout? | 429 | **Wrong.** |
| 3 | How many duplicates after 500 creates? | 25 (5% of 500, one extra ticket per hang) | **Right.** |
| 4 | Would the Day 3 count check catch them? | No. Each duplicate is a separate record, so the count mismatch is 0. | **Right conclusion, reason incomplete.** |

**Corrections:**
1. **Unknown.** A timeout means no reply, not no action. The request may never have arrived, may have failed before saving, or may have saved with the reply lost. The client can't tell these apart, so it must assume the create *might* have happened.
2. **Only the timeout.** The mock rejects 429s (rate-limit check) and its 500/503s (chaos) before the handler runs, so nothing is saved and a retry is safe. Real-world caveat: a 500 can come *after* a commit (e.g. the response serialiser crashes), so a real client treats 500 as "maybe happened" too. Only clear refusals (400, 401, 429) are safe to retry blindly.
3. **~26, range ~20-30.** 5% of 500 is 25, with a binomial spread of about ±5, plus ~1 more because a retry can itself save-and-hang and create a third copy.
4. **The duplicates are in the source.** The server really holds ~525 new tickets and the sync copies them faithfully, so local and server counts agree. Reconciliation proves the copy matches the source, not that the source is right. Catch it with the client's own ledger (meant 500, server has 525) or a natural-key check (same customer + issue within minutes, Day 8).

**Lesson so far:** "did it happen?" has three answers: yes, no, unknown. Retry logic must be safe for "unknown".

### Step 2: duplicates (build + 20-create smoke test)
**Built:** `CHAOS_HANG` in the mock (5% of `POST /v1/tickets` save the ticket, then hang 30 s before replying) and `week01-integrations/create_client.py` (Day 3 retry policy, 10 s timeout, 6 attempts; each create labelled `day4 <run> #<n>` in tech_notes).

**Smoke test (20 creates, run 231720):**
- Client's view: 20 intended, 20 "created", 0 gave up. Retries: 500 ×3, ReadTimeout ×1.
- Server's view: 25,000 → 25,021 (+21). 20 distinct creates found, 0 missing, 1 duplicated: `#0011`, 2 copies.
- The 3 random 500s created nothing extra (they fire before the save). Only the timeout duplicated.

**Trace of #0011:**
- **Server:** saved the ticket, then hung for 30 s. As far as it knew, the create had succeeded.
- **Client:** heard nothing for 10 s, got a `ReadTimeout`, and treated it like any other transient failure. It retried, the retry succeeded, and it recorded one ticket.
- **Result:** two tickets for one complaint. The client's summary said "20 of 20 created", so no client-side check would have noticed. Only the server's count showed it.
- **Why the retry was reasonable but wrong:** retrying a timeout is right for a read (Day 3) and for a create that never arrived. The client can't tell "never arrived" from "saved, reply lost", and the retry policy assumed the first.

### Step 2 (cont.): full run (500 creates, no idempotency)
- Client's view: 500 created, 0 gave up. Retries: 500 ×58, 503 ×40, ReadTimeout ×36.
- Server's view: +536 tickets (25,021 → 25,557). 36 creates saved twice; 0 missing.
- **36 timeouts = 36 duplicates, one each.** 500s and 503s caused none, because the mock rejects them before saving. A timeout means "saved, but no reply".
- Prediction (25) vs actual (36): ~536 save attempts (retries included) × 5% ≈ 27; 36 is within random variation.
- **Lesson:** the client reported total success while the server held 36 duplicates. You can't tell from the client side whether a timed-out create happened, so retrying writes is unsafe without idempotency.

### Steps 3-4: predictions (100 creates, CHAOS_HANG=0.2)
| Mode | My answer | Corrected |
| --- | --- | --- |
| No key | ~25 duplicates | ✓ ~25: 20 hangs + retries that hang again (~4 + ~1) |
| Random key per attempt | fewer | ✗ same as no key (~25): a key that changes every attempt is never seen twice |
| Business key | 0 | ✓ 0 duplicates, ~25 server replays |
| Same batch re-run | as many as requested | ✗ 0 new: all 100 keys already stored → 100 replays. Unless the server restarted (in-memory keys) or >24 h passed (expiry) |

### Steps 3-4: results (100 creates each, CHAOS_HANG=0.2, one server session)
| Run | Mode | Predicted | Actual | Server tickets | Time |
| --- | --- | --- | --- | --- | --- |
| 1 | No key | ~25 extra | 15 extra across 12 creates (3 had 3 copies) | 25,000 → 25,115 | 8.1 min |
| 2 | Random key per attempt | ~25 extra (corrected) | 18 extra across 14 creates (18 ReadTimeouts; one create had 4 copies) | 25,115 → 25,233 | 8.6 min |
| 3 | Business key, batch-A | 0 extra, ~25 replays | 0 extra, 19 replays (19 ReadTimeouts) | 25,233 → 25,333 | 9.3 min |
| 4 | Same batch re-run | 0 new, 100 replays | 0 new, 100 replays | 25,333 → 25,333 | 5.9 min |

- **Extra tickets = timeouts, every time.** Run 1: 15 ReadTimeouts, 15 extra tickets. 500s and 503s added nothing, as on Step 2. A create with 3 copies is one whose retry hung too.
- **Run 1 was a low draw, not a broken setting.** 15 of 115 saves hung (13%). Expected ~23 ± 4 at 20%, ~6 at the default 5%, so the setting took.
- **A random key per attempt protected nothing.** Run 2: 18 ReadTimeouts, 18 extra tickets, as bad as no key. Each retry carried a key the server had never seen, so it was a brand-new create. Where the key is made matters more than having one.
- **Business key: replays = timeouts.** Run 3 had 19 ReadTimeouts and exactly 19 replays. Every timed-out create was retried with the same key, found already saved, and returned without creating anything.
- **Re-sending a whole batch is safe.** Run 4 sent all 100 again: 100 replays, 0 new tickets. Caveat: keys live in server memory for 24 h; a server restart or expiry would turn the re-run into 100 new tickets.
- **Run 4 was faster (5.9 vs ~9 min)** with no ReadTimeouts at all: a replay returns before the hang, so only first-time creates can hang.
- **Visible without the server count:** in run 1 the ticket IDs skip (#0017 = TKT025018, #0018 = TKT025021). The skipped IDs are the copies the client never heard about.

**Lesson:** an idempotency key only works if it identifies the *intended action* and stays the same across every retry and every re-run. Make it once, from business fields, outside the retry loop. A key made per attempt is just noise.
### Hour 2: ADR-002
- `decisions/ADR-002-idempotency.md`: key = distributor_id + DMS job ID (not invoice + issue, which would swallow a genuine repeat complaint); permanent, stored on the ticket as a unique column; same key + different content → reject a create (exception queue), accept an update only if newer.
- Promise to the client: at-least-once delivery + idempotent processing = effectively once. Never "exactly once".
- Stress-tested the create-vs-update rule and added guards 4a-4d: identity check (a reused job ID must not overwrite another customer's ticket), row-level timestamps for "newer", insert-and-let-the-constraint-decide (no check-then-act race), updates limited to DMS-owned fields.

### Day 4 status
Done. Next: Day 5, webhooks that lie.
## 2026-12-14 · Day 5: webhooks that lie

**Setup:** emitter in the mock (HMAC-signed `ticket.updated` events, 10 s timeout, 3 retries reusing `event_id`), naive receiver on 127.0.0.1:8001 (no signature check, no dedupe, no version check; one "WhatsApp message" row per event), `compare.py` checks receiver vs server. Kept everything local: no ngrok, because a public tunnel into a work laptop needs employer approval.

### Predictions (naive receiver)
| Failure | My prediction | Detail |
| --- | --- | --- |
| a. Every event delivered twice | Status fine, messages doubled | Setting the same status twice is harmless; the side effect (customer message) is not |
| b. Out of order | Final status wrong | An older event arriving last overwrites a newer status (closed → in_progress) |
| c. 5% bad signatures | Nothing visible, security hole | Test events carry real data, so statuses look fine; a real forged event would be applied the same way |
| d. Handler takes 12 s, sender times out at 10 s | Duplicates and a growing backlog | Each event applied up to 4 times, and the sender still records it as failed; one worker at ~47 s per event can't keep up |

### Results (naive receiver)
Each test: fresh receiver database, churn off (`CHURN_EVERY_S=0`), API chaos off, one failure dial at a time. `compare.py` checks receiver vs server; `/admin/webhook_stats` gives the sender's view.

| Test | Events / tickets | Sender's view | Status differs | Version behind | Messages | Duplicate messages |
| --- | --- | --- | --- | --- | --- | --- |
| 0. Baseline | 200 / 40 | 200 delivered | 0 | 0 | 200 | 0 |
| a. Every event twice | 200 / 40 | 400 delivered | 0 | 0 | 400 | 200 |
| b. Shuffle 5 | 200 / 40 | 200 delivered | 0 | 0 | 200 | 0 |
| b2. Shuffle 20 | 200 / 5 | 200 delivered | **4 of 5** | 4 | 200 | 0 |
| c. 5% bad signatures | 200 / 40 | 200 delivered, **13 bad-sig accepted** | 0 | 0 | 200 | 0 |
| d. Handler 12 s | 10 / 5 | **0 delivered, 10 dead** (40 attempts, 30 retries) | 0 | 0 | 40 | 30 |

**What each test showed:**
- **Baseline:** clean (0 differences, exactly 1 message per event), so later results come from the failure under test.
- **(a) Duplicates:** data correct, every customer messaged twice. Only counting messages per `event_id` showed it; a status check passed. Matched prediction.
- **(b) Out of order:** the first run (buffer 5, 40 tickets) showed 0 mismatches. The shuffle was confirmed on, but mixing 5 events across 40 tickets rarely put a ticket's *last* event behind an older one: a test that can barely fail proves nothing. Re-run stronger (buffer 20, 5 tickets): **4 of 5 tickets wrong** with every event delivered once and no errors. TKT019770: server "closed", receiver "new". TKT023453: server "assigned" (reopened), receiver "closed", so no technician would be sent. Every wrong ticket held a lower version than the server. Matched prediction.
- **(c) Bad signatures:** `compare.py` fully clean, yet 13 events with invalid signatures were accepted. No data check can detect a forged event; only signature verification can. Matched prediction.
- **(d) Slow handler:** sender and receiver disagree completely. Sender: 0 delivered, 10 dead, so it would raise an alarm or disable the endpoint. Receiver: applied every attempt, 40 messages for 10 changes. 10 events took ~8 min (one worker, ~47 s per event). A snapshot 20 s in showed 9 of 10 changes not yet received and the one seen ticket already behind the server (closed v10 vs new v11). Matched prediction.

**Mistakes in my process:**
- Checked `queue_size` on `/health`, which doesn't report it; the right endpoint is `/admin/webhook_stats`. Results still valid (every event's messages arrived before comparing).
- Ran `compare.py` for (d) before delivery finished; the tool's "deliveries still pending" warning flagged it.
- Started a second receiver on a database another receiver already held: DuckDB allows one writer per file ("Conflicting lock is held", PID shown). Stopped the old one first.

### Summary: what the naive receiver gets wrong
| Failure | What broke | Visible in a status check? | Fix |
| --- | --- | --- | --- |
| a. Duplicates | Customer messaged twice | No | Skip `event_id`s already processed |
| b. Out of order | Final status wrong (4 of 5) | Yes | Apply only if version is higher than stored |
| c. Bad signatures | Forged events accepted | No | Verify HMAC signature; reject timestamps older than 5 min |
| d. Slow handler | Duplicates ×4; sender marks every event failed | No | Reply `202` at once, save to an inbox table, process afterwards |

**Lesson:** only one of the four failures shows up as wrong data. The other three (doubled messages, forged events, a sender convinced you're down) are only visible in events and side effects, so a webhook receiver needs checks on those, not just on final state.

**Next:** build receiver v2 with all four fixes, then the Day 5 deliverable: 1,000 events with every failure on at once, and the receiver must match the server exactly.

### Fixes: receiver v2
- `webhooks/receiver_v2.py`: verify HMAC + 300 s timestamp window (generic 401, reason logged only); save to an inbox keyed by event_id (ON CONFLICT DO NOTHING) and reply 202 at once; background worker applies an event only if its version is higher, and sends a message only when it applies.
- **Test d2 (12 s handler, 10 events):** sender 10 delivered, 0 dead (v1: 0 delivered, 10 dead); 10 messages (v1: 40). Trade-off: the receiver answers instantly but its data lags until the inbox drains (~2 min here). Ran compare.py too early once; it showed 3 tickets behind until the inbox emptied.

### Deliverable: all failures at once (v2)
Dials: duplicates on, shuffle 20, 5% bad signatures. Emit ran 4 times by accident → 4,000 events, 8,000 deliveries, 391 tickets.
- Sender: 8,421 attempts, 8,000 delivered, 421 retries = 421 bad-signature attempts (5.0%), **0 dead**.
- Receiver vs server: **0 status differences, 0 versions behind or ahead, 0 duplicate messages** (3,922 messages, 3,922 distinct events).
- ~78 stale events skipped by the version check, so no customer was sent an out-of-date status.
- **Lesson:** each fix maps to one failure: signature → forgeries, inbox key → duplicates, version check → ordering, 202 + worker → timeouts. Rejecting a bad signature (instead of a silent 200) let the sender retry, so no genuine event was lost.
- **Known gap:** an event that always fails in the worker loops forever and blocks the queue. Needs an attempt cap and a dead-letter table (ADR-003).

### Hour 2
- Diagram: `decisions/day05-webhooks-polling.png` (+ editable `.excalidraw`; Day 1 source saved as `day01-context.excalidraw`).
- ADR-003: webhooks (receiver v2) for speed + reconciliation every 15 min (5 min in pilot week 1) for truth; ~1-2 API requests per run. Webhook spec requirements: event ID + version, signing + timestamp, retry schedule, replay endpoint. Poison events: 5 attempts then dead-letter (known gap in v2).

### Day 5 status
Done. Next: Day 6, n8n.

## 2026-12-16 · Day 6: n8n orchestration

### Predictions
| Question | My answer | Corrected |
| --- | --- | --- |
| Does the CRM know the WhatsApp send failed? | No: it gets no reply | No, but because it gets an immediate 200 from n8n's webhook node before the workflow runs. A real non-reply would make it retry (Day 5 test d). |
| Where would anyone find out? | Application logs | Only n8n's Executions list (if someone looks, and if not pruned), an error workflow that alerts a human, or the customer calling in. ADR-003 reconciliation can't see it: it checks ticket data, not side effects. |

- n8n would not start on Node v26 (exit code 1, no error message; the log ended on npm deprecation warnings). `npx n8n > file` also hung on its "Ok to proceed?" prompt until run with `--yes`. Fix: installed Node v22 LTS. Lesson: tools lag behind the newest runtime; use the LTS version, and when a program dies silently, suspect the runtime version.

### Build
- Node.js v26 wouldn't run n8n (exit 1, no message); installed v22 LTS. `npx n8n > file` also hung on "Ok to proceed?" until `--yes`.
- Mock additions: `GET /v1/customers/{id}`; `POST /admin/bsp/send` (WhatsApp stand-in: header ≤ 60, body ≤ 1,024 characters, `BSP_FAIL_RATE` dial).
- Workflow `Halden P1 WhatsApp`: Webhook → look up ticket → If priority = high → look up customer → Code (build message) → POST to BSP stand-in. Error workflow `Halden error log` (Error Trigger → Code). Exported to `week01-integrations/n8n/`.

### Bugs found while building
- 401 on the lookup: header value left empty; URL had no ticket ID because the node had no input data. Fix: fill the value; pin the Webhook node's test data.
- 422 from the BSP: `$('HTTP Request')` pointed at the wrong node, so ticket_id was `undefined`; n8n dropped the field from the JSON. Fix: read ticket_id from the Webhook event. The message text read "your service request undefined": only the missing-field check stopped it reaching a customer. Nothing in the workflow checks content.

### What n8n does not do by default (measured)
- **No signature check:** a hand-made, unsigned event with an invented version ran the whole workflow.
- **No idempotency:** running the workflow twice on one event sent the customer the same WhatsApp twice.
- **Success before work:** with BSP_FAIL_RATE=1.0, 20 events → CRM saw 20 delivered, 0 dead; the one high-priority message failed after 3 retries; the only trace was one error-workflow record. ADR-003's reconciliation can't catch it either: it checks ticket data, not messages sent.

### Prediction check
Both right in conclusion. The CRM doesn't know, but because it got an immediate 200, not because it got no reply. Found out only via the error workflow or the customer, not "application logs" in general.

### Hour 2: build vs iPaaS (revised after review)
- First recommendation: n8n for the pilot, Halden's MuleSoft by day 90. Challenged it: n8n's speed disappears once made safe (four checks + crash safety = code in a less testable place); two platforms in 90 days = build twice; messaging in one client's middleware is a one-off; my comparison was unfair (unhardened n8n vs hardened v2) and missed licence terms and delivery vs sending.
- Revised (`decisions/day06-build-vs-ipaas.md`): FastAPI worker as a Copilot component + configurable triggers and templates; roll out to one distributor's customers first; track BSP delivery receipts; messaging stays in the product at day 90; n8n for prototyping flows with Halden's team.

### Day 6 status
Done. Next: Day 7, Week 1 Definition of Done.

## 2026-12-16 · Day 7: Week 1 Definition of Done (chaos test)

### Prediction: which check is most likely to fail at 30% API errors?
- **Phase A (sync):** a page gives up after 8 failed attempts: 0.3⁸ ≈ 0.00007 × ~300 requests ≈ **2%**.
- **Phase B (500 creates):** each attempt fails 33.5% (30% errors + 5% hangs of the rest); 6 attempts: 0.335⁶ ≈ 0.0014 × 500 ≈ 0.7 expected give-ups → **~50%** chance at least one create gives up. **Most likely failure: Phase B "0 missing".**
- **Phase C (webhooks):** ~0; API chaos doesn't apply, and v2 already passed dup + shuffle + bad signatures together.
- **Hidden case:** a give-up whose last attempt hung was actually saved (hangs happen after the save): "gave up" doesn't mean "not created".
- **Mitigation:** business keys make a re-run safe, so the test re-runs the batch once if anything is missing.
### Build
- `scripts/chaos_test.py` (+ `Makefile` target `chaos-test` for machines with make; this Mac has no Command Line Tools, so run it with `uv run python scripts/chaos_test.py`). Starts the mock and receiver v2 itself, runs phases A-D, writes `results.md` to `week01-integrations/chaos_runs/<run>/`, exits 1 on any failure; `--phases` re-runs selected phases.
- Mock: `POST /admin/churn?every_s=N` to switch churn off for Phase C. `sync_client.py`: `SYNC_DB` env so each run uses a fresh database and no old checkpoint can make the test pass.
- Phase B re-runs the same batch once if anything is missing (business keys make that safe); first-run give-ups are always reported.
- Settings: CHAOS_500=0.2, CHAOS_503=0.1 (30% API errors), CHAOS_HANG=0.05, churn every 10 s, webhooks duplicated + shuffle 20 + 5% bad signatures.

### Result (run 20261216-222007, 57.3 min): 16 of 16 checks pass after the Phase D fix
- **Phase A (sync with a forced kill):** first sync interrupted (SIGINT) at page 50; re-run printed "resuming from checkpoint after page 50" and exited 0 with reconciliation OK; COUNT = DISTINCT = server = 25,000. Survived 63 × 500 and 23 × 503.
- **Phase B (500 creates):** 500/500 on the server, 0 duplicates, 0 missing, 0 give-ups; no re-run needed. Server grew exactly 25,000 → 25,500.
- **Phase C (webhooks):** 15,120 deliveries drained in 2.5 min; 0 status differences, 0 versions behind or ahead, 0 duplicate messages, 0 dead events.
- **Phase D (ADRs committed):** failed on the first run: `git` on this Mac is Apple's stub (xcrun error, no Command Line Tools); I commit with GitHub Desktop, which bundles its own git. Fixed: the script falls back to GitHub Desktop's git. Re-run with `--phases D`: PASS (ADR-001, 002, 003 tracked).

### Prediction check
- Phase A (~2% risk): passed, as expected.
- Phase B (~50% chance of at least one give-up): 0 give-ups this run; the coin landed well. The re-run stays as protection.
- The check that actually failed was one nobody predicted: the environment (git), not the logic. A harness should fail with a clear message, and this one did.

### CTO recording
- 3-minute explanation for Halden's CTO: "Why your tickets won't duplicate, and what happens when your API goes down." Length: 2 min 53 s (inside 3 min).
- Went well: all five points landed (the worry, API failures with proof, no duplicates with proof, at-least-once + 15-min check, the ask).
- To improve next time: stuttered a lot. Same theme as Day 0.5 (fillers, pacing). Drill: pause instead of filling; know the first sentence of each point by heart; one practice run before recording.

### Week 1 status
**Complete.** All Definition of Done checks pass: chaos test 16/16, ADR-001 to ADR-003 committed, CTO recording done. Next: Day 8, Week 2 (staging → clean → mart in DuckDB).

## 2026-12-18 · Day 8: clean the mess (staging → clean → mart)

### Prediction (entity resolution, before lowercasing)
- **Mine:** uppercase → merged; initials → review; shortened name and typo → missed. Lowest: shortened name (looks like a new name).
- **Reasoning check:** Jaro-Winkler compares exact characters and rewards a shared beginning. It doesn't understand names, and 'a' ≠ 'A'. So uppercase likely scores lowest (~0.4-0.5, missed); a one-letter typo scores ~0.97 (auto); a shortened first name is a prefix of the full one (review or auto).
- **Forecast:** auto ~200-250, review ~100-150, missed ~125 (uppercase); recall ~75% before lowercasing.

### Build (run 1: raw names, no lowercasing)
- `week02-data/`: run.py + 19 SQL files (stg → cln → er) into halden.duckdb; `run.py --report`.
- **Clean layer matches the answer key exactly:** rows in = out in every table; 0 unparseable dates (4,011 / 3,926 / 4,063; 1,412 ambiguous DD/MM dates parsed day-first); 0 unmapped statuses (2,500 tickets, 10,652 event values remapped); 500 closed_at-before-opened_at flagged.
- Added 20 hand-made **hard negatives** (different people, same phone), because the generated data has none, so precision was 100% by construction.

### Entity resolution, run 1 (raw names)
- Blocking on phone_key: all 500 true pairs were candidates (0 blocking misses).
- auto 228 / review 60 / ignore 212 → recall 45.6% (57.6% incl. review). Precision 100% on true pairs.
- By name variant: typo 100% auto; short_first 79% auto; **initial 0% auto** (avg 0.75); **uppercase 0%** (0.35-0.58: 'a' ≠ 'A').
- **Hard negatives: 9 of 20 different people auto-merged.** Arjun/Arun Reddy 0.976; Prakash Nair father/son 1.000.
- **Prediction check:** my uppercase reasoning (mis-ranked as "merged") was wrong; Claude's forecast was right on typo, short and uppercase, but wrong on initials (forecast near 0.92; actual 0 auto, 92 missed) and on overall recall (75% vs 45.6%).
- **Lesson:** names alone can't separate duplicates from family members. Lowering the threshold to catch initials would merge more real people.

### Prediction, run 2 (normalised names: lowercase, no dots, single spaces)
- Uppercase: fixed. ✓ Identical after lowercasing → 1.000 → all 120 auto; recall ~45.6% → ~70%.
- Initials: not helped. ✓ Mostly; the first name is replaced by a letter, a content change, not formatting.
- 9 false merges: change. ✗ Likely unchanged: hard negatives are already in the same case and punctuation, so normalising changes both names identically.

### Hour 2: ADR-004
- `decisions/ADR-004-entity-resolution.md`: false merge = privacy incident, false split = duplicate message, so auto-merge needs phone + name ≥ 0.92 + a second match (same email or shared product serial). Initials and 0.80-0.92 go to review (call-centre team lead, 5 working days). Merges reversible (master_id + audit, never delete). Weekly: precision on 100 hand-labelled auto-merges (≥ 99%), review queue size/age, recall on confirmed duplicates.
- Expect fewer auto-merges and a bigger review queue under the new rule; re-measure (run 3) before a pilot.

### Day 8 status
Done. Next: Day 9, SQL that answers money questions.

## 2026-12-19 · Day 9: SQL that answers money questions

### Predictions
1. **Join bug:** total inflates ~4.76×: joining tickets to events copies each ticket's row once per event, so its repair cost is summed once per event. Refinement: leakage covers only serviced tickets, which have more events than average (cancelled tickets have 2), so the ratio there may be ~5-6×.
2. **Leakage share:** ~35% of tickets opened after the warranty expired.

### Results
- **01 close hours:** median ~200 h (~8 days) per distributor (Nov 2026); P90 450-790 h. 14,768 tickets in scope (3,598 cancelled, 405 flagged excluded).
- **02 first-time fix:** ~92.0% (headline, any reopen within 30 days of first resolve/close) vs 91.9% literal; difference 0.07 pts (176 reopens after resolved). 2,566 censored (closed in last 30 days).
- **03 repeat failures:** 30.5% within 90 days. Suspicious: likely a generator artefact (25,000 tickets randomly over 12,000 registrations), not a Halden finding.
- **04 leaderboard:** 242 technicians tied at 100% on 10-23 tickets. Small samples make the ranking meaningless; needs a minimum volume or confidence intervals.
- **05 episodes:** 22,538 episodes over 6,363 customers (6,493 before merging); median episode 6.3 days.
- **06 leakage (upper bound):** 2,552 of 14,520 serviced tickets out of warranty (17.6%) → max ₹66.5 lakh over the data period; even across distributors (6-8% each).

### The bug (06_leakage_BUGGY)
- Joining leaked tickets to events before summing: 2,552 → 16,283 rows; **₹4.24 crore vs ₹66.5 lakh (6.38×)**. Row-count assertion caught it.
- Also **reordered the ranking** (DIST01 4th → 9th, DIST12 10th → 4th): the bug would blame the wrong distributors, not just overstate the total.

### Prediction check
- Join bug ~4.76× (refined 5-6×) vs **6.38×**: leaked tickets are serviced ones with long event histories.
- Leakage share 35% vs **17.6%**.

### Hour 2: metric contract
- The dispute, measured on the same 13,934 tickets: technician sign-off median 86.6 h / P90 191.6 h vs final close median 202.9 h / P90 654.4 h. The gap is mostly reopens (per-ticket gap ~97 h never reopened vs ~875 h reopened). The two definitions rank distributors differently.
- `decisions/day09-metric-contract.md`: report both under different names (Service: time to sign-off; Finance: time to final close); reopens separate; leakage as "maximum possible" until Finance shares charge data.
- **Pushed back on "illegal transitions":** field staff often do the work and close everything at end of day, so new → closed may be a workaround, not misconduct. Renamed "status skipped": included in final close (time is real), excluded from sign-off (no sign-off time), counted as data quality. Week 5 hypothesis. (In this synthetic data they were planted, so only field interviews can confirm it.)

### Challenge: are "illegal transitions" really misconduct?
- My pushback: field staff often do the job and close everything at end of day, so new → closed may be a workaround. Reframed as "status skipped". Evaluated: right to avoid assuming misconduct (and "illegal" would alienate the distributor council), but it swapped one assumption for another. Three competing explanations: batch closing, closing to protect an SLA, duplicates closed without a reason.
- Tested with read-only queries (834 skipped vs 13,934 normal): hour of day no difference (33.5% vs 34.0% overnight; chi-square not significant); 0 closing bursts; top-10% technician share 39.8% vs 38.8% expected by chance; reopen rate 0% vs 8.3% (a generator artefact).
- **Lessons:** (1) the synthetic data was random, so no pattern, which validates the test for real data; (2) a concentration figure needs a random baseline, or chance looks like a few bad actors; (3) status-skipped tickets can never fail first-time fix → now excluded from KPI 2.

### Day 9 status
Done. Next: Day 10, a permission model you can test (Supabase).

## 2026-12-19 · Day 10: a permission model you can test

### Predictions
1. **Stale grant:** I argued it's by design: a promoted manager may cover both regions, and the system shouldn't assume intent. ✓ on the data model. Missed: why nobody notices. Excess access is silent (nobody reports seeing too much), so it accumulates ("access creep"). Fix the workflow, not the model: separate "transfer" and "add region" operations, grants with review dates, periodic access reviews.
2. **Stale assignment:** check the current assignment on the server at the moment of the write, never the app's cached copy. ✓ Offline updates are queued and rejected or flagged if the ticket was reassigned meanwhile.
3. **"Bug 2 is handled by unique keys":** ✗ conflated idempotency ("same request again?") with authorisation ("still allowed?"). A reassigned technician's update can have a valid key for a real ticket. Permission caching (tokens, in-memory) makes bug 2 common.
4. **Offline queued update for a reassigned ticket:** I said: distributor or Halden support calls the technician. ✓ as prevention, but missed what the system does when prevention fails (no signal, visit already done). Server rejects the write (live assignment check), but a plain rejection loses real work (parts, fix, signature). Full answer: prevent (notify, then call), enforce (reject on the server), recover (conflict queue reviewed by the distributor admin, so the work isn't lost).

### Build
- Postgres permission model in its own `halden_rbac` schema (not `public`, which Supabase exposes as a web API). 5 roles, 11 users, `can(user, action, resource_type, resource_id)` reading live state. Loaded 14 distributors, 10,000 customers, 25,000 tickets.
- Technician read_pii limited to open tickets + 7 days after close.

### Result
| Step | Migrations | Result |
|---|---|---|
| 1 | 01–04 (both bugs) | 27 passed, 2 failed (stale grant, stale assignment) |
| 2 | + 05 transfer replaces grant | 28 passed, 1 failed |
| 3 | + 06 can() reads live assignee, cache dropped | 29 passed |
- Supabase run: <fill in: same result? yes/no>

### Lessons
- The 25-row truth table passed in every step, bugs included. Snapshot tests can't catch bugs that only happen on change; permission tests need "after X changes, Y can no longer…" cases.
- The stale cache hurt two people: the old technician kept access (silent security leak) and the new technician was locked out (reported quickly). Bugs that block users get reported; bugs that only leak data don't.
- Bad grants fail closed (a misspelt region grants nothing). Masking for finance is not built yet: can() decides, a view must still hide.

### Hour 2: ADR-005 (access model)
- Compared RBAC, ABAC and ReBAC on "a technician sees a customer's history only while they hold an open ticket". RBAC needs custom code; ABAC expresses it but policies sprawl; ReBAC expresses it natively.
- **Decision:** ReBAC-style rules computed from live tables in `can()`, not a separate OpenFGA store (a second copy recreates the stale-assignment sync problem).
- Revisit if auditors need routine "who can see X?" listings, or cross-company sharing appears.
- **My answer on special cases:** I picked ReBAC as the one needing a special case. ✗ It's the reverse: RBAC needs one; ReBAC handles it because access follows the relationship.
- Zoho mapping: suite-wide grants limited to some workspaces fell between each product's RBAC and the suite's rules; ReBAC would model it as one chain with inheritance.

### Day 10 status
Done. Next: Day 11, multi-tenant isolation with Row-Level Security.

## 2026-12-19 · Day 11: multi-tenant isolation with RLS

### Predictions (1.5 of 5)
1. **Owner bypass:** I said the owner has full access but results should be filtered once the tenant is set. ✗ The owner (and superusers, BYPASSRLS roles) skips RLS entirely: all 25,000 rows. Fix: FORCE ROW LEVEL SECURITY + connect as a non-owner app_user.
2. **Changing tenant:** WITH CHECK ✓. Note: with only USING, Postgres reuses USING as the check, so the move is still blocked. The real mistake is WITH CHECK (true) or a looser separate policy: the ticket moves to another tenant and vanishes from yours.
3. **View bypass:** I said the reader is named on every call, so RLS filters. ✗ Views run with the owner's rights by default, so the owner bypass applies and every row shows. Fix: WITH (security_invoker = true).
4. **Seeing without seeing:** I said permissions block the write. ✗ The block itself leaks: a global unique constraint error confirms another tenant's phone number exists; sequential IDs reveal total volume.
5. **Pool bleed:** B sees A's data ✓. Why tests miss it ✗: a fresh connection has no leftover setting, so the bug fails "safely" (0 rows); only a reused connection carries the old tenant. Fix: SET LOCAL / set_config(..., true) inside a transaction.
- **Theme:** I assumed the database protects by default. Every attack works because it doesn't.


### Build
- Claude Code built `week02-data/rls/` (`run_attacks.py --attack N`, `--reset`, `tests/test_isolation.py`, 17 tests passing on its local Postgres 16). A dedicated NOLOGIN, NOBYPASSRLS `halden_owner` owns the tables so the FORCE effect is visible. I run each attack on Supabase (Postgres 17.12, port 5432) and explain it before getting comments.

### Attack 1: owner bypass (tenant = DIST03; DIST03 really has 1,849 tickets)
| Step | Who | FORCE | Tickets seen |
|---|---|---|---|
| BEFORE | halden_owner (table owner) | no | 25,000 (all 14 distributors) |
| AFTER 1 | halden_owner | yes | 1,849 (DIST03 only) |
| AFTER 2 | app_user | yes | 1,849 (DIST03 only) |
| ALSO | postgres (my Supabase login; superuser=False, bypassrls=True) | yes | 25,000 (all 14) |
- **My explanation:** filtered in AFTER 1 and AFTER 2 (I first said the ALSO row too: ✗, it saw everything). FORCE made the owner follow the policy. `postgres` has BYPASSRLS, which skips every policy, even FORCE.
- **Lesson:** RLS is only as strong as the role the app connects as. If Halden's app connected as `postgres`, one query that forgot its filter would export every distributor's data. The app must connect as a non-owner role without BYPASSRLS (app_user). Same trap in Supabase: server code using the `postgres` login or the service_role key bypasses RLS.

### Attack 2: changing tenant (app_user, tenant DIST03, UPDATE TKT000014 to DIST05)
| Policy | Result | Ticket ends up | DIST03 still sees it? |
|---|---|---|---|
| (a) USING only | blocked, 42501 "new row violates row-level security policy" | DIST03 | yes |
| (b) USING + WITH CHECK (true) | **blocked** (unexpected) | DIST03 | yes |
| (c) USING + correct WITH CHECK | blocked | DIST03 | yes |
- **My hypothesis for (b):** the USING check rejected it because the destination is another distributor. ✓ (it was an UPDATE, not a create).
- **Why:** an UPDATE with a WHERE clause reads the row, so Postgres applies the policy's USING to both the old row and the new row. The new row (DIST05) isn't visible to DIST03, so the update fails even with WITH CHECK (true). Our earlier claim that WITH CHECK (true) lets an UPDATE move the ticket was wrong.
- **Where the hole really is:** INSERT. A new row has nothing to read, so only WITH CHECK runs; with WITH CHECK (true), DIST03 can plant rows in DIST05's data and never see them. Rule: WITH CHECK guards inserts; never omit it or set it to true.

- **Variant (d), confirmed on Supabase:** under WITH CHECK (true), app_user as DIST03 INSERTed TKT_PROBE_D with distributor DIST05: **1 row inserted**. Stored as DIST05; DIST03 sees 0 rows, DIST05 sees it. Two extra details: it worked because the INSERT had no RETURNING (asking to read the row back would apply USING and fail), and the planted ticket points at CUST00014, a DIST03 customer that DIST05 cannot see, so DIST05 now holds a ticket for a customer it doesn't have.

### Attack 3: view bypass (FORCE on; app_user, tenant DIST03, counts through v_tickets)
| Creator | Owns tables? | BYPASSRLS? | Default view | security_invoker = true |
|---|---|---|---|---|
| (i) postgres (my login) | no | yes | **25,000 (leak)** | 1,849 |
| (ii) halden_owner | yes | no | 1,849 | 1,849 |
- **My explanation:** (i) "the creator is the table owner", (ii) "it had bypassrls". ✗ Swapped: (i) leaked because postgres has BYPASSRLS; (ii) was filtered because halden_owner has no bypass and FORCE made the owner obey the policy.
- **Lesson:** a default view runs with its creator's rights, so whether it leaks depends on who created it. security_invoker = true runs it with the reader's rights and filtered in every case. Rule: always create views WITH (security_invoker = true).
- **Supabase:** views written in the SQL editor are created by postgres (BYPASSRLS), so a default view there ignores RLS (Supabase's linter flags "security definer views"). Day 12's finance view must use security_invoker from the start.

### Attack 4: inference (FORCE on; app_user, tenant DIST03)
| Probe | Result |
|---|---|
| DIST05's phone, global UNIQUE (phone) | **error 23505 duplicate key** |
| Unused phone (control) | inserted |
| DIST05's customer_id (global primary key) | **error 23505 duplicate key** |
| DIST05's phone, UNIQUE (distributor_id, phone) | inserted (no signal) |
| DIST03's own ticket IDs | 1,849 tickets, max ID 24,972, avg gap 13.5 → ~25k platform tickets, DIST03 = 7.4% |
- **My explanation, phone:** "the number already existed as a unique key, so the insert was rejected". ½: right mechanism, missed the leak. DIST03 learns the number belongs to another distributor's customer; trying a list of numbers yields a poaching list. The rejection is the leak, with no row shown. Fix: uniqueness per tenant.
- **My explanation, IDs:** "Halden has around 25-30k tickets". ✓ Plus DIST03's share (7.4%), and checked over time, Halden's growth rate.
- **Accepted leak:** sequential ticket/customer IDs reveal platform volume. Recorded for ADR-006, not fixed today.

### Attack 5: connection-pool bleed (psycopg_pool, max_size=1, one backend PID 163219 throughout)
| Step | Role at start | Tenant at start | Result |
|---|---|---|---|
| Bug: A (DIST05), plain SET + SET ROLE | postgres | null | 1,761 DIST05 tickets |
| Bug: B (DIST03) skips its SET | **app_user (left by A)** | **DIST05 (left by A)** | **1,761 DIST05 tickets: leak** |
| Fix: A in a transaction, set_config(..., true) + SET LOCAL ROLE | → back to postgres after commit | → '' after commit | 1,761 DIST05 |
| Fix: B done properly | postgres | '' | 1,849 DIST03 |
| Fix: B' forgets set_config (still sets role) | postgres | '' | **0 rows (fails closed)** |
- **My explanations:** (1) "no cache-clear mechanism" ✓ cause; result: DIST03 counted DIST05's 1,761 tickets. (2) "complete permissions" ✗: B inherited the role app_user (restricted here; an admin role would leak further). (3) "exactly its permissions limit" ✗ too vague: 0 rows, because the transaction-local tenant is wiped at commit and an empty tenant matches nothing. A fresh connection behaves like B', which is why single-connection tests miss the bleed.
- **Gap found in the fix:** after commit the connection returns to `postgres` (BYPASSRLS). A request that forgets SET LOCAL ROLE would bypass RLS entirely (all 25,000). Real fix: the app logs in as a non-owner role without BYPASSRLS, so a forgotten step can only ever yield 0 rows. Same lesson as attack 1.
- **Open finding, deferred to Day 14:** add a test that forgets SET LOCAL ROLE (expect 0 rows; fails today) and an app login role without BYPASSRLS to make it pass.

### Hour 2: ADR-006 (tenant isolation)
- Kerala Cool Air wants "physically separate" data. Decision: pool (shared tables + RLS) for all; for Kerala Cool Air, evidence first (isolation suite, attack log, audit trail), and a paid silo only if a real requirement remains.
- Likely concerns to test in discovery: competitors seeing their customers, a contract or legal clause, a past incident (each with a past-event question). Left out "negotiating leverage" as an assumption, though it's worth keeping in mind.
- If the hybrid happens, the release process must handle: every change deployed twice, the silo lagging versions (max one release), a pipeline for HQ reports, separate backups and monitoring.

### Day 11 status
Done. Next: Day 12, PII, masking and audit.

## 2026-12-19 · Day 12: PII, masking and audit

### Predictions (about 1.5 of 5)
1. **Other routes to finance:** I said ticket IDs in text fields, and phone numbers typed into the name field ("a dumb guess"). ½: the name field is a real, common leak (any free-text field carries PII). Missed: the audit log itself stores full before/after rows, notes and phones included, so it is a second PII store finance must not read.
2. **What 100% recall doesn't prove:** spaced digits ✓ as a missed format. Missed the main point: a pattern written from the generator's format list, scored on the generator's data, is marking our own homework. Real recall needs a hand-made set of messy examples.
3. **Wrong catches:** I said ticket IDs, address numbers, postcodes. ½: those don't match 10 digits starting 6-9; the real risks are serial, invoice and part numbers. Over-redacting a serial number breaks warranty checks, so precision matters as much as recall.
4. **Hashed emails:** I said a hash is secure unless someone knows the key. ✗ A plain hash has no key; anyone can hash a list of known emails and match them (guess-and-match). Pseudonymous, not anonymous; still personal data under DPDP. Fix: keyed hash with the key out of finance's reach, or drop the field.
5. **Audit log:** "anything not covered goes unnoticed" ½. Specifics: the owner and postgres can still delete; an admin can disable the trigger or TRUNCATE (no row triggers); triggers record changes, not reads, so "who saw the data?" is unanswered. Strong audit trails are shipped off the database.

### Build
- Claude Code built `week02-data/pii/` (`run_steps.py --step 0..7`, `--reset`, `build_answer_key.py`, `tests/test_pii.py`, `tests/hard_set.csv`) on its local Postgres 16. I run every step on Supabase (port 5432) with `uv run --env-file .env`; output saved in `week02-data/pii/supabase_run.txt`.
- **First Supabase run failed** from step 1 on: `permission denied for schema extensions`. Supabase grants pgcrypto's schema to named roles only, and `postgres` can't pass that on. The local copy had granted it to everyone, so the bug never showed. Fix: the plain hash uses core `sha256()`; the keyed hash goes through `halden_private.hmac_sha256(data, key)`, owned by the connecting role. Lesson: a local stand-in has to copy the platform's grants, not just its version.

### Step 1: finance view (finance_ro has the view only)
| Version | finance_ro result |
|---|---|
| As specified: `security_invoker = true`, owned by halden_owner | **permission denied for table service_tickets** |
| Fix: owned by `finance_view_owner` (NOLOGIN, NOBYPASSRLS, owns no tables) + `finance_all` SELECT policy for that role only | 25,000 rows, 14 distributors, no tenant set |
- finance_ro: `customers` blocked, `service_tickets.tech_notes` blocked, `tech_notes` not in the view, `audit_log` blocked. app_user: the view blocked, own scope still DIST03 only.
- Phone shown as `******` + last 4 digits: 0 rows break the pattern. finance_view_owner has column grants without `tech_notes` and no write privileges.
- **Lesson:** security_invoker (Day 11's rule) is right for tenant views but can't work for a role that must not see the base tables. Masking needs a definer view owned by a role that is itself locked down.

### Step 2: hash attack (attacker hashes the 9,472 known emails with plain SHA-256)
| email_token | Finance rows re-identified | Distinct emails |
|---|---|---|
| sha256(lower(email)) | **24,211 of 24,211 (100%)** | 6,209 |
| HMAC-SHA256 with a 32-byte key in `halden_private.pii_keys` | **0** | 0 |
- Key generated in the database (`gen_random_bytes`), never in the repo, `.env` or output. finance_ro: `permission denied for schema halden_private`. Finance still gets 6,209 distinct tokens to group by. The admin role can always read the key; on Supabase, Vault is the stronger home.

### Step 4: redact_pii recall and precision
| Set | Recall | Precision |
|---|---|---|
| Data: 1,563 notes with a planted phone (of 19,540 notes) | 1.0000 | 1.0000 (0 false positives) |
| Hard set: 25 hand-written notes | **0.3529** (6/17) | **0.4615** (6/13) |
- Ground truth: `build_answer_key.py` re-runs `generate.py` (seed 42) and records each planted phone; the regenerated CSV is byte-identical to `data/raw`. No regex involved.
- Hard set misses: spaced/dashed digits (5), numbers in words (3), STD landlines (3). Wrong catches: 10/12-digit serials, invoice and part numbers starting 6-9 (7). Caught: phone in a name field, phone glued to text, email, Aadhaar.
- Bug found by the tests: `+919876543210` (a DATA_CARD format the generator never emits) became `+[ID]`. Fixed: the ID pattern may not follow `+`. A bare `919876543210` is still read as [ID].

### Steps 5-6: audit log and attacks (everything rolled back)
| Attack | Result |
|---|---|
| app_user: DELETE / UPDATE / TRUNCATE / forged INSERT on audit_log | blocked (permission denied) |
| app_user: call audit_row(), DISABLE TRIGGER | blocked |
| (a) postgres: DISABLE TRIGGER, update, ENABLE | **not logged** (2 / 2 rows) |
| (b) postgres: TRUNCATE service_tickets, rollback | **not logged** (row triggers don't fire on TRUNCATE) |
| (c) app_user: SELECT a customer's phone | **not logged** (triggers can't see reads) |
- Actor fallback: `coalesce(app.user_id, session_user)` gives `postgres`; with current_user it gives `audit_owner` for every caller, because the trigger runs as its owner.
- Bug found: a DELETE as halden_owner removed 0 rows. FORCE RLS filters the owner too when no tenant is set. Fixed in the demo and the test.
- Audit PII leak: the trigger copied `tech_notes` with phones into old_row/new_row, so audit_log was a second PII store. Fixed: notes stored through `redact_pii()`. Supabase: 0 audit rows with PII. Trade-off: the log shows a note changed, not its raw value, and inherits the hard-set misses.

### Tests
- `tests/test_pii.py`: **32 passed** on Supabase (61.9 s; 1.1 s locally, the difference is network). Day 14 isolation total: 17 (Day 11) + 32 = **49**. Both suites pass in either order.
- Step 7's teardown removes the Day 11 and Day 12 setup; run step 0 to restore Day 11.

### Hour 2: pre-pilot data-handling one-pager
- Written to Halden InfoSec: `decisions/day12-data-handling.md`.
- **My calls:** the LLM gets redacted notes + non-PII fields (SKU, category, dates, warranty status), never contact details; a paid API with a DPA and no-training terms (free tiers for synthetic data only); data kept for the pilot + 30 days, then deleted with a signed certificate; access for named people only, individual logins with MFA, reviewed weekly.
- Redaction runs inside Halden's network, before the extract leaves. Because it caught only 35% of the hard set, it is one layer, not the guarantee: the no-training contract and a hand review of the evaluation set back it up.
- Destroying the HMAC key at pilot end makes every customer token unlinkable, even in a copy we missed.
- DPDP: Halden is the data fiduciary, the pilot team a processor under contract. Consent basis and transfer abroad are counsel's call, not mine.

### Day 12 status
Done. Next: Day 13, performance at realistic scale.

## 2026-12-20 · Day 13: performance at realistic scale

### Build
- Claude Code built `week02-data/perf/` (`run_steps.py --step 1..7`, `--reset`, `scale_generate.py`, `perflib.py`, six Postgres ports in `pg_marts/`). Steps 1-3 run on my Mac (no database); steps 4-7 on Supabase (Postgres 17.12). Results in `week02-data/perf/results/` (`timings.md` + JSON + the EXPLAIN plan).
- **Scale:** customers, registrations and tickets all ×84 (840,000 / 1,008,000 / 2,100,000), so per-customer and per-appliance ratios stay realistic; 9,982,006 events. Distributors, products and 1,100 technicians stay fixed. Written to `data/raw_2m/` (gitignored); `data/raw` stays the answer key.
- **Generation in chunks:** one run would need ~13 GB of memory (every ticket and event is a Python dict). 10 chunks of 210,000 at the same defect rates, then DuckDB renumbers IDs across chunks: ~4 min, 3.7 GB peak, two runs byte-identical.
- **DuckDB build at 2.1M:** the Day 8 layers ran unchanged in ~26 s. 0 unmapped statuses, 42,000 closed-before-opened, ER found exactly the 42,000 planted duplicate pairs.
- **300k slice:** every 7th ticket (exactly 300,000, all dates and distributors) with its 1,427,845 events, 223,251 customers and 259,499 registrations. Postgres gets only the columns the queries read: the full slice was 363 MB, too close to the 500 MB free cap; trimmed, 271 MB. Side effect: no names, phones, emails or notes in Supabase. Step 4 refuses to load if the database would pass 450 MB.

### Timings (median of 3 after 1 warm-up; Mac arm64, DuckDB 2.0.1; Supabase free tier)
| Query | DuckDB 2.1M | DuckDB 300k | Postgres 300k | Postgres ÷ DuckDB |
|---|---|---|---|---|
| 01 close hours | 0.026 s | 0.011 s | 1.022 s | 93× |
| 02 first-time fix | 1.026 s | 0.137 s | 7.913 s | 58× |
| 03 repeat failures | 0.162 s | 0.034 s | 1.299 s | 38× |
| 04 tech leaderboard | 0.621 s | 0.086 s | 6.148 s | 72× |
| 05 episodes | 2.470 s | 0.331 s | 19.718 s | 60× |
| 06 leakage | 0.177 s | 0.033 s | 4.866 s | 149× |
- 7× the rows cost DuckDB 2.4-7.5× the time; every row-count assertion held at 2.1M.
- Each Postgres port is checked against DuckDB on the same 300k rows before timing: 4 identical; 01 differs by one rounding unit on 2 rows (Postgres rounds exact decimals, DuckDB binary floats); 03 same rows in a different order: `ORDER BY category = 'ALL'` binds to the output column in Postgres and the input column in DuckDB.

### Step 6: EXPLAIN and the (distributor_id, updated_at) index
| Query | Before index | After index |
|---|---|---|
| Agent queue (DIST03, updated since 1 Nov, top 50), database time | 29.27 ms | **0.12 ms** (Index Scan Backward) |
| Same, wall clock from my Mac | 148.9 ms | 119.2 ms (round trip alone: 118.3 ms) |
| 05 episodes (one EXPLAIN ANALYZE run) | 27.45 s | 22.8 s, index not used |
- 05's plan: seq scans on all three tables (events alone 4.7 s on Supabase vs 0.8 s locally: 0.5 GB RAM can't cache a 159 MB table) and three sorts spilling to disk (42 + 78 + 78 MB).
- work_mem 64 MB: only the smallest sort fits in memory; 24.81 s, no gain. A whole-table analytical query needs a different store, not an index or more memory.
- **Mistake, fixed:** 256 MB work_mem hung the run on Supabase (three sorts × 256 MB on a ~0.5 GB server → swap). Now 64 MB, one EXPLAIN ANALYZE per measurement, results saved after each sub-step.

### Step 7: RLS overhead (DIST03 dashboard, database time)
| Variant | With index | Without index |
|---|---|---|
| owner, no RLS | 17.64 ms | 32.23 ms |
| RLS, plain `current_setting()` | 17.63 ms | **59.24 ms (+84%)** |
| RLS, `(SELECT current_setting())` | 17.70 ms | 33.30 ms (+3%) |
- With the index the setting is read once to probe it, so RLS is free. Without it the plain form runs once per scanned row; the subselect becomes an InitPlan run once per query.
- **Measurement flaw, fixed:** the first Supabase run timed small queries from the Mac, so ~118 ms of network hid the index and RLS effects (148 → 120 ms; all RLS variants ~140 ms). Steps 6-7 now report EXPLAIN ANALYZE execution time, with wall clock alongside. Lesson: separate database time from what the user waits for; an index only shrinks the first.

### Hour 2: ADR-007 (where the AI pipeline reads from)
- Written as **Proposed**: `decisions/ADR-007-pipeline-read-source.md`. Drafted by Claude Code at my request to wrap up the day; my own review and calls still to come.
- Draft decision: **pilot** = nightly Parquet extract into DuckDB (redacted and column-trimmed inside Halden's network, per Day 12) + a 15-minute intraday feed of changed tickets through the CRM REST facade (Week 1 `updated_since` cursor; the Day 13 index pattern). **Production** = CDC into a separate columnar store.
- Why they differ: the pilot optimises for InfoSec approval and build time; production for freshness and zero load on Halden's database. A 118 ms round trip is a floor no option removes: host the pilot store near the pipeline.

### Day 13 status
Done (ADR-007 pending my review). Next: Day 14, Definition of Done (isolation audit).

## 2026-12-20 · Day 14: Definition of Done (isolation audit)

### Build
- Claude Code built `week02-data/dod/run_dod.py`: runs every DoD item in a safe order (Day 10 `migrate --reset` → Day 10 tests → Day 11 + 14 tests → Day 12 measurement and tests → DuckDB checks → ADRs), prints PASS / FAIL per item and writes `week02-data/dod/DOD_REPORT.md`. I ran it on Supabase (Postgres 17.12).
- **Day 11 open finding closed:** new login role `halden_app` (LOGIN, NOBYPASSRLS, inherits app_user's grants), `week02-data/rls/applogin.py`. The password lives only in my `.env` (`APP_DB_PASSWORD`); the role is created with a SCRAM verifier computed on my Mac, so the plain password never reaches a SQL statement or Supabase's logs. The app connection reuses `SUPABASE_DB_URL` with the user swapped to `halden_app.<project-ref>`.
- `week02-data/rls/tests/test_app_login.py`: 5 tests + 1 kept failing on purpose (xfail, strict) as evidence that the `postgres` login bypasses RLS when a request forgets `SET LOCAL ROLE`.
- **Bug found:** the second run failed with "only roles with the SUPERUSER attribute may change the SUPERUSER attribute": `ALTER ROLE ... NOSUPERUSER` needs superuser even when nothing changes. Fixed: on an existing role, only the password changes; a test checks the attributes.

### Results (Supabase, 2026-12-20)
| # | Item | Result |
|---|---|---|
| 1 | Permission truth table (25) incl. stale grant and reassignment | **PASS**: 25/25; `test_transfer_south_to_west_revokes_south` and `test_reassign_revokes_old_technician` pass; 29/29 Day 10 tests |
| 2 | Isolation suite ≥ 30 incl. pool bleed and owner bypass | **PASS**: **54** passed (22 Day 11 + 14, 32 Day 12), 0 failed, 0 skipped, 1 xfailed as evidence |
| 3 | PII-redaction recall vs DATA_CARD | **PASS**: 19,540 notes / 1,563 planted phones; data recall 1.0000, precision 1.0000; hard set 0.3529 / 0.4615 |
| 4 | Six Day 9 queries with row-count assertions | **PASS**: 15/15 assertions |
| 5 | Warranty leakage per distributor in ₹ | **PASS**: ₹410,500 (Konda) to ₹530,200 (Chahal); total ₹6,650,000 (upper bound) |
| 6 | Duplicate rate vs DATA_CARD | **PASS, open findings**: 429 of 500 planted found (4.29% of rows vs 5.00%); auto_merge precision 349/349, recall 349/500; review queue 80 |
| 7 | ADR-004 to ADR-007 committed | Committed (checked by hand). The runner reported FAIL because `git` failed when called from Python on my Mac; it now reports "NOT CHECKED (git unavailable)" instead |
| 8 | 3-minute recording for Halden's InfoSec head | **TODO (me)**: talk track in `week02-data/dod/RECORDING_SCRIPT.md` |

### Open findings carried forward
- **ADR-004 not implemented:** 9 of 20 hard negatives (different people, same phone) still auto-merge, and 71 planted duplicates are not found. The stricter rule (phone + name ≥ 0.92 + a second matching field) was decided but never built. Re-measure before a pilot.
- **ADR-004 and ADR-007 still not Accepted:** my review is pending.
- **Audit gaps (Day 12), stated in the talk track:** reads are not logged; an administrator can switch the trigger off.
- **`git` on my Mac:** fails when called from the runner; check with `git ls-files decisions` in the terminal.

### Day 14 status
Done, except the recording and my ADR-004 / ADR-007 reviews. Next: Day 15.

## 2026-12-21 · Day 14.5: ML and LLM fluency (precision and recall as a money decision)

### Predictions
1. **Technician notes as an input:** I said notes are written throughout the ticket (first call, visit, sign-off). ½: right fact, missed the implication. Final notes describe the outcome ("compressor replaced, cooling OK"), so a model trained on them partly sees the answer: good test score, useless on day one. Rule: only use what existed at prediction time (notes as of opening).
2. **The honest score:** not answered. Reopens are random in the synthetic data, so expect about chance. Always predicting "no reopen" is 92% accurate and useless; judge with precision and recall.
3. **Error costs and threshold:** I noted a repeat doesn't always need a visit (the technician calls first; parts aren't re-ordered), so cost = call + share needing a visit × visit cost. Assumptions used: missed repeat ≈ ₹400, false alarm ≈ ₹25 (5 agent-minutes at ₹5). I said flag **sparingly**. ✗ One miss = 16 false alarms, so flag generously: flag when P(reopen) > 25 / (25 + 400) ≈ 6%. Costs, not accuracy, set the threshold.
4. **The leak (event count):** score not answered (expect near-perfect). Catching it ✓: "too good is suspicious; service data is messy". Method: ask of every input "would I know this at prediction time?", and check the inputs the model relies on most.
5. **Tokens:** I guessed code-switched notes use about double. To be measured. (Romanised Hindi words get split into pieces; Devanagari script would cost far more.)

### Results (fluency/RESULTS.md)
- **Label:** KPI 2 as amended = 12,283 tickets with a sign-off before 1 Nov, status-skipped excluded: first-time fix **91.44%**, base rate of repeats 8.56% (Day 9 SQL: 13,117 / 91.99%). Found that "closed tickets only" would drop 242 signed-off tickets, including reopened-and-still-open ones, flattering the rate. KPI 2 wording changed to "tickets with a sign-off, whatever their current status".
- **Honest model (time split, test base rate 7.94%):** ROC AUC 0.478, PR AUC 0.075, so chance, as expected on randomly generated reopens. Accuracy 92.06% while flagging zero tickets: identical to "always say no".
- **Cost (₹400 miss / ₹25 false alarm):** flag nobody ₹31.75 per ticket; **flag everyone ₹23.02 (cheapest)**; the accuracy-maximising threshold flags nobody (₹31.75, the most expensive). With no signal, base rate 7.9% > break-even 5.9%, so checking every ticket beats checking none. A model only adds value if it separates tickets better than that.
- **Leak (n_events):** ROC AUC 0.478 → **0.981**, PR AUC 0.812, cheapest cost ₹2.26. Caught by coefficients: n_events +1.836 vs the next feature 0.097; one input doing all the work. Mean events 5.7 (not reopened) vs 13.1 (reopened).
- **Variant B (final notes, post-open):** no gain on this data (AUC 0.478); its top words are template phrases ("157v mila", "smps suspected").
- **Tokens:** not run; tiktoken's download is blocked on the company network. Rerun off the network.

### Lessons
- Accuracy picked the most expensive policy. Costs, not accuracy, choose the threshold; my "flag sparingly" was wrong twice over.
- When the model has no signal, the cost ratio alone decides: here, "a ₹25 check on every signed-off ticket" beats doing nothing, with no ML at all. Ask whether a process beats a model before building one.
- A leak shows up as a score that is too good and one feature with a coefficient far above the rest.

### Hour 2: two one-pagers
- `fluency/SHOULD_THIS_BE_ML.md`: warranty window → code; #1 triage → LLM + code, human approves ✓; #2 auto-approve → not yet ✓; #16 SLA alerts → rules ✓; #5 parts demand → I chose classic ML; refined to "forecasting only if it beats an 8-week average" (today's result: a process beat the model), and our data has no parts-consumption table.
- `fluency/LLMS_FOR_CIO.md`: five sentences (next-word prediction → citations + approval; no memory → retrieval; cost per token → budget; follows text it reads → hard rules in code; varies → eval set gates releases). To edit and record in 60 s.

### Week 3 gate (LLM budget)
- Groq re-checked off the company network: **PASS**. Decision in `decisions/gate-week3-llm-budget.md`: Groq primary; OpenRouter and Gemini fallbacks; every call counted by `llm_budget.py`. LLM runs happen off the company network (Groq is blocked there).
- Token counts: first run failed with `ModuleNotFoundError: matplotlib` because `uv add scikit-learn matplotlib` had not been run on my Mac.
- **Token counts (after `uv add`):** 100 code-switched vs 100 English notes of ~55 characters. cl100k_base: 14.1 vs 10.5 tokens per note, **1.35×**; o200k_base: 13.2 vs 10.3, **1.28×**. My guess "about double" ✗ overestimated. Short, common Hindi words (ho, se, pe, ko, hai) are often single tokens; longer romanised words split. Newer tokenizer is cheaper. Caveats: tiktoken is OpenAI's tokenizer, and Groq's Llama models use their own, so Day 24 measures from each API's usage field; the English sample has only 23 distinct texts. Cost input for Day 24: Hinglish notes ≈ +30% tokens.
- **CIO recording:** 51 seconds, from `fluency/LLMS_FOR_CIO.md`; trimmed a few words while speaking to stay under 60 s.

### Day 14.5 status
Done. Next: Day 14.6, the AI PRD and discovery for AI.

## 2026-12-22 · Day 14.6: the AI PRD and discovery for AI

### Predictions
1. **Trustworthy past coverage labels:** I said most tickets have one. ✗ None: the data has no coverage-decision column. Every label must be made by hand (why Day 22's golden set is 60 tickets). The data you assume exists often doesn't.
2. **Self-agreement on 30 tickets, a day apart:** I predict 85-95%. To measure.
3. **A model at 90% vs my 80% self-agreement:** "something is wrong with the test" ✓ (a leak or a too-easy test).
4. **Basis for "covered":** I said a flat 12-month baseline. ✗ Each product has its own warranty_months (12-36 in the product table), so a flat 12 mislabels long-warranty products. And date alone isn't coverage: cause matters (installation by a local mechanic, voltage damage). Split: in-warranty = code (from warranty_months); does the cause count = my judgement, from a written labelling guide.

### Self-agreement result (2026-12-24)
- **86.7% (26 of 30), kappa 0.75**, rounds a day apart. Prediction 2 (85-95%) ✓, at the low end. With 30 tickets the true rate could be 70-95%.
- **All 4 disagreements are tickets the guide sends to review** (voltage C5 ×2, "changed under warranty" P3 ×2). I never used `needs_human_review` in round 2.
- **How round 1 was made:** my first pass followed the guide on 16 of 30. I then changed the guide (consumables, missing card and serial, dates beat notes) and revised 7 rows, so this measures how consistently I apply the final guide, not my first instinct.
- **Practice round:** I first did round 2 about an hour after round 1. Too soon, so I set it aside (`labels_round2_practice.csv`) and redid it the next day.
- **Rule numbers in round 2** were matched by Claude from the notes, not written by me.

### Lessons
- Clear cases are easy to label consistently; the review cases are not, and review is the copilot's safety net.
- A 90% gate sits above my own consistency. Fix the guide before raising the gate.

### Day 14.6 status
Done: audit, guide, AI-fit screen, agreement ceiling, AI PRD (draft). C5 and P3 stay as review. Next: Day 15, the ugly corpus.

## 2026-12-24 · Day 15: build and parse the ugly corpus

### Predictions
1. **Worst-parsing document:** the service manuals (merged cells in the fault-code tables). To check in the parse report.
2. **OCR character error rate on Annex B:** under 1%. To measure against one hand-typed page.
3. **Wrong policy version cited** on voltage tickets with both versions searchable and no date filter: 30-60%. To measure on Day 18.

### Label-noise ceiling (30 tickets labelled twice)
- **Agreement 86.7% (26 of 30), Cohen's kappa 0.75.** My prediction 85-95% ✓. With 30 tickets the true rate could be 70-95%. Any model scored against these labels can't meaningfully be shown to beat this.
- I made every decision in both rounds; in round 2 an AI tool picked the guide's rule code for my decisions.
- Both rounds were labelled on 23 Dec, about 1.5 hours apart, not a day apart, so memory may have pushed agreement up.
- **All 4 disagreements sit on two guide rules:** P3 (a part replaced under warranty on a product now out of warranty: does the replacement part's warranty count?) and C5 (voltage damage, with or without a stabiliser). These are the boundary cases where humans waver, so the AI will too: tighten their wording in `LABELLING_GUIDE.md` and make them golden-set cases on Day 22.

### Hour 2: AI PRD (`prd/TRIAGE_COPILOT_PRD.md`)
- My decisions: target decisions **within 24 hours (max)** vs 2.6 days today; **release gate 85%** coverage accuracy (below my 86.7% self-agreement) + zero hard-rule violations; **suggest only**, agent approves; when unsure, **"needs review" + why + evidence**, no suggested decision; kill criteria: live accuracy < 80% at end of week 2, any hard-rule violation reaching a customer, overrides > 30% after week 1, cost > 2× budget; guardrail: weekly audited error rate; cost budget ₹2/ticket provisional until Day 24.
- Conflicts to resolve later: the Capstone acceptance test AT-2 says ≥ 90%, my gate says 85%; revisit on Day 22 once disagreements are settled. "24 hours max" fails on a single slow ticket, so the PRD also reports the share within 24 h.

### Day 14.6 status
Done. Next: Day 15, build and parse the ugly corpus.

## 2026-12-31 · Day 15: build and parse the ugly corpus

### Predictions (about 2.5 of 5)
1. **Two-column page:** I said modern editors handle columns; in print it looks split down the middle. ✗ The problem is extraction: reading straight across glues line 1 of the left column to line 1 of the right, splicing sentences, sometimes into a plausible wrong meaning.
2. **Header/footer on every page:** I said the AI might hallucinate. ✗ jumped to the end. Mechanism: every section shares the boilerplate words, so all sections look alike to search; the right clause stops standing out, wrong sections are retrieved, then the AI answers from them. Also wastes tokens.
3. **OCR error rate:** 2%, I/l confusion, worse on worn pages ✓. To measure.
4. **Email quoted 5×:** context floods and input gets clipped. ½. Bigger effect: five copies fill all top-5 search results for "AMC customers", crowding out the real clause, and the email is the injection test, so the attack is amplified 5×.
5. **Pincode list as an image:** "ignored" ✓. Consequence: silent failure. The flood rule either applies to no one (flood victims refused) or, without its area limit, to everyone (leakage).
- `which tesseract ocrmypdf`: no output, neither installed.
- `brew install tesseract ocrmypdf` failed: `unknown or unsupported macOS version: "26.7.3" (MacOSVersion::Error)`, the same Homebrew error as Day 0. Not fighting it (curriculum fallback): OCR runs in Claude Code's workspace and only the OCR text output is committed.

### Build and results (Claude Code; `week03-04-capstone/`)
- 12 documents built from the spec with every defect planted (`corpus/build_corpus.py`, `corpus/ANSWER_KEY.md`); parsed to **342 records** in `rag/documents.jsonl` (`ingest/parse.py`, `rag/PARSE_REPORT.md`). OCR ran in Claude Code's workspace; text saved under `corpus/ocr/`, parser falls back to it on my Mac.
- **OCR character error rate (ANX-B p.1): 4.93%**, but 0.08% ignoring table borders misread as `|` or `_`. My 2% guess: the errors were in table lines, not letters. Split-table rows recovered: 40 of 40.
- Kerala pincodes recovered from the image: 24 of 24. Email: 54 sentences → 14 after removing quoted repeats. Header/footer lines removed: 44.
- **Fix that changed:** sorting blocks by x then y didn't fix the two-column page, because PyMuPDF returned both columns as one block; the parser finds the gap between columns and reads each side.
- **Would the off-the-shelf layout tool (pymupdf4llm) have fixed it?** Two columns: yes. Header/footer: only with flags set. Scanned table: no (0 of 40 rows). Email repeats: no. Pincode image: no, and it **drops the image without any warning**. Lesson: off-the-shelf tools fix layout, not content; the silent drop is the dangerous one.
- **Policy decisions added to the corpus:** clause 7.3 = voltage damage in both versions (v3.2 excludes; v4.0 covers with a stabiliser); Chennai circular overlaps 6 Kerala pincodes in Dec 2024; v4.0 adds a replaced-parts clause (90 days or remaining warranty, whichever is longer). 196 pre-2023 tickets have no policy in force → needs_human_review (kept as a test).
- **For ADR-008:** the FAQ and the AMC email have no validity dates and both contradict v4.0, so a date filter alone won't exclude them; a rule on document type is needed.

### Hour 2: ADR-008 (which clause is in force)
- My decisions: filter by date and region before retrieval, then fixed authority order (circular > policy in force), option B; FAQ and email are never a source for coverage (background only, labelled non-authoritative; v4.0 clause 12.3); the ticket's opened date decides the version; overlapping circulars (6 pincodes, Dec 2024) → needs_human_review until Halden decides; pre-2023 tickets → needs_human_review.
- Discovery questions for Halden listed in the ADR (dates, pincode lists as data, overlap rule, authoritative documents, pre-v3.2 policy).

### Day 15 status
Done once committed. Next: Day 16, chunking and retrieval, measured.
- **Labelling guide updated (Day 14.6 follow-up):** P3 now applies POL-4.0 clause 5.4 (part covered 90 days from fitting or remaining warranty, whichever is longer; review only if the fitting date is unknown). C5 follows the policy version in force (v3.2 not covered; v4.0 covered with a confirmed stabiliser, not covered if notes show none, review if not mentioned), and low voltage counts only with a plausibly voltage-related fault. Policy-clarified labels for the 4 disagreement tickets in `discovery/labels_policy_v4.csv` (2 decided, 2 still review); rounds 1 and 2 left untouched as evidence for the 86.7%.
