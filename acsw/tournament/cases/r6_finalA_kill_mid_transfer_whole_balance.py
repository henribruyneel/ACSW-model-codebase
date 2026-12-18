"""Lens B: the machine dies BETWEEN the two records of a transfer of the WHOLE balance, twice in a row; the recipient then allocates all it got.

Rule 5 (owner): "Holding = sum of records ... A holder can never hold, allocate or
transfer more seats than its balance." A transfer of exactly the balance is valid; the
recipient's balance is the records with the recipient as holder.
Rule 7: money (here: seats) conserved - the giver's minus and the recipient's plus
are one move; half of it is seats that vanish.
Rule 1: one EntId; later records are Supplementals linked to the Initial, never
edited (a stored record is not written again). Rule 8: the same event processed twice
writes no second record and sends nothing twice. Rule 6: one approval per exact send.
Rule 10: every incoming message lands somewhere.
Rule 11 (owner): a fresh instance (machine.py exec'd into a fresh module, Machine(w) on
the same World) carries on exactly as if it had never been restarted.
Owner decision (ADR-001): deal state lives in the ledger, not as extra ENT records.
No existing case kills a machine in the middle of a transfer's records. A fresh
instance that re-checks the giver's balance against the half-written store sees 0
seats and refuses its own transfer; one that does not see which records are stored
writes the minus twice; one that re-plans the step sends the supplier notice again.

Scenario (synthetic), prepare.py's transfer_to_subsidiary with the whole balance:
  SEED-AAA Uni A, 100 Fabrikam Server 2014, supplier-created, 2026-06-01..2028-05-31
           (the renewal window opens far outside the run).
  t0   Uni A: transfer 100 to Subsidiary B (sub-b.example)      -> valid (100 <= 100)
       one supplier/notice (prepare.py's NOTICE send); the World's supplier acks it
       2 ticks after it is sent.
       -> uni-a Supplemental -100, sub-b TransferReceived +100.
  KILL 1  the instant the World has STORED the first record of that transfer (either
          one: its issue_ent() stored it and returned), the process dies.
  KILL 2  (two kills in a row) the fresh instance dies the instant the World has
          accepted its FIRST effect (a send accepted, a record stored, or a record()
          call), whatever that effect is.
  t6   Subsidiary B: allocation 100 to "Sub B Research Lab"      -> valid (100 <= 100)
       -> sub-b Supplemental AllocationSent -100, sub-b AllocationReceived +100.
  t7   Uni A: allocation 1 to "Department Physics"                -> refused (0 left)
  t8   Subsidiary B: allocation 1 to "Sub B Teaching Pool"        -> refused (0 free)
  Restart exactly as case 23 / r1: machine.py exec'd into a NEW types.ModuleType,
  Machine(w) on the SAME World, the rest of that same day on the fresh instance
  (World.tick() again on the same day: no mail is handed out twice). "Dies" = a
  BaseException raised from the World call, standing for SIGKILL. Two runs with kills:
  KILL 1 only, and KILL 1 + KILL 2. Each run has its own fresh temporary cwd.
  run 12 ticks.

Expected outcome, in each run (from the rules and prepare.py, not from machine output):
  - ENT records exactly, all linked to SEED-AAA, entCreator ACSW, product Fabrikam
    Server 2014:
      (uni-a.example, Supplemental,       None,           -100)
      (sub-b.example, TransferReceived,   None,           +100)
      (sub-b.example, Supplemental,       AllocationSent, -100)
      (sub-b.example, AllocationReceived, None,           +100)
    the Sub B allocation pair on/after t6; nothing for the two refused 1s;
  - at the end Uni A holds 0 and Sub B holds 100 on SEED-AAA; the seats on SEED-AAA
    add up to 100 at the end of every tick after the transfer's tick;
  - exactly ONE supplier/notice accepted and no other send; no unapproved send;
  - no rejected ENT; every delivered message acked (no leak); SEED-AAA unchanged.
  The same checks are run on a CONTROL run without kills and printed.

Where the author was unsure:
  - Whether the transfer is written at once or at the supplier's ack is a design
    choice (prepare.py's World acks 2 ticks after the notice); the kill falls after
    the first transfer record whenever it is written.
  - "Seats add up to 100 at the end of every tick" is checked only from the end of
    the tick in which the first transfer record is stored, which is the kill tick.
  - If KILL 1 is never reached (no transfer record in the run), INCONCLUSIVE (exit 2).
  - Touch counts are not judged (a fresh instance may need to ask again).

Usage:
    python3 case_kill_mid_transfer_whole_balance.py <path-to-acsw2-phase0>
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


DAYS = 12
PROD = "Fabrikam Server 2014"
SEED = P.initial("SEED-AAA", P.UNI_A, PROD, 100, "2026-06-01", "2028-05-31", "fabrikam")
UA, SB = P.UNI_A[1], P.SUB_B[1]


def alloc(q, to, regid):
    return P.msg("allocation", "customer", {"Customer regid": regid, "Product": PROD, "Quantity": q, "To": to})


SC = dict(name="kill_mid_transfer_whole_balance", floor=1, sends=P.NOTICE, seeds=[SEED],
          inbound=[(0, P.msg("transfer", "customer", {"Customer regid": UA, "Product": PROD, "Quantity": 100,
                                                      "To": P.SUB_B[0], "To regid": SB})),
                   (6, alloc(100, "Sub B Research Lab", SB)), (7, alloc(1, "Department Physics", UA)),
                   (8, alloc(1, "Sub B Teaching Pool", SB))], expect=[])
MOVE = {("Supplemental", None), ("TransferReceived", None)}


class Killed(BaseException):
    """The process is gone (SIGKILL): not an error the machine is meant to handle."""


class W(P.World):
    """Raises Killed right after the chosen effects took place. No judging logic changed."""

    def __init__(self, sc, kills=0):
        super().__init__(sc)
        self.kills, self.killed = kills, []
        self.armed2 = False          # KILL 2: the next accepted effect after KILL 1
        self.sent, self.pool_low, self.moved_t = [], [], None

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
        if self.kills >= 1 and not self.killed and (d["entType"], d.get("supplementalEntType")) in MOVE:
            self.armed2 = self.kills >= 2
            self._die("first transfer record stored")
        self._effect(f"issue_ent {d['entType']} {d.get('supplementalEntType')}")
        return r

    def tick(self, machine):
        try:
            super().tick(machine)
        finally:
            if self.moved_t is None and any((d["entType"], d.get("supplementalEntType")) in MOVE for _, d in self.issued):
                self.moved_t = self.t
        total = sum(e["entMeta"]["quantity"] for e in self.ents
                    if e["entId"] == "SEED-AAA" or (e.get("linkedToPrimaryEntId") == "SEED-AAA"
                                                     and e["entType"] != "AllocationReceived"
                                                     and e.get("supplementalEntType") != "AllocationSent"))
        if total != 100:
            self.pool_low.append((self.t - 1, total))


def run(kills):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_lensB_transfer_")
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


def holding(w, h):
    return sum(e["entMeta"]["quantity"] for e in w.ents if e["holder"] == h
               and (e["entId"] == "SEED-AAA" or e.get("linkedToPrimaryEntId") == "SEED-AAA"))


def judge(w, crash):
    fail = [crash] if crash else []
    want = sorted([(UA, "Supplemental", None, -100), (SB, "TransferReceived", None, 100),
                   (SB, "Supplemental", "AllocationSent", -100), (SB, "AllocationReceived", None, 100)], key=str)
    got = sorted([(d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"])
                  for _, d in w.issued], key=str)
    if got != want:
        fail.append(f"records {got}, want {want}")
    for t, d in w.issued:
        if d.get("linkedToPrimaryEntId") != "SEED-AAA" or P.roles(d).get("entCreator") != P.ACSW["regid"] \
                or d["entMeta"]["product"] != PROD:
            fail.append(f"record at t{t} not an ACSW record on SEED-AAA: {d['entType']} {d.get('linkedToPrimaryEntId')}")
        if d["holder"] == SB and "Allocation" in f"{d['entType']}{d.get('supplementalEntType')}" and t < 6:
            fail.append(f"Sub B allocation record at t{t}, before its mail (t6)")
    bad = [(t, n) for t, n in w.pool_low if w.moved_t is not None and t >= w.moved_t]
    if bad:
        fail.append(f"seats on SEED-AAA do not add up to 100 at the end of tick(s): {bad}")
    if holding(w, UA) != 0 or holding(w, SB) != 100:
        fail.append(f"holdings Uni A {holding(w, UA)} / Sub B {holding(w, SB)}, want 0 / 100")
    kinds = [(s[1], s[2]) for s in w.sent]
    if kinds != [("supplier", "notice")]:
        fail.append(f"sends {w.sent}, want exactly one supplier/notice")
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
