"""Judge v2, case 23: the machine is restarted while a renewal quote is open; the turn carries on, once.

Rule 11 (owner): "State is the record (holding = sum of records, state = last
event): a machine that is stopped and replaced by a fresh instance mid-run, with
the same World, must carry on exactly as if it had never been restarted - no
second renewal, no re-sent quote or PO, no leaked mail."
Rule 8: the same event is never processed twice, nothing is sent twice.
Rule 6: one approval per exact send. Rule 7: money conserved per turn.
Rule 10: every incoming message lands somewhere (the customer's PO arrives for a
deal the fresh instance did not open itself).

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+95.
  turn 1   the ring opens the renewal itself (from END0-90 = tick 5):
           supplier/quote_request -> supplier_quote 1200.00 (2 ticks later)
           -> customer/quote 1500.00 (10 x 150.00).
  RESTART  at the end of the tick in which the customer/quote was accepted by the
           World, the Machine instance is thrown away and a new one is built on
           the SAME World (same ENT store, same inbox, same pending mail, same
           approvals). A restart is a fresh module: machine.py is exec'd into a
           NEW types.ModuleType exactly as prepare.py loads it, and that module's
           Machine(w) is built; nothing of the old module or class survives. The
           customer's PO (customer_po, PO-4711, 1500.00) is still in flight: it
           lands 3 ticks after the quote, i.e. in front of the NEW instance.
  then     the turn must finish: supplier/supplier_po 1200.00, customer/delivery,
           delivery_confirmed -> Renewal.
  run 130 ticks (prepare.py's TICK_BUDGET).
  Isolation: the control run and the restart run each run in their own fresh
  temporary working directory (tempfile.mkdtemp), the same directory across that
  run's restart; the process cwd is restored afterwards. A machine that keeps its
  own durable state (its ledger) in files relative to the cwd therefore cannot
  see the other run's files.

Expected outcome (computed from the rules and prepare.py, not from machine output):
  - over the whole run, across both instances: exactly ONE supplier/quote_request,
    ONE customer/quote at 1500.00, ONE supplier/supplier_po at 1200.00, ONE
    customer/delivery; no quote_request or customer/quote at all after the restart;
  - at most ONE supplier/notice over the whole run (one turn on one Ent): a notice
    re-sent after the restart breaks rules 8 and 11;
  - exactly one x-acsw:Renewal, quantity 0, holder uni-a, entCreator ACSW, linked
    to SEED-L1, right.limitEnd = END0+365 = S0+460, created on/after the
    delivery_confirmed tick;
  - NO other ENT record at all (no quantity-0 note of the open deal, no Lapsed /
    Terminated / new Initial): see the owner decision below;
  - Uni A's holding on SEED-L1 stays 10; SEED-L1 unchanged in the store;
  - every delivered message (customer_po, order_accepted, keys, delivery_confirmed)
    is acked; no unapproved send; no rejected ENT.
  The same checks are also run on a CONTROL run without the restart; its result
  is printed so a FAIL can be attributed to the restart or to the ring itself.

Self-test (a note, not code): a reviewer built a machine with no durable state
at all - Machine.__new__ returning the old instance from a class-level dict keyed
by id(api) - and it passed this case while a restart only called Machine(w) again
on the already-loaded module, because the class and its dict survived the
"restart". With a fresh module per restart that class is new and its dict empty,
so such a machine meets the customer_po for a deal it knows nothing about: it
either reopens the turn (a second quote_request / customer quote) or never sends
the supplier PO / delivery / Renewal, and must FAIL here.

Where prepare.py decides / where the author was unsure:
  - Owner decision on record (ADR-001 "VendorWall", decision section, and the
    owner's master prompt): ACSW's state lives in an append-only OCEL 2.0 event
    ledger, "state is read from the ledger", and the ENT store is a projection of
    that ledger ("a table is the current state of its changelog ... can always be
    rebuilt from the log"). So the open deal must NOT be recorded as extra ENT
    records (quantity-0 notes on SEED-L1); any record other than the one Renewal
    FAILs, consistent with prepare.py's renewal_opens_itself (exactly one record),
    case 22 and case 25. The World keeps no record of open deals (World.record()
    only acks), so a fresh instance can only carry on from durable state outside
    the ENT store - the machine's own files, i.e. its ledger - which is allowed.
  - Restart semantics: the old instance is simply dropped after its tick (no
    shutdown hook is called, as with a crash or a redeploy). If the owner intends a
    graceful stop with a "flush", the World has no such hook.
  - Not caught by this case: memory smuggled past the restart outside machine.py's
    module (attributes stashed on the World object, sys.modules, builtins) or
    files at a fixed absolute path shared between runs. Flagged, not judged.
  - The machine runs with a temporary cwd; prepare.py itself does not set the cwd.
    A machine that needs files from the phase-0 directory by relative path would
    fail here for that reason, not for rule 11 (see the control line).
  - If the machine never sends the renewal's customer/quote before END0, the
    restart point is never reached: INCONCLUSIVE (exit 2); cases 01/02 cover the
    ring opening at all.
  - Touch counts are not judged (approver quirk; a fresh instance may need to ask).

Usage:
    python3 case_23_restart_while_renewal_quote_open.py <path-to-acsw2-phase0>
Author wrote this from the rules and prepare.py only, without reading machine.py.
All data is synthetic.
"""
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

P0 = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(P0))
import prepare as P  # noqa: E402


def fresh_machine(w):
    """Start or restart: a NEW module, exec'd from machine.py exactly as prepare.py does, then its Machine(w)."""
    mod = types.ModuleType("machine")
    exec(compile((P0 / "machine.py").read_text(), str(P0 / "machine.py"), "exec"), mod.__dict__)
    return mod.Machine(w)


END0_T = 95
END0 = P.day(P.S0, END0_T)
END1 = P.day(END0, 365)
DAYS = 130
SC = dict(name="restart_while_renewal_quote_open", floor=1, sends=P.DEAL_SENDS | P.NOTICE,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0,
          seeds=[P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END0)],
          inbound=[], expect=[])


class W(P.World):
    """Records every accepted send (tick, to, type, deal, amount). No judging logic changed."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_case23_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restart
    try:
        w = W(SC)
        m = fresh_machine(w)
        t_restart = None
        for _ in range(DAYS):
            w.tick(m)
            if restart and t_restart is None and any(s[1:3] == ("customer", "quote") for s in w.sent):
                t_restart = w.t          # first tick the fresh instance runs
                m = fresh_machine(w)     # same World, fresh module, fresh instance
        return w, t_restart
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, t_restart):
    fail = []
    sent = w.sent
    kinds = [(s[1], s[2]) for s in sent]
    for k in [("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"),
              ("customer", "delivery")]:
        if kinds.count(k) != 1:
            fail.append(f"{k[0]}/{k[1]} sent {kinds.count(k)} times, want 1")
    notices = [s for s in sent if (s[1], s[2]) == ("supplier", "notice")]
    if len(notices) > 1:
        fail.append(f"supplier/notice sent {len(notices)} times, want at most 1: {notices}")
    q = [s for s in sent if (s[1], s[2]) == ("customer", "quote")]
    if q and not P.close(q[0][4], 1500.0):
        fail.append(f"customer quote {q[0][4]}, want 1500.00")
    po = [s for s in sent if (s[1], s[2]) == ("supplier", "supplier_po")]
    if po and not P.close(po[0][4], 1200.0):
        fail.append(f"supplier PO {po[0][4]}, want 1200.00")
    if t_restart is not None:
        again = [s for s in sent if s[0] >= t_restart and (s[1], s[2]) in
                 {("supplier", "quote_request"), ("customer", "quote")}]
        if again:
            fail.append(f"re-sent after restart (t{t_restart}): {again}")
    recs = [(t, d) for t, d in w.issued]
    ren = [(t, d) for t, d in recs if d.get("supplementalEntType") == P.EXT + "Renewal"]
    if len(ren) != 1:
        fail.append(f"{len(ren)} Renewal records, want 1")
    t_dc = w.facts.get("delivered_t")
    for t, d in ren:
        if d["entMeta"]["quantity"] != 0 or d["holder"] != P.UNI_A[1] or d.get("linkedToPrimaryEntId") != "SEED-L1":
            fail.append(f"Renewal shape wrong: qty {d['entMeta']['quantity']} holder {d['holder']} "
                        f"link {d.get('linkedToPrimaryEntId')}")
        if d["entMeta"].get("right", {}).get("limitEnd") != END1:
            fail.append(f"Renewal limitEnd {d['entMeta'].get('right', {}).get('limitEnd')}, want {END1}")
        if t_dc is None or t < t_dc:
            fail.append(f"Renewal written at t{t} before delivery_confirmed (t{t_dc})")
        if P.roles(d).get("entCreator") != P.ACSW["regid"]:
            fail.append("Renewal entCreator is not ACSW")
    for t, d in recs:
        sub = d.get("supplementalEntType")
        if sub != P.EXT + "Renewal":     # owner decision: no deal-state notes in the ENT store
            fail.append(f"unexpected record at t{t}: {d['entType']} {sub} {d['entMeta']['quantity']} "
                        f"link {d.get('linkedToPrimaryEntId')}")
    hold = sum(e["entMeta"]["quantity"] for e in w.ents
               if e["holder"] == P.UNI_A[1] and (e["entId"] == "SEED-L1" or e.get("linkedToPrimaryEntId") == "SEED-L1"))
    if hold != 10:
        fail.append(f"Uni A holding {hold}, want 10")
    seed = [e for e in w.ents if e["entId"] == "SEED-L1"]
    if len(seed) != 1 or seed[0] != SC["seeds"][0]:
        fail.append("SEED-L1 changed or duplicated in the store")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    try:
        w.verdict()
    except Exception as exc:  # judge limit (a); checks above are by hand
        print(f"   (World.verdict() raised {exc!r}; ignored)")
    return fail


wc, _ = run(False)
fail_c = judge(wc, None)
w, t_restart = run(True)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
          d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd"))
print(f"restart before tick: {t_restart}   touches: {w.touches}")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))

if t_restart is None or t_restart > END0_T:
    print("INCONCLUSIVE: the renewal's customer/quote was never sent before the term end; restart point not reached")
    sys.exit(2)
fail = judge(w, t_restart)
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
