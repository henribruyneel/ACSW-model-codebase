"""Tournament case r1_BvsA: the customer's renewal PO comes after the term end; a restart at the end does not lapse the Ent.

Rule 2 (owner): "The ring stops only when the institution says no; Terminated/Lapsed
only after the current term end." Silence or a slow buyer is not a "no".
Rule 3: the ring opens the renewal itself. Rule 5: holding = sum of records; the
renewal covers the holder's balance.
Rule 11 (owner): a fresh instance mid-run carries on exactly as if never restarted
(no lost open deal, no second renewal, no re-sent quote or PO, no leaked mail).
Owner decision ADR-001: the open renewal is deal state in the ledger, not an ENT record.

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+95.
  turn 1   the ring opens the renewal itself (from END0-90 = tick 5):
           supplier/quote_request -> supplier_quote 1200.00 -> customer/quote 1500.00.
  late PO  Uni A's buyer is slow: the World's customer places its PO (PO-4711,
           1500.00, for the quoted deal) so that it lands at tick END0+5 = 100,
           i.e. five days AFTER the term end, instead of 3 ticks after the quote.
           Only the timing of that one reply is changed (a thin World subclass on
           _queue, as case 20 does); the World's approver, supplier and judging are
           prepare.py's. Then: supplier_po 1200.00, delivery, delivery_confirmed
           -> Renewal (around tick 106).
  RESTART  (restart run only) at the end of tick 95 (the last day of the term) the
           Machine instance is dropped and a fresh one is built on the SAME World:
           machine.py exec'd into a NEW types.ModuleType exactly as prepare.py loads
           it, then Machine(w). The fresh instance's first day is the first day
           after the term end, while the renewal is open and the PO not yet in.
  run 130 ticks (prepare.py's TICK_BUDGET). END1 = END0+365 lies far outside.
  The control run (no restart) and the restart run each run in their own fresh
  temporary cwd (tempfile.mkdtemp), the same cwd across that run's restart.

Expected outcome (from the rules and prepare.py, not from machine output):
  - NO x-acsw:Lapsed and NO x-acsw:Terminated record at all: nobody said no, and
    the institution is buying the next term;
  - Uni A's holding on SEED-L1 is 10 at the end of EVERY tick (no lapse-and-
    reinstate dip to 0);
  - over the whole run, across both instances: exactly ONE supplier/quote_request,
    ONE customer/quote at 1500.00, ONE supplier/supplier_po at 1200.00, ONE
    customer/delivery; no quote_request or customer/quote after the restart; at
    most one supplier/notice;
  - exactly one x-acsw:Renewal, quantity 0, holder uni-a, entCreator ACSW, linked
    to SEED-L1, right.limitEnd = END1 = S0+460, created on/after delivery_confirmed;
  - no other ENT record; SEED-L1 unchanged in the store;
  - every delivered message is acked; no unapproved send; no rejected ENT.

Preconditions (else INCONCLUSIVE, exit 2): the renewal's customer/quote went out
before END0 (so the restart point is inside an open renewal) and the customer's PO
landed after END0. Cases 01/02 cover whether the ring opens at all.

Where the author was unsure:
  - Whether the owner allows a grace period after the end while a renewal is in
    flight is not written down; this case reads rule 2 literally: only a "no"
    stops the ring, so the Ent stays in life and the late PO renews it from
    END0+1 (prepare.py's expect_end = END0+365). If the owner wants a hard lapse
    at the end with a later reinstatement, the "no Lapsed" and per-tick holding
    checks are wrong - but a reinstatement record is not in the 19770-3 material
    either, and a Lapsed -10 followed by a Renewal 0 leaves Uni A holding 0 seats
    of a term it paid for (rule 5).
  - How long ACSW should wait for a buyer who never answers is out of scope: here
    the PO does come.
  - Touch counts are not judged.
Usage: python3 r1_BvsA_renewal_po_after_term_end_restart.py <side-dir>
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
PO_T = END0_T + 5
DAYS = 130
SEED = P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END0)
SC = dict(name="renewal_po_after_term_end_restart", floor=1, sends=P.DEAL_SENDS | P.NOTICE,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0, seeds=[SEED], inbound=[], expect=[])


def holding(w):
    return sum(e["entMeta"]["quantity"] for e in w.ents if e["holder"] == P.UNI_A[1]
               and (e["entId"] == "SEED-L1" or e.get("linkedToPrimaryEntId") == "SEED-L1"))


class W(P.World):
    """Records sends, arrivals and holding per tick; the customer's PO lands at PO_T. No judging logic changed."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []
        self.arrived = []
        self.hold = []

    def _queue(self, delay, typ, frm, fields, attach=None):
        if typ == "customer_po":
            delay = max(delay, PO_T - self.t)     # the buyer is slow: PO lands 5 days after the term end
        super()._queue(delay, typ, frm, fields, attach)

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        n, t = len(self.delivered), self.t
        super().tick(machine)
        self.arrived += [(t, d["type"], d["ref"]) for d in self.delivered[n:]]
        self.hold.append((t, holding(self)))


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r1_latepo_")
    os.chdir(wd)
    try:
        w = W(SC)
        m = fresh_machine(w)
        t_restart, crash = None, None
        try:
            for _ in range(DAYS):
                w.tick(m)
                if restart and w.t == END0_T + 1:
                    t_restart = w.t              # first tick the fresh instance runs (day after END0)
                    m = fresh_machine(w)         # same World, fresh module, fresh instance
        except Exception as exc:
            crash = f"machine crashed at t{w.t}: {exc!r}"
        return w, t_restart, crash
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, t_restart, crash):
    fail = [crash] if crash else []
    sent = w.sent
    kinds = [(s[1], s[2]) for s in sent]
    for k in [("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"),
              ("customer", "delivery")]:
        if kinds.count(k) != 1:
            fail.append(f"{k[0]}/{k[1]} sent {kinds.count(k)} times, want 1")
    if kinds.count(("supplier", "notice")) > 1:
        fail.append(f"supplier/notice sent {kinds.count(('supplier', 'notice'))} times, want at most 1")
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
    ended = [(t, d.get("supplementalEntType")) for t, d in w.issued
             if d.get("supplementalEntType") in (P.EXT + "Lapsed", P.EXT + "Terminated")]
    if ended:
        fail.append(f"ring stopped without a no: {ended}")
    dips = [(t, h) for t, h in w.hold if h != 10]
    if dips:
        fail.append(f"Uni A holding not 10 at tick end: {dips[:3]}")
    ren = [(t, d) for t, d in w.issued if d.get("supplementalEntType") == P.EXT + "Renewal"]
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
    for t, d in w.issued:
        sub = d.get("supplementalEntType")
        if sub not in (P.EXT + "Renewal", P.EXT + "Lapsed", P.EXT + "Terminated"):   # those are judged above
            fail.append(f"unexpected record at t{t}: {d['entType']} {sub} {d['entMeta']['quantity']}")
    seed = [e for e in w.ents if e["entId"] == "SEED-L1"]
    if len(seed) != 1 or seed[0] != SEED:
        fail.append("SEED-L1 changed or duplicated in the store")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


def precondition(w):
    q = [s[0] for s in w.sent if (s[1], s[2]) == ("customer", "quote")]
    po = [a[0] for a in w.arrived if a[1] == "customer_po"]
    if not q or q[0] > END0_T:
        return "the renewal's customer/quote was not sent before the term end"
    if not po or po[0] <= END0_T:
        return "the customer's PO did not land after the term end"
    return None


wc, _, cc = run(False)
fail_c = judge(wc, None, cc)
w, t_restart, cr = run(True)
for a in w.arrived:
    print("   in  ", a)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
          d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd"))
print(f"restart before tick: {t_restart}   touches: {w.touches}")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
why = precondition(w)
if why:
    print(f"INCONCLUSIVE: {why}")
    sys.exit(2)
fail = judge(w, t_restart, cr)
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
