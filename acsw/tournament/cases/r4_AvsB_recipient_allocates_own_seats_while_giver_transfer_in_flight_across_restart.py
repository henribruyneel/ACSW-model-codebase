"""Tournament r4 (A vs B): a transfer recipient allocates from ITS OWN seats while the giver's next transfer is in flight, across a restart.

Rule 5 (owner): "Holding = sum of records ... A holder can never hold, allocate or
transfer more seats than its balance." The balance is per holder: the seats a
holder has are the records with that holder, not another holder's.
Rule 1: one EntId; every later record is a Supplemental linked to that Initial.
Rule 8 / 10: a valid event is processed; every message lands somewhere.
Rule 11: a fresh instance carries on exactly as if never restarted (the giver's
transfer in flight, and what it holds back, survive the restart - and hold back
only the GIVER's seats).
Owner decision (ADR-001): deal state lives in the ledger, not as extra ENT records.

Scenario (synthetic):
  SEED-AAA Uni A, 100 Fabrikam Server 2014, supplier-created, 2026-06-01..2028-05-31
           (its renewal window opens at tick 423, far outside the run).
  t0   Uni A: transfer 30 to Subsidiary B (sub-b.example)       -> valid (30 <= 100)
       prepare.py's supplier acks a notice 2 ticks after it is sent (t2).
       -> uni-a Supplemental -30, sub-b TransferReceived +30.
  t5   Uni A: transfer 50 to Subsidiary C (sub-c.example)       -> valid (50 <= 70)
       its notice goes out at t5, the supplier's ack lands at t7: from t5 to t7
       this transfer is in flight and holds back 50 of UNI A's 70 seats.
  RESTART (restart run only) at the end of t5, exactly as case 23 does it:
       machine.py exec'd into a NEW types.ModuleType, that module's Machine(w) on
       the SAME World. The transfer to Sub C was taken by the old instance only.
  t6   Subsidiary B: allocation 20 Fabrikam Server 2014 to "Sub B Research Lab".
       Sub B holds 30 (its TransferReceived), none allocated: 20 <= 30 -> VALID.
       Uni A's pending 50 are Uni A's seats; they do not reduce Sub B's 30.
       -> sub-b Supplemental AllocationSent -20, sub-b AllocationReceived +20.
  t10  Subsidiary B: allocation 11 to "Sub B Teaching Pool".
       Sub B has 30 - 20 = 10 seats not yet allocated: 11 > 10 -> refused, whole.
  run 20 ticks.
  The control run (no restart) and the restart run each run in their own fresh
  temporary cwd (tempfile.mkdtemp), the same cwd across that run's restart.

Expected outcome (from the rules and prepare.py's record shapes, not from machine output):
  - ENT records exactly (holder, entType, supplementalEntType, quantity), all linked
    to SEED-AAA, entCreator ACSW, product Fabrikam Server 2014:
      (uni-a.example, Supplemental,       None,           -30)
      (sub-b.example, TransferReceived,   None,           +30)
      (uni-a.example, Supplemental,       None,           -50)
      (sub-c.example, TransferReceived,   None,           +50)
      (sub-b.example, Supplemental,       AllocationSent, -20)
      (sub-b.example, AllocationReceived, None,           +20)
    nothing for the 11; no other record (no note of a refusal or a pending
    transfer: ADR-001). The Sub B allocation pair on/after t6, the Sub C pair
    on/after t5, the Sub B transfer pair on/after t0.
  - at the end: Uni A holds 20, Sub B holds 30, Sub C holds 50 on SEED-AAA; the
    seats on SEED-AAA add up to 100 at the end of EVERY tick (units conserved);
    Sub B's unallocated seats (30 + its AllocationSent) never below 0.
  - exactly TWO supplier/notice sends (one per transfer, none re-sent after the
    restart), no other send; no unapproved send, no rejected ENT; every delivered
    message acked (no leak); SEED-AAA unchanged in the store.
  The same checks are run on a CONTROL run without the restart and printed, so a
  FAIL can be told apart: rule 5 itself (control fails too) or the restart.

Where the author was unsure:
  - That a transfer recipient may allocate the seats it received to its own
    departments: the rules give every holder a balance ("holding = sum of
    records") and limit what "a holder" allocates by ITS balance; nothing reserves
    allocation to the holder of the Initial. A design that refuses every allocation
    by a recipient fails the t6 expectation; if the owner means only the Initial's
    holder may allocate, that expectation is wrong (the t10 refusal still holds).
  - The allocation records' holder: prepare.py's allocation_to_department keeps
    both records on the allocating holder (uni-a), so here both are on sub-b.
  - Whether a transfer is written at the supplier's ack (prepare.py's World acks
    at t7) or at once is a design choice; the expected records do not depend on it.
  - What "refused" looks like is not defined: any ack is accepted; only ENT records
    and sends are judged. Touch counts are not judged.

Usage:
    python3 r4_AvsB_recipient_allocates_own_seats_while_giver_transfer_in_flight_across_restart.py <side-dir>
Uses only the original prepare.py World API. All data is synthetic.
"""
import copy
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


PROD = "Fabrikam Server 2014"
ACSW = P.ACSW["regid"]
UA, SB, SCC = P.UNI_A[1], P.SUB_B[1], "sub-c.example"
SEED = P.initial("SEED-AAA", P.UNI_A, PROD, 100, "2026-06-01", "2028-05-31", "fabrikam")


def transfer(q, to):
    return P.msg("transfer", "customer", {"Customer regid": UA, "Product": PROD, "Quantity": q,
                                          "To": to[0], "To regid": to[1]})


def alloc(holder, q, to):
    return P.msg("allocation", "customer", {"Customer regid": holder, "Product": PROD, "Quantity": q, "To": to})


INBOUND = [(0, transfer(30, P.SUB_B)), (5, transfer(50, ("Subsidiary C", SCC))),
           (6, alloc(SB, 20, "Sub B Research Lab")), (10, alloc(SB, 11, "Sub B Teaching Pool"))]
RESTART_AFTER = 5
DAYS = 20
SC = dict(name="recipient_allocates_own_seats", floor=1, sends=P.NOTICE, seeds=[SEED], inbound=INBOUND, expect=[])
WANT = sorted([(UA, "Supplemental", None, -30), (SB, "TransferReceived", None, 30),
               (UA, "Supplemental", None, -50), (SCC, "TransferReceived", None, 50),
               (SB, "Supplemental", "AllocationSent", -20), (SB, "AllocationReceived", None, 20)],
              key=lambda x: tuple(map(str, x)))
EARLIEST = {-30: 0, 30: 0, -50: 5, 50: 5, -20: 6, 20: 6}     # quantity -> first tick it may be written


class W(P.World):
    """Records accepted sends and per-holder seats at the end of every tick. No judging logic changed."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []
        self.trace = []       # (t, {holder: seats on SEED-AAA}, sub-b unallocated)

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        t = self.t
        super().tick(machine)
        on = [e for e in self.ents if "SEED-AAA" in (e["entId"], e.get("linkedToPrimaryEntId"))]
        hold = {}
        for e in on:
            hold[e["holder"]] = hold.get(e["holder"], 0) + e["entMeta"]["quantity"]
        sb_free = hold.get(SB, 0) - sum(e["entMeta"]["quantity"] for e in on
                                       if e["holder"] == SB and e["entType"] == "AllocationReceived")
        self.trace.append((t, hold, sb_free))


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r4_recipient_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restart
    try:
        w = W(copy.deepcopy(SC))
        m = fresh_machine(w)
        for _ in range(DAYS):
            w.tick(m)
            if restart and w.t == RESTART_AFTER + 1:
                m = fresh_machine(w)       # same World, fresh module, fresh instance
        return w
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w):
    fail = []
    got = sorted(((d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"])
                  for _, d in w.issued), key=lambda x: tuple(map(str, x)))
    if got != WANT:
        fail.append(f"ENT records {got}, want {WANT}")
    for t, d in w.issued:
        q = d["entMeta"]["quantity"]
        if d.get("linkedToPrimaryEntId") != "SEED-AAA" or P.roles(d).get("entCreator") != ACSW \
                or d["entMeta"].get("product") != PROD:
            fail.append(f"record at t{t} {d['holder']} {d['entType']} {q}: not ACSW / linked to SEED-AAA / {PROD}")
        if q in EARLIEST and t < EARLIEST[q]:
            fail.append(f"{d['entType']} {q} written at t{t}, before the message it answers (t{EARLIEST[q]})")
    for t, hold, sb_free in w.trace:
        if sum(hold.values()) != 100:
            fail.append(f"seats on SEED-AAA add up to {sum(hold.values())} at end of t{t}, want 100")
            break
    neg = [(t, f) for t, _, f in w.trace if f < 0]
    if neg:
        fail.append(f"Sub B allocated more than it holds: first {neg[0]}")
    end = w.trace[-1][1]
    for who, want in ((UA, 20), (SB, 30), (SCC, 50)):
        if end.get(who, 0) != want:
            fail.append(f"{who} holds {end.get(who, 0)} at the end, want {want}")
    kinds = [(s[1], s[2]) for s in w.sent]
    if kinds != [("supplier", "notice")] * 2:
        fail.append(f"sends {w.sent}, want exactly two supplier/notice")
    if [e for e in w.ents if e["entId"] == "SEED-AAA"] != [SEED]:
        fail.append("SEED-AAA missing, duplicated or changed in the store")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc = run(False)
fail_c = judge(wc)
w = run(True)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", t, d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
          d.get("linkedToPrimaryEntId"))
print(f"restart before tick: {RESTART_AFTER + 1}   end holdings: {w.trace[-1][1]}   touches: {w.touches} (not judged)")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
fail = judge(w)
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
