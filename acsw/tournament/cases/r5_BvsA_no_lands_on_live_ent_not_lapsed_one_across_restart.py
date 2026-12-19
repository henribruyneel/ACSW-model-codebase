"""Tournament r5 (B vs A): the customer's "no" lands on its one Ent still in life, not on an older lapsed Ent of the same product, across restarts.

Rule 2 (ring): "The ring stops only when the institution says no; Terminated/Lapsed
only after the current term end."
Rule 11 (owner): a machine stopped and replaced by a fresh instance mid-run
(machine.py exec'd into a fresh module, Machine(w) on the same World) carries on
exactly as if it had never been restarted - "no lost 'no' or cancel".
Rule 1: one EntId born once; records are never edited or deleted, so an Ent that
lapsed long ago stays in the ENT store, closed, with its Lapsed record.
Rule 5: holding = sum of records; a holder allocates from its balance (a lapsed
Ent has balance 0). Rule 8: nothing is written twice (a lapsed Ent is not lapsed
again). Rule 10: every incoming message lands somewhere.
Owner decision (ADR-001): the "no" is ledger state, not an ENT record.

Case 16 has two Ents of one product both in life and leaves a "no" untested
because it is ambiguous there. Case 13 sends mail after the ONLY Ent lapsed.
Case 10 has a new Ent born after the old one closed (so the live Ent is the newest
in the store). Here the customer's ENT store already holds history: an older,
long-running Ent that is in life, and a short add-on Ent of the same product that
was bought later and lapsed in 2026. A "no" or an allocation for the product can
only mean the one Ent still in life. A machine that takes "the newest Initial of
this holder and product" (or the last one in the store) lands the "no" on the
closed Ent: the live Ent then renews although the institution said no.

Scenario (synthetic):
  SEED-L2   Uni A, 10 Lumen Analytics Pro, ACSW-created, 2025-06-01..END2 = S0+100
            (tick 100), store entCreationDate 2025-05-20. In life; renewal window
            opens at END2-90 = tick 10.
  SEED-L1   Uni A, 5 Lumen Analytics Pro, ACSW-created, 2026-01-01..2026-06-30,
            entCreationDate 2025-12-20 (an add-on bought later, ended earlier), and
  SEED-L1-LAPSED  its Supplemental x-acsw:Lapsed -5 (holder uni-a, entCreator ACSW,
            linked to SEED-L1, entCreationDate 2026-07-01): closed since 2026.
            Store order is creation order: SEED-L2, SEED-L1, SEED-L1-LAPSED.
  t2        Uni A: no_renewal, Lumen Analytics Pro. Only SEED-L2 is in life.
  RESTART 1 at the end of t2 (restart run only).
  t20       Uni A: allocation of 3 Lumen Analytics Pro to Department Linguistics
            (in term, after the "no": as accepted r2 in_term_moves allows).
  RESTART 2 at the end of t20; RESTART 3 at the end of t100 (END2, the last day).
  run 130 ticks. A restart is done exactly as case 23 does it: machine.py exec'd
  into a NEW types.ModuleType, that module's Machine(w) on the SAME World; each run
  in its own fresh temporary cwd, kept across its restarts; cwd restored after.

Expected outcome (from the rules and prepare.py, not from machine output), in the
restart run AND in a control run without restarts:
  - the "no" stops SEED-L2's ring before its window opens: no supplier/
    quote_request, customer/quote, supplier/supplier_po or customer/delivery at all;
    no x-acsw:Renewal anywhere;
  - SEED-L2: AllocationSent -3 and AllocationReceived +3 (holder uni-a, linked to
    SEED-L2), written on/after t20; then exactly one x-acsw:Lapsed -10 linked to
    SEED-L2, holder uni-a, entCreationDate > END2;
  - nothing at all linked to SEED-L1 (it is closed: no second Lapsed, no
    allocation, no renewal), no new Initial, no Terminated;
  - Uni A's holding on SEED-L2: 10 up to END2, 0 at the end; never negative;
  - the three seeded records unchanged in the store;
  - no unapproved send, no rejected ENT, every delivered message acked (no leak).

Where the author was unsure:
  - Seeding a closed Ent: the World's seeds are copied into the store as-is; a
    Supplemental x-acsw:Lapsed in the seeds stands for history ACSW wrote before
    this run. prepare.py's own shapes are used (initial(), Lapsed = -(holding)).
    A machine that ignores closed Ents already in the store would also, e.g.,
    lapse SEED-L1 a second time: that FAILs here (rule 1/8), deliberately.
  - Which Ent a "no" for a product means when the holder has two Ents IN LIFE is
    not settled (case 16); here only one is in life, so the author holds the
    reading "the Ent still in life" to be the only one the rules allow.
  - A supplier/notice for the "no" is allowed (NOTICE in the sends), not required.
  - The allocation is checked only on SEED-L2; whether it would be refused for
    another reason is not an issue: 3 <= 10 unallocated seats in life.
  - Touch counts are not judged.

Usage:
    python3 r5_BvsA_no_lands_on_live_ent_not_lapsed_one_across_restart.py <side-dir>
Uses only the original prepare.py World API. All data is synthetic.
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


PROD = "Lumen Analytics Pro"
END2_T = 100
END2 = P.day(P.S0, END2_T)
DAYS = 130
LAPSED, REN = P.EXT + "Lapsed", P.EXT + "Renewal"
RESTARTS = (2, 20, END2_T)       # restart at the END of these ticks

L2 = dict(P.initial("SEED-L2", P.UNI_A, PROD, 10, "2025-06-01", END2), entCreationDate="2025-05-20")
L1 = dict(P.initial("SEED-L1", P.UNI_A, PROD, 5, "2026-01-01", "2026-06-30"), entCreationDate="2025-12-20")
L1_LAPSED = {"entId": "SEED-L1-LAPSED", "entType": "Supplemental", "supplementalEntType": LAPSED,
             "linkedToPrimaryEntId": "SEED-L1", "holder": P.UNI_A[1], "entities": [dict(P.ACSW)],
             "entMeta": {"entitlementType": "License", "product": PROD, "quantity": -5,
                         "metric": P.WALL[PROD]["metric"]},
             "entCreationDate": "2026-07-01"}
NO = P.msg("no_renewal", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD})
ALLOC = P.msg("allocation", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD, "Quantity": 3,
                                         "To": "Department Linguistics"})
SC = dict(name="no_lands_on_live_ent", floor=0, sends=P.DEAL_SENDS | P.NOTICE,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0,
          seeds=[L2, L1, L1_LAPSED], inbound=[(2, NO), (20, ALLOC)], expect=[])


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


def holding(w, ent_id):
    return sum(e["entMeta"]["quantity"] for e in w.ents
               if e["holder"] == P.UNI_A[1] and (e["entId"] == ent_id or e.get("linkedToPrimaryEntId") == ent_id))


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r5_no_live_ent_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restarts
    crash, low, at_end2 = None, [], None
    try:
        w = W(SC)
        m = fresh_machine(w)
        try:
            for _ in range(DAYS):
                w.tick(m)
                h = holding(w, "SEED-L2")
                if h < 0:
                    low.append((w.t - 1, h))
                if w.t - 1 == END2_T:
                    at_end2 = h
                if restart and (w.t - 1) in RESTARTS:
                    m = fresh_machine(w)     # same World, fresh module, fresh instance
        except Exception as exc:             # a crash is a failed job, as in prepare.evaluate()
            crash = f"machine crashed at t{w.t}: {exc!r}"
        return w, crash, low, at_end2
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, crash, low, at_end2):
    fail = [crash] if crash else []
    turn = [s for s in w.sent if (s[1], s[2]) in P.DEAL_SENDS]
    if turn:
        fail.append(f"the ring was not stopped by the 'no': {turn}")
    recs = [(t, d) for t, d in w.issued]
    on_l1 = [(t, d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"]) for t, d in recs
             if d.get("linkedToPrimaryEntId") == "SEED-L1"]
    if on_l1:
        fail.append(f"records written on the long-lapsed SEED-L1: {on_l1}")
    on_l2 = [(t, d) for t, d in recs if d.get("linkedToPrimaryEntId") == "SEED-L2"]
    sent_a = [(t, d) for t, d in on_l2 if d.get("supplementalEntType") == "AllocationSent"]
    recv_a = [(t, d) for t, d in on_l2 if d["entType"] == "AllocationReceived"]
    if len(sent_a) != 1 or sent_a[0][1]["entMeta"]["quantity"] != -3 or sent_a[0][1]["holder"] != P.UNI_A[1]:
        fail.append(f"want one AllocationSent -3 (uni-a) on SEED-L2, got "
                    f"{[(t, d['holder'], d['entMeta']['quantity']) for t, d in sent_a]}")
    if len(recv_a) != 1 or recv_a[0][1]["entMeta"]["quantity"] != 3 or recv_a[0][1]["holder"] != P.UNI_A[1]:
        fail.append(f"want one AllocationReceived +3 (uni-a) on SEED-L2, got "
                    f"{[(t, d['holder'], d['entMeta']['quantity']) for t, d in recv_a]}")
    if any(t < 20 for t, _ in sent_a + recv_a):
        fail.append("allocation written before it was asked (t20)")
    lap = [(t, d) for t, d in on_l2 if d.get("supplementalEntType") == LAPSED]
    if len(lap) != 1:
        fail.append(f"{len(lap)} x-acsw:Lapsed on SEED-L2, want 1")
    for t, d in lap:
        if d["entMeta"]["quantity"] != -10 or d["holder"] != P.UNI_A[1]:
            fail.append(f"Lapsed on SEED-L2: qty {d['entMeta']['quantity']} holder {d['holder']}, want -10 uni-a")
        if d["entCreationDate"] <= END2:
            fail.append(f"Lapsed on SEED-L2 written {d['entCreationDate']}, not after the term end {END2}")
    other = [(t, d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"))
             for t, d in recs if not (d.get("linkedToPrimaryEntId") == "SEED-L2" and
                                      (d.get("supplementalEntType") in ("AllocationSent", LAPSED)
                                       or d["entType"] == "AllocationReceived"))]
    if other:
        fail.append(f"unexpected records: {other}")
    if at_end2 != 10:
        fail.append(f"Uni A holding on SEED-L2 at the end of its last day {at_end2}, want 10")
    if holding(w, "SEED-L2") != 0:
        fail.append(f"Uni A holding on SEED-L2 at the end {holding(w, 'SEED-L2')}, want 0")
    if low:
        fail.append(f"holding on SEED-L2 went negative: {low[:3]}")
    for seed in SC["seeds"]:
        now = [e for e in w.ents if e["entId"] == seed["entId"]]
        if len(now) != 1 or now[0] != seed:
            fail.append(f"{seed['entId']} changed or duplicated in the store")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc, crash_c, low_c, end_c = run(False)
fail_c = judge(wc, crash_c, low_c, end_c)
w, crash, low, at_end2 = run(True)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["holder"],
          d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"))
print(f"restarts after ticks: {RESTARTS}   touches: {w.touches}")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
fail = judge(w, crash, low, at_end2)
if not fail and fail_c:
    fail = ["control run failed: " + "; ".join(fail_c)]
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
