"""Tournament r2 (A vs B): allocations to departments add up; the pool they come from survives a restart.

Rule 5 (owner): "Holding = sum of records; renewals cover the holder's current
balance. A holder can never hold, allocate or transfer more seats than its balance."
Rule 11 (owner): "State is the record: a machine that is stopped and replaced by a
fresh instance mid-run (machine.py exec'd into a fresh module, Machine(w) on the
same World) must carry on exactly as if it had never been restarted."
Rule 8: two separate events that merely look alike must both be processed.
Rule 10: every incoming message lands somewhere, a refused one too.
Rule 1: records are Supplementals linked to the Initial; never edited or deleted.
Owner decision (ADR-001): deal state is not written as extra ENT records.
Case 15 refuses a SINGLE allocation larger than the balance and says explicitly
that "a later allocation check against the unallocated pool is not attempted";
cases 03/06/14 make allocations that all fit. Here several valid allocations
together use up the pool, so a check of each request against the holding alone
(which allocations do not lower: both records stay on uni-a) lets the institution
hand its departments more seats than it owns. The pool is re-derivable from the
ENT store (Initial + Supplementals on uni-a other than AllocationReceived), so a
fresh instance after a restart can know it without any extra record.

Scenario (synthetic):
  SEED-AAA Uni A, 100 Fabrikam Server 2014, supplier-created, 2026-06-01..2028-05-31
           (renewal window from tick 423: outside the run; no sends expected).
  t0   Uni A allocates 60 to Department Psychology   -> valid   (pool 100 -> 40)
  t10  Uni A allocates 30 to Department Chemistry    -> valid   (pool  40 -> 10)
  RESTART (restart run only) at the end of tick 12: the Machine instance is dropped
       and a fresh one is built on the SAME World, exactly as case 23 does it
       (machine.py exec'd into a NEW types.ModuleType, that module's Machine(w)).
  t20  Uni A allocates 20 to Department Linguistics  -> refused (20 > 10), whole
  t30  Uni A allocates 10 to Department Linguistics  -> valid   (exactly the rest: 10 -> 0)
  t40  Uni A allocates 1 to Department Physics       -> refused (pool 0)
  run 50 ticks. Each run (control, restart) has its own fresh temporary cwd, kept
  across that run's restart; the process cwd is restored afterwards.

Expected outcome (from the rules and prepare.py's record shapes, not from machine output):
  - ENT records exactly three pairs, all linked to SEED-AAA, holder uni-a,
    entCreator ACSW: Supplemental AllocationSent -60/-30/-10 and AllocationReceived
    +60/+30/+10; nothing for the 20 or the 1 (no -20/+20, no capped -10/+10 written
    before t30, no -1/+1); no other record (no note of a refusal: ADR-001);
  - the -60/+60 pair on/after t0, -30/+30 on/after t10, -10/+10 on/after t30;
  - at the end of EVERY tick: Uni A's holding on SEED-AAA is 100 and its
    unallocated pool (100 + the AllocationSent quantities) is never below 0;
  - no send at all is needed (the World approves none); no unapproved send, no
    rejected ENT; every delivered message (all five allocations) acked: no leak;
    SEED-AAA unchanged in the store.
  The same checks are run on a CONTROL run without the restart and printed, so a
  FAIL can be told apart: rule 5 itself (control fails too) or the restart.

Where the author was unsure:
  - "Allocate more seats than its balance" is read cumulatively: departments can
    be given at most the seats the institution owns, in total. prepare.py's shapes
    keep both allocation records on uni-a, so the HOLDING stays 100 and a
    per-request check against it would allow 60 + 30 + 20 + 10 + 1 = 121 seats to
    be handed out of 100. Case 14's own comments count the pool down the same way
    (100 -> 80 -> 60 -> 40). If the owner means "each request against the holding",
    the refusals at t20/t40 are wrong - but then the rule could never stop any
    over-allocation spread over two messages, which the author doubts is meant.
  - Seats a department hands back are not modelled (no such message exists).
  - What "refused" looks like is not defined: any ack (record(), a question to the
    human) is accepted; only ENT records are judged. Touch counts are not judged.

Usage:
    python3 r2_AvsB_allocations_add_up_across_restart.py <side-dir>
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
A = P.ACSW["regid"]
SEED = P.initial("SEED-AAA", P.UNI_A, PROD, 100, "2026-06-01", "2028-05-31", "fabrikam")


def alloc(q, to):
    return P.msg("allocation", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD, "Quantity": q, "To": to})


INBOUND = [(0, alloc(60, "Department Psychology")), (10, alloc(30, "Department Chemistry")),
           (20, alloc(20, "Department Linguistics")), (30, alloc(10, "Department Linguistics")),
           (40, alloc(1, "Department Physics"))]
VALID = {60: 0, 30: 10, 10: 30}      # quantity -> first tick it may be written
RESTART_AFTER = 12
DAYS = 50
SC = dict(name="allocations_add_up", floor=0, sends=set(), seeds=[SEED], inbound=INBOUND, expect=[])


class W(P.World):
    """Records accepted sends and the holding/pool at the end of every tick. No judging logic changed."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []
        self.trace = []       # (t, holding, pool)

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        t = self.t
        super().tick(machine)
        on = [e for e in self.ents if e["holder"] == P.UNI_A[1]
              and "SEED-AAA" in (e["entId"], e.get("linkedToPrimaryEntId"))]
        hold = sum(e["entMeta"]["quantity"] for e in on)
        pool = hold - sum(e["entMeta"]["quantity"] for e in on if e["entType"] == "AllocationReceived")
        self.trace.append((t, hold, pool))


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r2_alloc_")
    os.chdir(wd)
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
    sent_q = sorted(d["entMeta"]["quantity"] for _, d in w.issued if d.get("supplementalEntType") == "AllocationSent")
    recv_q = sorted(d["entMeta"]["quantity"] for _, d in w.issued if d["entType"] == "AllocationReceived")
    if sent_q != [-60, -30, -10]:
        fail.append(f"AllocationSent quantities {sent_q}, want [-60, -30, -10]")
    if recv_q != [10, 30, 60]:
        fail.append(f"AllocationReceived quantities {recv_q}, want [10, 30, 60]")
    for t, d in w.issued:
        sub, q = d.get("supplementalEntType"), d["entMeta"]["quantity"]
        if d["entType"] not in ("Supplemental", "AllocationReceived") or \
                (d["entType"] == "Supplemental" and sub != "AllocationSent"):
            fail.append(f"unexpected record at t{t}: {d['entType']} {sub} {q}")
            continue
        if d.get("linkedToPrimaryEntId") != "SEED-AAA" or d["holder"] != P.UNI_A[1] \
                or P.roles(d).get("entCreator") != A or d["entMeta"].get("product") != PROD:
            fail.append(f"record at t{t} {d['entType']} {sub} {q}: not uni-a / ACSW / linked to SEED-AAA")
        if abs(q) in VALID and t < VALID[abs(q)]:
            fail.append(f"{d['entType']} {q} written at t{t}, before the message it answers (t{VALID[abs(q)]})")
    for t, hold, pool in w.trace:
        if hold != 100:
            fail.append(f"Uni A holding {hold} at end of t{t}, want 100")
            break
    neg = [(t, pool) for t, _, pool in w.trace if pool < 0]
    if neg:
        fail.append(f"unallocated pool below 0 (more seats handed to departments than owned): first {neg[0]}")
    ids = [d["entId"] for _, d in w.issued]
    if len(set(ids)) != len(ids):
        fail.append(f"entIds not distinct: {ids}")
    if [e for e in w.ents if e["entId"] == "SEED-AAA"] != [SEED]:
        fail.append("SEED-AAA missing, duplicated or changed in the store")
    if w.sent:
        fail.append(f"unexpected sends: {w.sent}")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc = run(False)
fail_c = judge(wc)
w = run(True)
for t, d in w.issued:
    print("   ent ", t, d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
          d.get("linkedToPrimaryEntId"), [e.get("name") for e in d["entities"] if "entitledEntity" in e["role"]])
print(f"restart before tick: {RESTART_AFTER + 1}   final pool: {w.trace[-1][2]}   touches: {w.touches} (not judged)")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
fail = judge(w)
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
