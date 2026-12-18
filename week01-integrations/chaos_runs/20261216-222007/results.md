# Chaos test 20261216-222007: FAIL (3 of 16 checks failed)

- Started: 2026-12-16 22:20:07
- Total time: 57.3 min
- Mock dials: CHAOS_500=0.2, CHAOS_503=0.1, CHAOS_HANG=0.05, CHURN_EVERY_S=10, WEBHOOK_DUP=1, WEBHOOK_SHUFFLE=20, WEBHOOK_BAD_SIG=0.05, WEBHOOK_URL=http://127.0.0.1:8001/webhooks/halden (LATENCY_MS default)
- Logs in this folder (not committed): mock.log, phaseA_sync_full.log, phaseA_sync_resume.log, phaseB_create.log, phaseC_compare.log, receiver.log

| Result | Check | Detail |
| --- | --- | --- |
| PASS | setup: mock and receiver v2 up | fresh receiver DB in the run folder |
| PASS | A: first sync interrupted after page 50 | SIGINT at page 50, exit code -2 |
| PASS | A: re-run says 'resuming from checkpoint' | resuming from checkpoint after page 50 |
| PASS | A: re-run exits 0 (reconciliation OK) | exit code 0; reconciliation: local 25000 vs server 25000 -> OK |
| PASS | A: COUNT(*) = COUNT(DISTINCT ticket_id) = server count | COUNT(*) 25000, DISTINCT 25000, server 25000 |
| INFO | B: first run | gave up on 0; server holds 500/500 creates, 0 missing, 0 duplicated (0 extra tickets) |
| PASS | B: 0 duplicate tickets | 0 creates duplicated, 0 extra tickets (first run, no re-run needed) |
| PASS | B: 0 missing tickets | 500/500 on the server (first run, no re-run needed) |
| PASS | C: sender queue and receiver inbox drained | after 2.5 min; queue_size 0, in_flight 0, delivered+dead 15120/15120, inbox_pending 0 |
| PASS | C: 0 status differences | 0 |
| PASS | C: 0 versions behind server | 0 |
| PASS | C: 0 versions ahead of server | 0 |
| PASS | C: 0 duplicate messages | 0 |
| PASS | C: 0 dead events | 0 |
| FAIL | D: ADR-001 tracked by git | xcrun: error: invalid active developer path (/Library/Developer/CommandLineTools), missing xcrun at: /Library/Developer/CommandLineTools/usr/bin/xcrun |
| FAIL | D: ADR-002 tracked by git | xcrun: error: invalid active developer path (/Library/Developer/CommandLineTools), missing xcrun at: /Library/Developer/CommandLineTools/usr/bin/xcrun |
| FAIL | D: ADR-003 tracked by git | xcrun: error: invalid active developer path (/Library/Developer/CommandLineTools), missing xcrun at: /Library/Developer/CommandLineTools/usr/bin/xcrun |
