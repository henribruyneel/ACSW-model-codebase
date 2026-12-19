# Side A: the judge holds the ledger (ADR-001), the machine replays it

## Where state lives
- ENT store (World.ents): only 19770-3 records. No deal state or "no" is ever written there.
- Ledger (World._ledger, prepare.py): append-only JSON lines. `ledger_append(event)` stamps
  `id` (E1..), `time` (World today), `tick`, stores an immutable str, returns a copy;
  `ledger_read()` returns fresh copies. One World = one ledger: no files, cwd or globals.
- Read-only views of what the World knows and a killed machine cannot: `went_out(aid, to, type, deal)`
  (sent folder), `unanswered()` (mail out, not acked), `approved(deal, sends)` (unused approval).
- OCEL 2.0 shape: objects = deal / ent / ref; types `mail_in`, `mail_done`, `deal_opened`,
  `deal_updated`, `send_planned`, `ent_marked` (a "no"; a cancel is its `deal_opened`).

## How the machine uses it
- One write path: `log()` appends, `apply()` folds the event into memory; `__init__` applies all
  of `ledger_read()`, so a fresh instance has the old one's state by construction.
- Mail is logged (`mail_in`) before any is acted on, `mail_done` after; open mail is replayed.
  Replay-safe: a deal keeps the mail that opened it (`src`); an entId hashes its cause and `issue()`
  skips a stored id; a send is logged (`send_planned`, approval id) before it goes, once.
- Fresh instance, first tick: re-send planned sends `went_out` says did not go out; send the
  quote_request of a renewal opened but not sent; take `unanswered()` mail not in the ledger;
  replay open mail; reuse an approval a killed instance got. Checked by killing before and after
  EVERY effectful World call in all 40 pool scenarios: same records, sends and acks.
- From the ENT store, not the ledger: term end, balances, pool, closed Ents. A mail's Ent: the
  holder's own before one it got seats on, in life before closed, then newest. Rule 5 per holder:
  balance = its records on the Ent (a transfer recipient moves its own seats); move a whole count
  >= 1, at most balance - its allocated seats - its seats in a transfer whose notice is out. Only
  the Initial's holder cancels, says no, changes contact. A transfer acked after the Ent closed
  only lands. Rule 2: an Ent lives to its term end; closed = a Terminated/Lapsed record. A cancel
  outranks a later "no". A reply must answer a send ACSW made on that deal; a second, different
  answer to it (new PO number) only lands (`by_<type>`). A "no"/cancel stops a renewal still being
  quoted; once its supplier PO is out the term is bought, delivered, and the next turn stops.
  A request whose Start/End is no date, or ends before it starts, lands unreadable: no deal, no state.

## Known limits
- A restart reads `ledger_read()` once + `ent_store()`; full replay, no snapshots, so the read grows
  with the run (case_25 last restart: 20 events, 4179 bytes).
- Kill right after the owner REFUSED with corrections: asked again (a touch, never a send). A send
  the World refused (unapproved) is re-tried once by a fresh instance.
- Owner questions: a buyer who never answers keeps the renewal open; the 7-day duplicate window;
  Lapsed/Terminated takes the Initial holder's seats, seats a recipient got stay.
