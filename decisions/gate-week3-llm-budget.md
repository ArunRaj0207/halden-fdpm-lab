# Week 3 gate: LLM budget and providers

**Status:** Accepted · 2026-12-22 · before Day 15

## Context
Weeks 1-2 needed almost no LLM calls. Week 3 onward needs many: Day 17 (50 tickets per provider), Day 22 (60 golden tickets), Day 24 (300 tickets per configuration). OpenRouter's free tier allows 20 requests/min and 50/day, far below that. The curriculum requires a working high-volume provider before Day 15.

## Options considered
1. **Groq as primary**: fast, OpenAI-compatible, per-model free caps (requests/min, tokens/min, tokens/day).
2. **Add another no-card provider** (Cerebras, or OpenRouter with more credit).
3. **Split every bulk run across days** under OpenRouter's 50/day.

## Decision
**Groq is the primary provider** (Day 0 check: PASS, re-checked 2026-12-22). OpenRouter (`openrouter/free`) and Gemini are fallbacks: OpenRouter for overflow and the Day 17 comparison, Gemini only for small runs (low daily caps) and as the Day 23 judge from a different model family. All calls go through the OpenAI-compatible client with the provider as a config value, and every call is counted by `src/halden_fdpm_lab/llm_budget.py` (per provider, per day).

## Consequences
- **Easier:** Day 17, 22 and 24 runs fit in one sitting on Groq; switching provider is a config change.
- **Harder:** Groq is blocked on my company network, so LLM runs happen off that network (evenings). Groq's caps are per model and change without notice: check Settings → Limits on the day of each bulk run and log the figures with the date.
- **Rule:** bulk runs are spread or paused when the counter nears a provider's daily cap; never switch to a paid model slug.

## What would make us revisit this
Groq's free caps tighten below a Day 24 run (300 tickets × 3 configurations), Groq becomes unreachable, or a run needs a model family Groq doesn't offer.
