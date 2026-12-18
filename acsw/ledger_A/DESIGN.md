# Ledger A (chosen 2026-12-18): the judge's World holds the event ledger

Henri chose side A of the rule-11 tournament (`acsw/tournament/`), with what B taught kept.
Apply `prepare.patch` and `machine.patch` to an untouched `acsw2-phase0`.

## What changed from tournament A
- **Checkpoint event.** Every `ACSW_CHECKPOINT_EVERY` events (default 64) the machine appends one
  `checkpoint` event that holds its folded state (`Machine.state()`). Nothing is rewritten.
  A restart reads `World.ledger_read(since="checkpoint")`: the last checkpoint plus the tail after it.
- **No `World.approved()`.** If the machine is killed after the owner approved but before it logged the
  approval, the new instance asks again. That costs one touch and never adds a send.
- Kept: `went_out()` (sent folder) and `unanswered()` (mail taken but not yet answered; Zendesk tickets
  stay readable, so production has the same view).

## What we took from B
| B's lesson | Where it is in A |
|---|---|
| Keep the judge change small | `approved()` removed; the judge keeps 4 read views |
| A restart must not read the whole history | the checkpoint event (OCEL form, append-only) |
| Write the intent before every send | `send_planned` is logged before `World.send` |
| Finish a dead step from saved state; never re-store an id | deterministic entIds plus `issue()` skips a stored id; covered by the r6 cases |
| B's attack cases | all stay in the pool (`acsw/tournament/cases/`) |

What B could not do, and A can: recover mail taken from the inbox just before a kill
(`r6_finalA_kill_right_after_inbox_mail_taken`). B fails it. A passes because of `unanswered()`.

## Evidence (all re-runnable; `PHASE0=<acsw2-phase0> python3 acsw/tournament/score.py <patched dir>`)
- 50/50 cases (28 judge_v2, 14 tournament, 8 r6 written blind against this build), with checkpoints
  every 64 events and after every event. Phase-0 still 0.000, 10/10. Judge guard and selftest green.
- Kill at every World call, before and after it, in all 10 phase-0 scenarios: 0 failures
  (about 2,700 kills per setting, settings 64, 3 and 1).
- 20 Ents, 400 days: restart reads 13 events / 36 KB instead of 475 events / 97 KB.

## Known limits
- A checkpoint holds every finished deal, so it grows with history: 30 KB at 400 days for 20 Ents.
  The ledger is 211 KB with checkpoints against 88 KB without. In production finished deals stay in
  the DuckDB tables and are read by id, not loaded at restart.
- The World still cannot express unanswered quotes, partial quantities, returns or credit notes.
- Owner questions from the tournament stay open (7-day duplicate window, a buyer who never answers).
