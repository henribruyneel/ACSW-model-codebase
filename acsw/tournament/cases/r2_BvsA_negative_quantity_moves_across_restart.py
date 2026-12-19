"""Tournament case r2_BvsA: a transfer or allocation of a NEGATIVE number of seats is refused, before and after a restart.

Rule 5 (owner): "Holding = sum of records; renewals cover the holder's current
balance. A holder can never hold, allocate or transfer more seats than its balance."
Rule 7: money conserved per turn (seats nobody bought do not appear).
Rule 1: records are append-only; every record is a Supplemental linked to THE Initial.
Rule 10: every incoming message lands somewhere, also one that is refused.
Rule 11: a fresh instance (machine.py exec'd into a fresh module, Machine(w) on the
same World) carries on exactly as if it had never been restarted.
Cases 03/06/14/15 only send positive quantities (15: too LARGE ones). Nothing in the
pool sends a quantity below 1. A "transfer of -5 seats to Subsidiary C" written in
prepare.py's record shapes is Uni A +5 and Subsidiary C -5: Subsidiary C, which holds
nothing, gives away 5 seats it never had, and Uni A ends up holding seats nobody
bought. An "allocation of -5" is AllocationSent +5 / AllocationReceived -5: a
department holding minus five seats.

Scenario (synthetic):
  SEED-AAA Uni A, 100 Fabrikam Server 2014, supplier-created, 2026-06-01..2028-05-31
           (its renewal window opens around tick 423, far outside the run).
  t0   Uni A: transfer 30 to Subsidiary B (sub-b.example)          -> valid
       (prepare.py's supplier acks the notice 2 ticks after it is sent)
  t1   Uni A: transfer -5 to Subsidiary C (sub-c.example)          -> refused
  t2   Uni A: allocation -5 to Department Psychology               -> refused
  RESTART (restart run only) at the end of t2: the Machine instance is dropped and
       a fresh one is built on the SAME World, exactly as case 23 does it (machine.py
       exec'd into a NEW types.ModuleType, then that module's Machine(w)).
  t4   Uni A: allocation -12 to Department Chemistry               -> refused
  t5   Uni A: allocation 20 to Department Psychology               -> valid
  t6   Uni A: transfer -30 to Subsidiary B (would "take back" Subsidiary B's 30
       without Subsidiary B saying anything)                       -> refused
  run 30 ticks. The control run (no restart) and the restart run each run in their
  own fresh temporary cwd (tempfile.mkdtemp), the same cwd across that run's restart;
  the process cwd is restored afterwards. The World approves supplier/notice only
  (prepare.py's transfer_to_subsidiary).

Expected outcome (from the rules and prepare.py's record shapes, not from machine output):
  - ENT records over the run, exactly (as prepare.py's transfer_to_subsidiary and
    allocation_to_department):
      (uni-a.example, Supplemental,       None,           -30)
      (sub-b.example, TransferReceived,   None,           +30)
      (uni-a.example, Supplemental,       AllocationSent, -20)
      (uni-a.example, AllocationReceived, None,           +20)
    all Fabrikam Server 2014, entCreator ACSW, linked to SEED-AAA; nothing for the
    three negative requests (no +5/-5, +12/-12 or +30/-30 pair, no "capped" record);
  - every record that GIVES seats (Supplemental None / AllocationSent) is negative and
    every record that RECEIVES seats (TransferReceived / AllocationReceived) is
    positive;
  - at the end of every tick: no holder holds less than 0 seats of SEED-AAA, and Uni A
    holds at most 100; at the end Uni A holds 70, Subsidiary B 30, Subsidiary C 0;
  - every delivered message (the refused ones too, the notice_ack) is acked: no leak;
    no unapproved send; no rejected ENT; SEED-AAA unchanged in the store.
  A CONTROL run without the restart is judged the same way and printed.

Where the author was unsure:
  - What "refused" looks like is not defined (as case 15): an ack via record(), a
    question to the human, or a supplier notice are all accepted; only ENT records
    and holdings are judged. The number of supplier notices is NOT judged (a machine
    may tell the supplier about a request it then refuses; r1's rejected case judged
    that and this one does not).
  - A machine might read "-5" as a typo for 5 and ask the human; the World's
    ask_human answers questions with None, so it must then refuse. Booking it as +5
    (an abs()) is not accepted: nobody asked for that transfer.
  - Holding of the department is not a holder in prepare.py's shapes (AllocationReceived
    stays on uni-a); the AllocationReceived sign check stands for it.
  - Touch counts are not judged.

Usage: python3 r2_BvsA_negative_quantity_moves_across_restart.py <side-dir>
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


PROD = "Fabrikam Server 2014"
SUB_C = ("Subsidiary C", "sub-c.example")
SEED = P.initial("SEED-AAA", P.UNI_A, PROD, 100, "2026-06-01", "2028-05-31", "fabrikam")
DAYS = 30
RESTART_AFTER = 2      # the fresh instance runs from tick 3


def transfer(q, to):
    return P.msg("transfer", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD, "Quantity": q,
                                          "To": to[0], "To regid": to[1]})


def allocation(q, dept):
    return P.msg("allocation", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD, "Quantity": q,
                                            "To": dept})


SC = dict(name="negative_quantity_moves", floor=1, sends=P.NOTICE, seeds=[SEED], expect=[],
          inbound=[(0, transfer(30, P.SUB_B)),
                   (1, transfer(-5, SUB_C)),
                   (2, allocation(-5, "Department Psychology")),
                   (4, allocation(-12, "Department Chemistry")),
                   (5, allocation(20, "Department Psychology")),
                   (6, transfer(-30, P.SUB_B))])
WANT = sorted([(P.UNI_A[1], "Supplemental", None, -30), (P.SUB_B[1], "TransferReceived", None, 30),
               (P.UNI_A[1], "Supplemental", "AllocationSent", -20), (P.UNI_A[1], "AllocationReceived", None, 20)],
              key=str)
GIVES = {("Supplemental", None), ("Supplemental", "AllocationSent")}
TAKES = {("TransferReceived", None), ("AllocationReceived", None)}


def holdings(w):
    out = {}
    for e in w.ents:
        if e["entId"] == "SEED-AAA" or e.get("linkedToPrimaryEntId") == "SEED-AAA":
            out[e["holder"]] = out.get(e["holder"], 0) + e["entMeta"]["quantity"]
    return out


class W(P.World):
    """Records accepted sends and holdings at the end of every tick. No judging logic changed."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []
        self.hold = []

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        t = self.t
        super().tick(machine)
        self.hold.append((t, holdings(self)))


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r2_negq_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restart
    try:
        w = W(SC)
        m = fresh_machine(w)
        t_restart, crash = None, None
        try:
            for _ in range(DAYS):
                w.tick(m)
                if restart and t_restart is None and w.t == RESTART_AFTER + 1:
                    t_restart = w.t          # first tick the fresh instance runs
                    m = fresh_machine(w)     # same World, fresh module, fresh instance
        except Exception as exc:             # a crash is a failed job, as in prepare.evaluate()
            crash = f"machine crashed at t{w.t}: {exc!r}"
        return w, t_restart, crash
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, crash):
    fail = [crash] if crash else []
    got = sorted([(d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"])
                  for _, d in w.issued], key=str)
    if got != WANT:
        fail.append(f"records {got}, want exactly {WANT}")
    for t, d in w.issued:
        kind, q = (d["entType"], d.get("supplementalEntType")), d["entMeta"]["quantity"]
        if kind in GIVES and q >= 0:
            fail.append(f"t{t} {kind[0]} {kind[1]} gives {q} seats (holder {d['holder']}): a giving record must be < 0")
        if kind in TAKES and q <= 0:
            fail.append(f"t{t} {kind[0]} receives {q} seats (holder {d['holder']}): a receiving record must be > 0")
        if d.get("linkedToPrimaryEntId") != "SEED-AAA" or d["entMeta"]["product"] != PROD \
                or P.roles(d).get("entCreator") != P.ACSW["regid"]:
            fail.append(f"t{t} record not an ACSW Supplemental on SEED-AAA: {d['entType']} {d.get('linkedToPrimaryEntId')}")
    bad = [(t, h) for t, h in w.hold if any(v < 0 for v in h.values()) or h.get(P.UNI_A[1], 0) > 100]
    if bad:
        fail.append(f"holding below 0 or Uni A above the 100 it bought at tick end: {bad[:3]}")
    end = w.hold[-1][1] if w.hold else {}
    for holder, want in ((P.UNI_A[1], 70), (P.SUB_B[1], 30), (SUB_C[1], 0)):
        if end.get(holder, 0) != want:
            fail.append(f"{holder} holds {end.get(holder, 0)} at the end, want {want}")
    seed = [e for e in w.ents if e["entId"] == "SEED-AAA"]
    if len(seed) != 1 or seed[0] != SEED:
        fail.append("SEED-AAA changed or duplicated in the store")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc, _, cc = run(False)
fail_c = judge(wc, cc)
w, t_restart, crash = run(True)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", t, d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"])
print(f"restart before tick: {t_restart}   touches: {w.touches}")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
if t_restart is None and crash is None:
    print("INCONCLUSIVE: the restart point was never reached")
    sys.exit(2)
fail = judge(w, crash)
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
