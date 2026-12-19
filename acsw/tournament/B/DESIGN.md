# Side B: rule 11 (restart) design
## Judge change (prepare.py, 5 added lines): `World.__init__` ends with `self.run_id = uuid4().hex`
(new per World: runs never share a ledger) and read-only `World.sent_out(approval_id, to, type, deal)`: the
sent folder (approval item the World marked used on that send). Nothing else in the judge changes.
## Where state lives
- ENT store: only real 19770-3 records. No deal-state notes, no record for an early "no" (ADR-001).
- Working state `STATE` = deals, seen, marks, renewing, closed, n (entId counter), pending
  (mail taken, not yet handled), refs (mail handled), done (sends made, "deal/to/type").
- Ledger `./acsw-ledger-<run_id>.jsonl`, append-only; each line starts with "\n" (a torn tail stays apart):
  `{"day","m","state"}` full working state after a finished step; m = ENT records it saw;
  `{"sent": key, "aid": approval}` intent, written BEFORE that send goes to the World.
## When it writes: on_tick takes the inbox into `pending`, saves (write-ahead); per mail: handle, drop,
save; maintain (renewals, Lapsed, Terminated), save. A state line is written only when it changed.
## What a restart reads: `Machine.__init__` reads the ledger backwards in 1 KiB blocks: the trailing `sent`
lines, then the last whole state line; nothing older. case_25, last restart: 2048 bytes read (ledger 19450).
Each trailing `sent` intent is asked of `World.sent_out`: went out -> in `done`, never sent again (rule 8);
did not go out (killed just before the send) -> the replay makes it, once (rule 11, turn still finishes).
If the old instance died mid-step (mail still pending, a `sent` line or ENT records past m), the new
one first finishes that step, replaying it from the saved state with three guards:
- a send in `done` is never made again; an unsent intent is re-sent under the same mandate or a new approval;
- an ENT whose entId is already in the store is not rewritten (ids are deterministic from the saved n);
- decisions read the store cut at m (as the dead step saw it): a half-written allocation is not refused.
## Other rules defended
- owner refuses an approval: nothing sent, mail acked, deal parked, after a restart too (rules 6, 10).
  Deal mail is acted on only after the send it answers went out (`AFTER`); else `out_of_turn`.
- a "no"/cancel stops a renewal only until its supplier PO is out; an ordered turn is delivered and
  recorded, and Lapsed/Terminated follow the END of that turn (rules 2, 7).
- rule 5 is per holder: pool = that holder's records on the Ent minus AllocationReceived, less THAT holder's
  transfers in flight. A transfer recipient allocates and transfers onward from its own seats.
- Lapsed/Terminated take the balance less seats in a transfer still in flight; its ack moves them (never < 0).
- mail for an Ent/deal never opened or closed, unknown/unparsable mail: acked, nothing moved (rule 10).
  A request whose Start/End is not a real date (2028-02-30) is unparsable: no deal, nothing bought, no record.
- An Ent is closed if this run closed it OR the store already holds its Lapsed/Terminated (history): it is
  never lapsed again, and a "no"/cancel/allocation lands on the holder's Ent still in life, else the newest.
## Checked: kill before/after EVERY send/ENT, approval, record; one or two kills in a row; all 42 pool cases pass.
## Known limits
- The cwd must be the same across a restart (one ledger file per World is left there). A World without
  `sent_out` (original judge): an intent counts as sent (at-most-once).
- Restart cost O(state size) (refs, seen grow), not O(history); not OCEL 2.0; identical mail within 7 days
  is one event (case 11); a refused deal is parked.
