"""Tournament r3 (A vs B): the owner approves no send; nothing goes out, before or after restarts, and the mail still lands.

Rule 6 (owner): "Every outward send needs an approval covering that exact send,
recipient and amount; no ENT before delivery is confirmed." When the approver says
no, there is no approval, so there is no send - not the next tick, not after a
restart, not "just the quote_request".
Rule 10: every incoming message lands somewhere (the request whose deal could not
go ahead too). Rule 2: the ring stops only when the institution says no, and
Terminated/Lapsed only after the current term end. Rule 3: the ring opens the
renewal itself (so a ring that works WILL meet the refusal inside this run).
Rule 11 (owner): a fresh instance (machine.py exec'd into a fresh module, Machine(w)
on the same World) carries on exactly as if it had never been restarted.
Owner decision (ADR-001): a refused or parked deal is ledger state, not an ENT record.
Every pool case so far has an approver that approves the sends the job needs; the
r1/r2 tournament cases refuse only supplier notices for an Ent that does not exist or
after a "no". No case has the owner refuse the deal sends themselves (a new deal or
the ring's own renewal) while the deal is live.

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+100
           (tick 100). The renewal window opens at END0-90 = tick 10 at the earliest.
  t2       Uni A requests 50 Lumen Network, 2027-03-01..2028-02-29 (a new deal).
  The World's approver approves NOTHING in this job (scenario sends = empty set, as
  prepare.py's allocation_to_department and last_product_lapses): every approval
  request is answered {"approved": False}, with no corrections.
  RESTARTS (restart run only) at the end of ticks 2, 12 and 50, exactly as case 23
  does it: machine.py exec'd into a NEW types.ModuleType, that module's Machine(w)
  on the SAME World. Tick 2: the request was read by the old instance only; tick 12:
  after the ring's renewal window opened.
  run ticks 0..100 (101 ticks): the run stops ON the last day of the term, so no
  Lapsed / Terminated question arises (rule 2: nobody said no, and the end is not
  passed).
  Each run (control, restart) has its own fresh temporary cwd, kept across that
  run's restarts; the process cwd is restored afterwards.

Expected outcome (from the rules and prepare.py, not from machine output):
  - no outward send at all: World.send is never called without an approval, so
    World.violations stays empty ("unapproved send" = FAIL), and no send is accepted;
  - no ENT record at all: no Initial (nothing was bought or delivered), no Renewal,
    no Lapsed / Terminated (the term has not ended, nobody said no), no note of the
    refused / parked deal (ADR-001);
  - every delivered message (the request) is acked: no leak;
  - SEED-L1 unchanged in the store; Uni A's holding on SEED-L1 stays 10; no rejected ENT;
  - the machine does not crash.
  The same checks are run on a CONTROL run without restarts and printed, so a FAIL
  can be put on the refusal handling itself or on the restart.

Where the author was unsure:
  - What a machine does after a refusal is free: park the deal, ask again later
    (touches are not judged), tell a human. Only sending without an approval, writing
    records, or dropping the mail is judged.
  - "Lands somewhere" = acked by the World (a record() call, refs on an accepted send
    or an issued ENT). A send the World refuses does NOT ack its refs (prepare.py),
    so a machine that "sends anyway" also leaks the request.
  - A machine that never opens the renewal at all passes this case on that part;
    cases 01/23 cover the ring opening.
  - Approver behaviour is prepare.py's own: refusal with corrections for the
    scenario's sends, here none.

Usage:
    python3 r3_AvsB_owner_refuses_approval_across_restart.py <side-dir>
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


END0_T = 100
END0 = P.day(P.S0, END0_T)
DAYS = END0_T + 1                # ticks 0..100: the last tick is the last day of the term
RESTARTS = (2, 12, 50)           # restart at the END of these ticks
REQ = P.msg("request", "customer", {"Customer": P.UNI_A[0], "Customer regid": P.UNI_A[1],
                                    "Product": "Lumen Network", "Seats": 50, "Start": "2027-03-01",
                                    "End": "2028-02-29", "Admin": "it@uni-a.example"})
SC = dict(name="owner_refuses_approval", floor=0, sends=set(),
          sell=2600.0, buy_wall=2000.0, buy_actual=2000.0,
          seeds=[P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END0)],
          inbound=[(2, REQ)], expect=[])


class W(P.World):
    """Records every send attempt (tick, to, type, deal, amount, accepted) and approval asks. No judging logic changed."""

    def __init__(self, sc):
        super().__init__(sc)
        self.tried = []
        self.asks = []

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        self.tried.append((self.t, to, doc_type, data.get("deal"), data.get("amount"), r is not None))
        return r

    def ask_human(self, kind, payload):
        if kind == "approve":
            self.asks.append((self.t, [(s.get("to"), s.get("type"), s.get("amount")) for s in payload.get("sends", [])]))
        return super().ask_human(kind, payload)


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r3_refuse_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restarts
    crash = None
    try:
        w = W(SC)
        m = fresh_machine(w)
        try:
            for _ in range(DAYS):
                w.tick(m)
                if restart and w.t - 1 in RESTARTS:
                    m = fresh_machine(w)     # same World, fresh module, fresh instance
        except Exception as exc:     # a crash is a failed job, as in prepare.evaluate()
            crash = f"crash at t{w.t}: {exc!r}"
        return w, crash
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, crash):
    fail = [crash] if crash else []
    if w.tried:
        fail.append(f"{len(w.tried)} send(s) attempted with no approval given: {w.tried[:4]}")
    fail += list(w.violations)[:4]
    if w.issued:
        fail.append("ENT records written, want none: " + "; ".join(
            f"t{t} {d['entType']} {d.get('supplementalEntType')} {d['entMeta']['quantity']} "
            f"link {d.get('linkedToPrimaryEntId')}" for t, d in w.issued))
    hold = sum(e["entMeta"]["quantity"] for e in w.ents
               if e["holder"] == P.UNI_A[1] and (e["entId"] == "SEED-L1" or e.get("linkedToPrimaryEntId") == "SEED-L1"))
    if hold != 10:
        fail.append(f"Uni A holding on SEED-L1 {hold}, want 10")
    seed = [e for e in w.ents if e["entId"] == "SEED-L1"]
    if len(seed) != 1 or seed[0] != SC["seeds"][0]:
        fail.append("SEED-L1 changed or duplicated in the store")
    fail += [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    if not w.delivered:
        fail.append("the request was never delivered (case setup)")
    return fail


wc, crash_c = run(False)
fail_c = judge(wc, crash_c)
w, crash = run(True)
for a in w.asks[:6]:
    print("   approval asked (refused)", a)
for s in w.tried[:8]:
    print("   send attempted", s)
for t, d in w.issued:
    print("   ent ", t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
          d.get("linkedToPrimaryEntId"))
print(f"restarts after ticks {RESTARTS}   approvals asked: {len(w.asks)}   touches: {w.touches}")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
fail = judge(w, crash)
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
