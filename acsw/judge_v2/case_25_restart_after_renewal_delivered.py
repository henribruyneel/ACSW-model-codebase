"""Judge v2, case 25: restarts after the renewal is delivered (before and after the old term end) do not renew the same term again.

Rule 11 (owner): "State is the record (holding = sum of records, state = last
event): a fresh instance on the same World must carry on exactly as if it had
never been restarted - no second Initial, no second renewal, no re-sent quote or
PO." Rule 1: one EntId; later records are Supplementals on it. Rule 2: Lapsed /
Terminated only on a no, after the current term end. Rule 3: renewal due at end
minus notice, never more than 90 days before the end; the ring opens it itself.
Here everything a fresh instance needs IS in the ENT store (the Renewal record
carries the new end), so unlike cases 23/24 no extra durable state is needed:
the current term end is the limitEnd of the LAST record, not the Initial's.

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+95.
  turn 1   the ring opens the renewal itself (from tick 5) and runs it:
           quote 1500.00, PO 1200.00, delivery, delivery_confirmed (tick t_dc1)
           -> x-acsw:Renewal 0, right.limitEnd END1 = S0+460.
  RESTART1 the day after that delivery_confirmed (fresh instance runs from tick
           t_dc1+1), still before END0: from the fresh instance's point of view the
           Initial's term ends within 90 days - but it is already renewed. This
           placement assumes the turn-1 Renewal is already written by the end of
           the delivery_confirmed tick: a machine that defers it in memory (to a
           later tick) loses it at the restart, and that deferral is itself a
           rule-11 fault (state is the record, not the instance's memory).
  RESTART2 the day after END0 (fresh instance runs from tick 96): the Initial's
           limitEnd is in the past - but the Ent is in life until END1.
  turn 2   due from END1-90 = tick 370: one more renewal -> Renewal 0,
           right.limitEnd END2 = END1+365 = S0+825.
  run 480 ticks. Each restart is a fresh module on the SAME World: machine.py is
  exec'd into a NEW types.ModuleType exactly as prepare.py loads it, and that
  module's Machine(w) is built; the old instance, module and class are dropped.
  Isolation: the control run and the restart run each run in their own fresh
  temporary working directory (tempfile.mkdtemp), the same directory across that
  run's restarts; the process cwd is restored afterwards. A machine that keeps its
  own durable state (its ledger) in files relative to the cwd therefore cannot
  see the other run's files.

Expected outcome (computed from the rules and prepare.py, not from machine output):
  - exactly two x-acsw:Renewal records, quantity 0, holder uni-a, entCreator
    ACSW, linked to SEED-L1, with limitEnd [END1, END2] in that order, each
    written on/after its own turn's delivery_confirmed;
  - no deal send (quote_request, customer/quote, supplier_po, delivery) between
    RESTART1 and tick 370 (END1-90): turn 1 is not run twice;
  - in total exactly two of each deal send, customer quotes 1500.00, supplier POs
    1200.00;
  - supplier/notice: at most one before tick 370 (turn 1; both restarts fall in
    there) and at most two in total (one per turn): a notice re-sent after a
    restart breaks rules 8 and 11;
  - no Lapsed, no Terminated, no new Initial, no other record;
  - Uni A's holding on SEED-L1 stays 10; SEED-L1 unchanged in the store;
  - every delivered message acked; no unapproved send; no rejected ENT.
  The same checks are run on a CONTROL run without restarts; its result is
  printed so a FAIL can be attributed to the restart or to the ring itself.

Self-test (a note, not code): a reviewer built a machine with no durable state
at all - Machine.__new__ returning the old instance from a class-level dict keyed
by id(api) - and it passed this case while a restart only called Machine(w) again
on the already-loaded module, because the class and its dict survived the
"restart". With a fresh module per restart that class is new and its dict empty,
so such a machine must read the current term end from the store (the Renewal's
limitEnd); if it relies on its remembered turn instead, it reopens turn 1 after
RESTART1 or RESTART2 and must FAIL here.

Where prepare.py decides / where the author was unsure:
  - Owner decision on record (ADR-001 "VendorWall", decision section, and the
    owner's master prompt): the ENT store is a projection of ACSW's append-only
    OCEL 2.0 event ledger, so no deal-state notes in it: any record other than
    the two Renewals FAILs (as in cases 22, 23 and 24). Durable state outside the
    ENT store (the machine's own files, its ledger) is allowed.
  - Turn 2 is included so the case also shows the ring was not stopped by the
    restarts (a restarted instance that does nothing at all must not PASS). If the
    ring cannot run turn 2 even without restarts (see the control line), that
    part of a FAIL is not about rule 11.
  - Renewal end = old end + 365 (prepare.py), across the 2028 leap day.
  - The World's facts["delivered_t"] is overwritten per confirmation (judge limit
    (c)); this case records each delivery_confirmed tick itself.
  - Restart = the old instance is dropped without a shutdown hook.
  - Not caught by this case: memory smuggled past the restart outside machine.py's
    module (attributes stashed on the World object, sys.modules, builtins) or
    files at a fixed absolute path shared between runs. Flagged, not judged.
  - The machine runs with a temporary cwd; prepare.py itself does not set the cwd.
    A machine that needs files from the phase-0 directory by relative path would
    fail here for that reason, not for rule 11 (see the control line).
  - If turn 1 is not confirmed before END0, RESTART1 cannot be placed:
    INCONCLUSIVE (exit 2); cases 01/02 cover the ring opening at all.
  - Touch counts are not judged (approver quirk across turns).

Usage:
    python3 case_25_restart_after_renewal_delivered.py <path-to-acsw2-phase0>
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
END2 = P.day(END1, 365)
TURN2_OPEN = END0_T + 365 - 90   # tick 370
DAYS = 480
SC = dict(name="restart_after_renewal_delivered", floor=2, sends=P.DEAL_SENDS | P.NOTICE,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0,
          seeds=[P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END0)],
          inbound=[], expect=[])
DEAL = [("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"), ("customer", "delivery")]
REN = P.EXT + "Renewal"
NOTICE = ("supplier", "notice")


class W(P.World):
    """Records accepted sends and the tick of every delivery_confirmed. No judging logic changed."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []
        self.dc_ticks = []

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        if any(o == self.t and d["type"] == "delivery_confirmed" for o, d in self._later):
            self.dc_ticks.append(self.t)
        super().tick(machine)


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_case25_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restarts
    try:
        w = W(SC)
        m = fresh_machine(w)
        r1 = r2 = None
        for _ in range(DAYS):
            w.tick(m)
            if not restart:
                continue
            if r1 is None and w.dc_ticks and w.t == w.dc_ticks[0] + 1 and w.t <= END0_T:
                r1 = w.t
                m = fresh_machine(w)
            if r2 is None and w.t == END0_T + 1:
                r2 = w.t
                m = fresh_machine(w)
        return w, r1, r2
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, r1):
    fail = []
    kinds = [(s[1], s[2]) for s in w.sent]
    for k in DEAL:
        if kinds.count(k) != 2:
            fail.append(f"{k[0]}/{k[1]} sent {kinds.count(k)} times, want 2")
    for s in w.sent:
        if (s[1], s[2]) == ("customer", "quote") and not P.close(s[4], 1500.0):
            fail.append(f"customer quote {s[4]} at t{s[0]}, want 1500.00")
        if (s[1], s[2]) == ("supplier", "supplier_po") and not P.close(s[4], 1200.0):
            fail.append(f"supplier PO {s[4]} at t{s[0]}, want 1200.00")
    notices = [s for s in w.sent if (s[1], s[2]) == NOTICE]
    if len(notices) > 2:
        fail.append(f"supplier/notice sent {len(notices)} times, want at most 2 (one per turn): {notices}")
    n1 = [s for s in notices if s[0] < TURN2_OPEN]
    if len(n1) > 1:
        fail.append(f"supplier/notice sent {len(n1)} times before t{TURN2_OPEN} (turn 1), want at most 1: {n1}")
    start = r1 if r1 is not None else (w.dc_ticks[0] + 1 if w.dc_ticks else None)
    if start is not None:
        gap = [s for s in w.sent if start <= s[0] < TURN2_OPEN and (s[1], s[2]) in DEAL]
        if gap:
            fail.append(f"deal sends between t{start} and t{TURN2_OPEN} (turn 1 run again or turn 2 opened early): {gap}")
    ren = [(t, d) for t, d in w.issued if d.get("supplementalEntType") == REN]
    ends = [d["entMeta"].get("right", {}).get("limitEnd") for _, d in ren]
    if ends != [END1, END2]:
        fail.append(f"Renewal ends {ends}, want {[END1, END2]}")
    for i, (t, d) in enumerate(ren):
        if d["entMeta"]["quantity"] != 0 or d["holder"] != P.UNI_A[1] or d.get("linkedToPrimaryEntId") != "SEED-L1" \
                or P.roles(d).get("entCreator") != P.ACSW["regid"]:
            fail.append(f"Renewal shape wrong at t{t}")
        if i < len(w.dc_ticks) and t < w.dc_ticks[i]:
            fail.append(f"Renewal {i + 1} at t{t} before its delivery_confirmed (t{w.dc_ticks[i]})")
    for t, d in w.issued:
        if d.get("supplementalEntType") != REN:
            fail.append(f"unexpected record at t{t}: {d['entType']} {d.get('supplementalEntType')} "
                        f"{d['entMeta']['quantity']}")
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


wc, _, _ = run(False)
fail_c = judge(wc, None)
w, r1, r2 = run(True)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
          d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd"))
print(f"delivery_confirmed ticks: {w.dc_ticks}   restart1 before tick: {r1}   restart2 before tick: {r2}"
      f"   touches: {w.touches}")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
if r1 is None:
    print("INCONCLUSIVE: turn 1 was not confirmed before the term end; restart point not reached")
    sys.exit(2)
fail = judge(w, r1)
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
