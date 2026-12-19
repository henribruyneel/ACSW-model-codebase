# Rule 11 tournament: A (judge holds the ledger) vs B (machine's own ledger file)

Rule 11 says state is the record: if a fresh machine takes over mid-run, it carries on as if nothing happened.
Two sides built competing designs on copies of the phase-0 judge, and Henri's phase-0 was not touched.
- A: the judge World holds an append-only OCEL-style event ledger, and the machine replays it on start.
- B: the judge only names the run (a uuid), and the machine keeps an append-only JSONL file of state snapshots.

Every round had four steps:
- Each side rebuilt its own copy.
- Each side's attacker read the other side's code and wrote cases to break it.
- A referee who never read either side's code accepted a case only if it follows from rules 1–11 and ADR-001, and a correct design of either kind could pass it.
- Accepted cases joined the pool for both sides.

The scorer (`score.py`) applies three gates before it counts any case:
- Judge functions may only be added to, never changed.
- The judge's selftest still passes.
- Phase-0 still scores 0.000, with 10/10 jobs.

## Score per round

| Round | A after build | A after attacks | B after build | B after attacks |
|---|---|---|---|---|
| 1 | 28/28 | 30/31 | 28/28 | 28/31 |
| 2 | 31/31 | 31/34 | 31/31 | 32/34 |
| 3 | 34/34 | 35/37 | 34/34 | 35/37 |
| 4 | 37/37 | 38/40 | 37/37 | 38/40 |
| 5 | 40/40 | 40/42 | 40/40 | 40/42 |
| final | **42/42** | | **42/42** | |

The referee accepted 14 attack cases (`cases/`) and rejected 6.
The size of each side's change, in lines:

| | Judge | Machine |
|---|---|---|
| A | 31 | 289 |
| B | 5 | 218 |

## What the score does not settle

A panel of three judges reviewed the designs, each through one lens. The two size checks were re-run by hand.

| Lens | Winner | Main reason |
|---|---|---|
| ADR-001 / standards fit | A (high) | A's log is typed events about objects (deal, Ent, mail). B's is whole-state snapshots, and B says itself it is not OCEL. |
| Production for years | A (high) | **Ledger size, 20 Ents over 400 days:** A 88 KB, B 5.2 MB, and B's run is 14× slower. **B in a new working folder** (a lost ledger file) re-runs the renewal, so the supplier gets a second PO. |
| Integrity of the experiment | B (medium) | B changes the fixed judge less. Two of A's judge additions, `unanswered()` and `approved()`, read close to the judge's own state. Stubbing them out still scores 42/42, so the score does not depend on them. |

Both sides had to add the same read-only "sent folder" to the World (`went_out` / `sent_out`).
A machine killed between deciding and sending cannot tell, from anything it stored itself, whether the mail went out.
Only the system that sends can tell: in production, the mailbox or Zendesk's outbound log.

## Recommendation (Henri's decision)

The recommendation is A, with two parts taken from B:
- **A bounded restart from B.** A periodic checkpoint event, folded from the ledger, so a restart reads the last checkpoint plus the events after it. That gives the one-page state of the master prompt.
- **Fewer judge additions.** Drop `approved()`: the machine should log the approval itself. Keep `unanswered()` only because Zendesk tickets stay readable until solved.

A's ledger in memory is a stand-in. In production it becomes a DuckDB events table, written before each send, with a single writer.

## Reproduce

Apply `A/*.patch` or `B/*.patch` to a copy of acsw2-phase0, then run:

```
PHASE0=<acsw2-phase0 dir> python3 score.py <patched dir>
```
