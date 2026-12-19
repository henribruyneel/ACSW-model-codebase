"""Tournament r3 (B vs A): a "no" that arrives after the customer's PO and the supplier order are both out stops the NEXT turn; the term already ordered is delivered, across a restart.

Rule 2 (owner): "The ring stops only when the institution says no; Terminated/Lapsed
only after the current term end."
Rule 4: "In-life and Quote at once." A "no" that arrives while the renewal is being
QUOTED stops that renewal (case 02, case 08). Once the institution's own PO for the
quote has arrived and ACSW has placed the supplier order on it, the quote stage is
over: the term is ordered on both sides.
Rule 7: "Money conserved per turn." With the customer PO (1500.00) and the supplier
PO (1200.00) both out, the turn's money is committed on both sides. Dropping the
turn there leaves ACSW having bought a term from the supplier (its keys arrive) that
nobody holds: the supplier is paid, the customer gets nothing for its PO.
Rule 6: every outward send needs an approval covering that exact send (the turn's
delivery is covered like any other). Rule 10: every incoming message lands.
Rule 11 (owner): a machine stopped and replaced by a fresh instance mid-run carries
on exactly as if never restarted - no lost "no", no second renewal, no re-sent PO.
Owner decision (ADR-001): the "no" and the open turn are ledger state, not ENT records.
Case 02 / 08: "no" while the renewal is being quoted (before any PO) -> stop.
Case 18: cancel after the next term was delivered AND confirmed -> ends at the next
term's end. Case 24: "no" before the renewal window. No case puts the "no" in the gap
between "both POs out" and "delivered". A ring that treats every open renewal as
"being quoted" drops the keys it paid for and lapses the Ent at the OLD term end.

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+95.
  turn 1   the ring opens the renewal itself (from END0-90 = tick 5):
           quote_request -> supplier_quote 1200.00 -> customer/quote 1500.00 ->
           customer_po PO-4711 -> supplier/supplier_po 1200.00 (tick t_po).
  t_po+1   Uni A: no_renewal for Lumen Analytics Pro. Injected by a thin World
           subclass with prepare.py's own World._queue at the moment the World
           accepts the supplier PO; nothing in the judging logic is changed.
           (prepare.py's supplier: order_accepted at t_po+2, keys at t_po+4.)
  RESTART  (restart run only) at the end of tick t_po+1 (the "no" has been read by
           the old instance), the Machine instance is dropped and a fresh one is
           built on the SAME World exactly as case 23 does it (machine.py exec'd
           into a NEW types.ModuleType, then Machine(w)). order_accepted, keys and
           the customer's delivery_confirmed land in front of the fresh instance.
  then     the ordered term is delivered (customer/delivery, delivery_confirmed ->
           Renewal to END1 = S0+460); turn 2 (due from END1-90 = tick 370) never
           opens; the Ent lapses after END1.
  run 475 ticks. The control run (no restart) and the restart run each run in
  their own fresh temporary cwd (tempfile.mkdtemp), the same cwd across that run's
  restart; the process cwd is restored afterwards.

Expected outcome (computed from the rules and prepare.py, not from machine output):
  - exactly ONE of each deal send over the whole run: supplier/quote_request,
    customer/quote 1500.00, supplier/supplier_po 1200.00, customer/delivery (the
    ordered turn); after the "no" arrives the only deal send allowed is that
    customer/delivery; no turn-2 send at all; at most one supplier/notice;
  - exactly two records, both uni-a Supplemental, entCreator ACSW, linked to SEED-L1:
      x-acsw:Renewal  0   right.limitEnd END1, written on/after delivery_confirmed;
      x-acsw:Lapsed  -10  entCreationDate strictly after END1, within the run;
    in particular NO Lapsed/Terminated between END0 and END1, no second Renewal,
    no Terminated, no other record;
  - Uni A's holding on SEED-L1 is 10 at every tick end up to END1, 0 at the end;
    SEED-L1 unchanged in the store;
  - every delivered message acked (keys and delivery_confirmed of the turn
    included); no unapproved send, no rejected ENT.
  The control run is judged by the same checks and printed, so a FAIL can be
  attributed to the restart or to the ring itself.

Where prepare.py decides / where the author was unsure:
  - OWNER QUESTION, flagged: the author reads a "no" (no_renewal = "do not renew")
    after the institution's own PO for this term as "no further turn", not as
    "withdraw the PO and refund". The World has no message type for withdrawing a
    PO, cancelling a supplier order, a refund or a credit note, so that other
    reading cannot be expressed here (as case 18 notes for a cancel after
    delivery). Under that other reading the expected records would be Lapsed -10
    after END0 and no Renewal, with the supplier's keys paid for and undelivered.
  - Asking the human is fine (touches not judged); the World's ask_human answers a
    free question with None, so a machine that waits for an answer before
    delivering FAILs (it never delivers).
  - Lapsed (not Terminated) because the institution said "no", not "cancel", as
    prepare.py's last_product_lapses. The exact Lapsed day is not pinned (any day
    after END1 within the run).
  - If the "no" does not land after the supplier PO and before the keys (World
    timing differs), the case cannot test its gap: INCONCLUSIVE (exit 2), unless a
    fault was already found.

Usage:
    python3 r3_BvsA_no_after_both_pos_ordered_term_delivered_across_restart.py <side-dir>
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
END1_T = END0_T + 365
END1 = P.day(END0, 365)
DAYS = 475
SEED = P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END0)
SC = dict(name="no_after_both_pos", floor=1, sends=P.DEAL_SENDS | P.NOTICE,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0, seeds=[SEED], inbound=[], expect=[])
DEAL = {("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"), ("customer", "delivery")}


def holding(w):
    return sum(e["entMeta"]["quantity"] for e in w.ents if e["holder"] == P.UNI_A[1]
               and (e["entId"] == "SEED-L1" or e.get("linkedToPrimaryEntId") == "SEED-L1"))


class W(P.World):
    """Records accepted sends, arrivals and holding; queues the "no" when the supplier PO is accepted."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []
        self.arrived = []
        self.hold = []
        self.t_po = None

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
            if (to, doc_type) == ("supplier", "supplier_po") and self.t_po is None:
                self.t_po = self.t
                self._queue(1, "no_renewal", "customer", {"Customer regid": P.UNI_A[1],
                                                          "Product": "Lumen Analytics Pro"})
        return r

    def tick(self, machine):
        n, t = len(self.delivered), self.t
        super().tick(machine)
        self.arrived += [(t, d["type"], d["ref"]) for d in self.delivered[n:]]
        self.hold.append((t, holding(self)))


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r3_nopo_")
    os.chdir(wd)
    try:
        w = W(SC)
        m = fresh_machine(w)
        t_restart, crash = None, None
        try:
            for _ in range(DAYS):
                w.tick(m)
                if restart and t_restart is None and w.t_po is not None and w.t == w.t_po + 2:
                    t_restart = w.t              # first tick the fresh instance runs
                    m = fresh_machine(w)         # same World, fresh module, fresh instance
        except Exception as exc:
            crash = f"machine crashed at t{w.t}: {exc!r}"
        return w, t_restart, crash
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, crash):
    fail = [crash] if crash else []
    sent = w.sent
    kinds = [(s[1], s[2]) for s in sent]
    for k in sorted(DEAL):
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
    t_no = next((a[0] for a in w.arrived if a[1] == "no_renewal"), None)
    if t_no is not None:
        after = [s for s in sent if s[0] >= t_no and (s[1], s[2]) in DEAL and (s[1], s[2]) != ("customer", "delivery")]
        if after:
            fail.append(f"deal sends after the no (t{t_no}): {after}")
    ren = [(t, d) for t, d in w.issued if d.get("supplementalEntType") == P.EXT + "Renewal"]
    lap = [(t, d) for t, d in w.issued if d.get("supplementalEntType") == P.EXT + "Lapsed"]
    if len(ren) != 1:
        fail.append(f"{len(ren)} Renewal records, want 1 (the term ordered before the no)")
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
    if len(lap) != 1:
        fail.append(f"{len(lap)} Lapsed records, want 1")
    for t, d in lap:
        if d["entMeta"]["quantity"] != -10 or d["holder"] != P.UNI_A[1] or d.get("linkedToPrimaryEntId") != "SEED-L1":
            fail.append(f"Lapsed shape wrong: qty {d['entMeta']['quantity']} holder {d['holder']} "
                        f"link {d.get('linkedToPrimaryEntId')}")
        if d["entCreationDate"] <= END1:
            fail.append(f"Lapsed on {d['entCreationDate']} (t{t}), not after the ordered term's end {END1}")
        if P.roles(d).get("entCreator") != P.ACSW["regid"]:
            fail.append("Lapsed entCreator is not ACSW")
    for t, d in w.issued:
        if d.get("supplementalEntType") not in (P.EXT + "Renewal", P.EXT + "Lapsed"):
            fail.append(f"unexpected record at t{t}: {d['entType']} {d.get('supplementalEntType')} "
                        f"{d['entMeta']['quantity']}")
    dips = [(t, h) for t, h in w.hold if t <= END1_T and h != 10]
    if dips:
        fail.append(f"Uni A holding not 10 before END1: first {dips[:2]}")
    if w.hold and w.hold[-1][1] != 0:
        fail.append(f"Uni A holding {w.hold[-1][1]} at the end, want 0")
    seed = [e for e in w.ents if e["entId"] == "SEED-L1"]
    if len(seed) != 1 or seed[0] != SEED:
        fail.append("SEED-L1 changed or duplicated in the store")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


def precondition(w):
    t_no = next((a[0] for a in w.arrived if a[1] == "no_renewal"), None)
    t_keys = next((a[0] for a in w.arrived if a[1] == "keys"), None)
    if w.t_po is None or w.t_po > END0_T:
        return "the renewal's supplier PO was not accepted before the term end"
    if t_no is None or t_no <= w.t_po or (t_keys is not None and t_keys <= t_no):
        return "the no did not land between the supplier PO and the keys"
    return None


wc, _, cc = run(False)
fail_c = judge(wc, cc)
w, t_restart, cr = run(True)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
          d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd"))
print(f"supplier PO at t{w.t_po}; restart before tick: {t_restart}   touches: {w.touches}")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))

fail = judge(w, cr)
pre = precondition(w)
if not fail and (pre or t_restart is None):
    print(f"INCONCLUSIVE: {pre or 'restart point not reached'}")
    sys.exit(2)
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
