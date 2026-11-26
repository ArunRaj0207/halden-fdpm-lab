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

### 5. Groq unavailable
- **Symptom:** <describe exactly what failed: signup, key creation, or API calls>.
- **Decision:** Use Gemini and OpenRouter instead. The pipeline calls providers through the OpenAI-compatible client, so a swap means changing a base URL, key and model name.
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
- **Action:** <retried / switched model to ___ / deferred>. Gemini isn't needed until Week 3.
- **Lesson:** A 503 is transient and a 4xx is my mistake. Retry the first, fix the second.

### 8. Supabase connection string rejected
- **Symptom:** The check failed before connecting.
- **Exact error:** `missing "=" after "<password fragment>" in connection info string` *(redacted)*
- **Root cause:** The driver fell back to parsing the value as `key=value` pairs, because it didn't see a valid URL.
- **Verification:** `.env` started with `postgres...`, so I inspected the value with a script that prints only the first 16 characters and counts.
- **Fix:** <what you changed>.
- **Security note:** The error text echoed part of my database password, so I reset the password. I redact errors before sharing them.

### 9. Supabase connection timeout
- **Symptom:** The check reached the server and then timed out on port 5432.
- **Exact error:** `connection to server ... port 5432 failed: could not receive data from server: Operation timed out`
- **Hypotheses:** (1) My network blocks 5432. (2) The connection was too slow. (3) The project wasn't ready.
- **Root cause:** <what turned out to be true>.
- **Fix:** <port 6543 / hotspot / waiting / other>.
- **Lesson:** Client networks block database ports. Test the port with `nc -vz` before debugging the app.

### Day 0 result
- Providers passing: OpenRouter, <Gemini if it recovered>, DuckDB, Supabase.
- Free-tier limits noted: <Gemini and OpenRouter daily caps>.
- Deferred: Groq, ngrok (Day 5), Node.js (Day 6), Bruno (Day 2).
- Security check: `.env` is in `.gitignore` and absent from the published repo.

### Interview story from today
When tooling is blocked, name the blocker, choose a smaller path that preserves the goal, and log what you traded away.