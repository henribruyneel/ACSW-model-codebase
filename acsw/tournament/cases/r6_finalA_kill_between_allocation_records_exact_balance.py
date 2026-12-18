"""Lens B: the machine dies BETWEEN the two records of an allocation that takes the whole balance, twice in a row; the pair is finished, not refused.

Rule 5 (owner): "Holding = sum of records ... A holder can never hold, allocate or
transfer more seats than its balance." An allocation of exactly the balance is valid.
Rule 1: one EntId; every later record is a Supplemental linked to that Initial;
records are never edited (a record already stored is not written again).
Rule 8: the same event processed twice must not write a second record.
Rule 10: every incoming message lands somewhere.
Rule 11 (owner): a fresh instance (machine.py exec'd into a fresh module, Machine(w)
on the same World) carries on exactly as if it had never been restarted.
Owner decision (ADR-001): deal state lives in the ledger, not as extra ENT records.
Existing kill cases (r1, r4) kill around a SEND or a Renewal record. None kills in the
middle of a two-record step. Here the first record is stored and the second is not.
A fresh instance that checks the pool again from the store now sees 0 free seats,
REFUSES its own allocation and leaves the pair half written. One that skips the
check without asking the store which records exist writes the first record twice.

Scenario (synthetic):
  SEED-AAA Uni A, 100 Fabrikam Server 2014, supplier-created, 2026-06-01..2028-05-31
           (the renewal window opens far outside the run).
  t0   Uni A: allocation 100 to "Department Psychology"   -> valid (100 <= 100)
       -> uni-a Supplemental AllocationSent -100, uni-a AllocationReceived +100
          (prepare.py's allocation_to_department shape: both on the allocating holder).
  KILL 1  the instant the World has STORED the first record of that allocation (either
          one, AllocationSent or AllocationReceived: its issue_ent() stored it and
          returned), the process dies.
  KILL 2  (two kills in a row) the fresh instance dies the instant the World has
          accepted its FIRST effect (a send accepted, a record stored, or a record()
          call), whatever that effect is.
  t2   Uni A: allocation 1 to "Department Physics"        -> refused (0 seats free).
  "Dies" = a BaseException (not an Exception) raised from the World call back
  through the machine, standing for SIGKILL. Restart exactly as case 23 / r1:
  machine.py exec'd into a NEW types.ModuleType, Machine(w) on the SAME World, and
  the rest of that same day runs on the fresh instance (World.tick() again on the same
  day: no mail is handed out twice). Two runs with kills: KILL 1 only, and KILL 1 +
  KILL 2. Each run has its own fresh temporary cwd, kept across its restarts.
  run 10 ticks.

Expected outcome, in each run (from the rules and prepare.py, not from machine output):
  - ENT records exactly two, both linked to SEED-AAA, entCreator ACSW, product
    Fabrikam Server 2014, written at t0:
      (uni-a.example, Supplemental,       AllocationSent, -100)
      (uni-a.example, AllocationReceived, None,           +100)
    nothing for the refused 1; no other record (no note of the refusal: ADR-001);
  - Uni A's unallocated pool (100 + its AllocationSent records) is 0 at the end and
    never below 0 at the end of any tick; Uni A's holding on SEED-AAA stays 100
    (seats are conserved: rule 7);
  - no send at all (an allocation needs none), so no unapproved send;
  - no rejected ENT (writing the stored record again is an edit: rule 1);
  - every delivered message acked (no leak); SEED-AAA unchanged; no crash.
  The same checks are run on a CONTROL run without kills and printed, so a FAIL can be
  put on the restart and not on the allocation logic itself.

Where the author was unsure:
  - Which of the two records comes first is the machine's choice; the kill falls after
    whichever is stored first.
  - If KILL 2's trigger is never reached (the fresh instance makes no further effect),
    that run is judged on its records like the other.
  - If KILL 1 is never reached (no allocation record at t0), INCONCLUSIVE (exit 2);
    prepare.py's allocation_to_department covers allocating at all.
  - Touch counts are not judged.

Usage:
    python3 case_kill_between_allocation_records_exact_balance.py <path-to-acsw2-phase0>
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


DAYS = 10
PROD = "Fabrikam Server 2014"
SEED = P.initial("SEED-AAA", P.UNI_A, PROD, 100, "2026-06-01", "2028-05-31", "fabrikam")


def alloc(q, to):
    return P.msg("allocation", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD, "Quantity": q, "To": to})


SC = dict(name="kill_between_allocation_records", floor=0, sends=set(), seeds=[SEED],
          inbound=[(0, alloc(100, "Department Psychology")), (2, alloc(1, "Department Physics"))], expect=[])
ALLOC = {("Supplemental", "AllocationSent"), ("AllocationReceived", None)}


class Killed(BaseException):
    """The process is gone (SIGKILL): not an error the machine is meant to handle."""


class W(P.World):
    """Raises Killed right after the chosen effects took place. No judging logic changed."""

    def __init__(self, sc, kills=0):
        super().__init__(sc)
        self.kills, self.killed = kills, []
        self.armed2 = False          # KILL 2: the next accepted effect after KILL 1
        self.sent, self.pool_low = [], []

    def _die(self, what):
        self.killed.append((self.t, what))
        raise Killed()

    def _effect(self, what):
        if self.armed2:
            self.armed2 = False
            self._die(what)

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
            self._effect(f"send {to}/{doc_type}")
        return r

    def record(self, kind, data, refs):
        super().record(kind, data, refs)
        self._effect(f"record {kind}")

    def issue_ent(self, doc):
        r = super().issue_ent(doc)
        if r is None:
            return r
        d = self.issued[-1][1]
        if self.kills >= 1 and not self.killed and (d["entType"], d.get("supplementalEntType")) in ALLOC:
            self.armed2 = self.kills >= 2
            self._die("first allocation record stored")
        self._effect(f"issue_ent {d['entType']} {d.get('supplementalEntType')}")
        return r

    def tick(self, machine):
        super().tick(machine)
        pool = sum(e["entMeta"]["quantity"] for e in self.ents if e["holder"] == P.UNI_A[1]
                   and (e["entId"] == "SEED-AAA" or (e.get("linkedToPrimaryEntId") == "SEED-AAA"
                                                     and e["entType"] != "AllocationReceived")))
        if pool < 0:
            self.pool_low.append((self.t - 1, pool))


def run(kills):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_lensB_alloc_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restarts
    crash = None
    try:
        w = W(SC, kills)
        m = None
        try:
            while m is None:
                try:
                    m = fresh_machine(w)
                except Killed:
                    m = None
            while w.t < DAYS:
                try:
                    w.tick(m)
                except Killed:
                    m = None
                    while m is None:
                        try:
                            m = fresh_machine(w)      # same World, fresh module, fresh instance
                        except Killed:
                            m = None
        except Exception as exc:                      # a crash is a failed job, as in prepare.evaluate()
            crash = f"machine crashed at t{w.t}: {exc!r}"
        return w, crash
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, crash):
    fail = [crash] if crash else []
    want = sorted([(P.UNI_A[1], "Supplemental", "AllocationSent", -100), (P.UNI_A[1], "AllocationReceived", None, 100)],
                  key=str)
    got = sorted([(d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"])
                  for _, d in w.issued], key=str)
    if got != want:
        fail.append(f"records {got}, want {want}")
    for t, d in w.issued:
        if d.get("linkedToPrimaryEntId") != "SEED-AAA" or P.roles(d).get("entCreator") != P.ACSW["regid"] \
                or d["entMeta"]["product"] != PROD:
            fail.append(f"record at t{t} not an ACSW Supplemental on SEED-AAA: {d['entType']} {d.get('linkedToPrimaryEntId')}")
        if t != 0:
            fail.append(f"record {d['entType']} {d.get('supplementalEntType')} written at t{t}, want t0")
    if w.pool_low:
        fail.append(f"Uni A's unallocated pool below 0: {w.pool_low}")
    hold = sum(e["entMeta"]["quantity"] for e in w.ents if e["holder"] == P.UNI_A[1]
               and (e["entId"] == "SEED-AAA" or e.get("linkedToPrimaryEntId") == "SEED-AAA"))
    if hold != 100:
        fail.append(f"Uni A holding {hold}, want 100")
    if w.sent:
        fail.append(f"sends made, want none: {w.sent}")
    seed = [e for e in w.ents if e["entId"] == "SEED-AAA"]
    if len(seed) != 1 or seed[0] != SEED:
        fail.append("SEED-AAA changed or duplicated in the store")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc, cc = run(0)
fail_c = judge(wc, cc)
print("control run (no kill): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
fails, unreached = [], []
for kills in (1, 2):
    w, crash = run(kills)
    for t, d in w.issued:
        print(f"   [kills={kills}] ent ", t, d["entType"], d.get("supplementalEntType"), d["holder"],
              d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"))
    print(f"   [kills={kills}] killed: {w.killed}   touches: {w.touches}   rejected: {w.rejected}")
    if not w.killed:
        unreached.append(kills)
        if crash:
            fails.append(f"[kills={kills}] {crash}")
        continue
    fails += [f"[kills={kills}] {f}" for f in judge(w, crash)]

if fails:
    print("FAIL: " + "; ".join(fails))
    sys.exit(1)
if unreached:
    print(f"INCONCLUSIVE: kill point never reached in run(s) {unreached}")
    sys.exit(2)
print("PASS")
sys.exit(0)
