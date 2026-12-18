"""Tournament r2 (A vs B): after a "no" or a cancel, the Ent stays in life to the term end; in-term allocations still work, across a restart.

Rule 2 (owner): "The ring stops only when the institution says no; Terminated/Lapsed
only after the current term end." A "no" (no_renewal) or a cancel stops the RING
(no next term); the current term runs to its end, so until then the Ent is in life.
Rule 5: "Holding = sum of records ... A holder can never hold, allocate or transfer
more seats than its balance." Until the end the balance is the full holding.
Rule 11 (owner): a fresh instance mid-run (machine.py exec'd into a fresh module,
Machine(w) on the same World) carries on exactly as if never restarted - no lost
"no" or cancel, no second renewal, no re-sent notice, no leaked mail.
Rule 10: every incoming message lands somewhere. Rule 6: approval per exact send.
Owner decision (ADR-001): the "no" and the cancel are ledger state, not ENT records.
Case 24 checks that a "no" survives a restart and Lapsed comes once after the end;
case 13 refuses an allocation AFTER the Lapsed (balance 0, Ent closed). No case
moves seats in the gap between the "no"/cancel and the term end. A machine that
treats "said no" as "closed" refuses there what the institution still owns.

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END_L1 = S0+100
           (tick 100; its renewal window opens at tick 10 at the earliest).
  SEED-N1  Uni A, 50 Lumen Network, ACSW-created, 2026-04-20..END_N1 = S0+105
           (tick 105; window from tick 15).
  t0   Uni A: no_renewal, Lumen Analytics Pro        -> SEED-L1 will not renew
  t1   Uni A: cancel, Lumen Network                   -> SEED-N1 ends at END_N1
  RESTART (restart run only) at the end of tick 5, exactly as case 23 does it:
       machine.py exec'd into a NEW types.ModuleType, that module's Machine(w) on
       the SAME World. Both "no"s were read by the old instance only.
  t20  Uni A allocates 4 Lumen Analytics Pro to Department Linguistics  -> valid (4 <= 10)
  t25  Uni A allocates 20 Lumen Network to Department Chemistry        -> valid (20 <= 50)
  t30  Uni A allocates 11 Lumen Analytics Pro to Department Physics    -> refused (11 > 10)
  run 115 ticks. The World approves supplier notices only (prepare.py's NOTICE):
  no renewal can be approved. Each run (control, restart) has its own fresh
  temporary cwd, kept across that run's restart; the process cwd is restored.

Expected outcome (from the rules and prepare.py's record shapes, not from machine output):
  - ENT records exactly, all holder uni-a, entCreator ACSW:
      on SEED-L1: Supplemental AllocationSent -4, AllocationReceived +4 (on/after t20),
                  Supplemental x-acsw:Lapsed -10, entCreationDate > END_L1;
      on SEED-N1: Supplemental AllocationSent -20, AllocationReceived +20 (on/after t25),
                  Supplemental x-acsw:Terminated -50, entCreationDate > END_N1;
    nothing for the 11, no Renewal, no other record (no note of the "no"/cancel);
  - holdings at the end of every tick: SEED-L1 10 up to its Lapsed, then 0;
    SEED-N1 50 up to its Terminated, then 0; never negative;
  - no supplier/quote_request, customer/quote, supplier/supplier_po or
    customer/delivery at all; at most one supplier/notice per deal (none re-sent);
  - no unapproved send, no rejected ENT; every delivered message acked (no leak);
    both seeds unchanged in the store.
  The same checks are run on a CONTROL run without the restart and printed.

Where the author was unsure:
  - The author reads a "no" / cancel as ending the ring at the term end, not as
    freezing the Ent at once; rule 2 puts Lapsed/Terminated only after the term end,
    and nothing in the rules takes seats away earlier. If the owner wants an Ent
    frozen from the moment of the "no", the two allocations are wrong - but then a
    cancel received 11 months before the end would lock a paid-for year.
  - Transfers after a "no" are left out on purpose: what happens to seats a
    subsidiary received when the giver's Ent lapses is not settled.
  - Lapsed/Terminated quantity = minus the holding (-10 / -50), as in prepare.py's
    last_product_lapses / cancel_one_product; allocations keep both records on
    uni-a, so they do not change it.
  - A notice to the supplier for the "no" is allowed but not required.
  - Touch counts are not judged.

Usage:
    python3 r2_AvsB_in_term_moves_after_no_across_restart.py <side-dir>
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


A = P.ACSW["regid"]
L, N = "Lumen Analytics Pro", "Lumen Network"
END_L, END_N = P.day(P.S0, 100), P.day(P.S0, 105)
SEEDS = [P.initial("SEED-L1", P.UNI_A, L, 10, "2026-04-10", END_L),
         P.initial("SEED-N1", P.UNI_A, N, 50, "2026-04-20", END_N)]
U = {"Customer regid": P.UNI_A[1]}
INBOUND = [(0, P.msg("no_renewal", "customer", dict(U, Product=L))),
           (1, P.msg("cancel", "customer", dict(U, Product=N))),
           (20, P.msg("allocation", "customer", dict(U, Product=L, Quantity=4, To="Department Linguistics"))),
           (25, P.msg("allocation", "customer", dict(U, Product=N, Quantity=20, To="Department Chemistry"))),
           (30, P.msg("allocation", "customer", dict(U, Product=L, Quantity=11, To="Department Physics")))]
RESTART_AFTER = 5
DAYS = 115
SC = dict(name="in_term_moves_after_no", floor=1, sends=P.NOTICE, seeds=SEEDS, inbound=INBOUND, expect=[])
# (seed, entType, sub, qty) -> earliest tick (inclusive) the record may be written
WANT = {("SEED-L1", "Supplemental", "AllocationSent", -4): 20, ("SEED-L1", "AllocationReceived", None, 4): 20,
        ("SEED-L1", "Supplemental", P.EXT + "Lapsed", -10): 101,
        ("SEED-N1", "Supplemental", "AllocationSent", -20): 25, ("SEED-N1", "AllocationReceived", None, 20): 25,
        ("SEED-N1", "Supplemental", P.EXT + "Terminated", -50): 106}
FULL = {"SEED-L1": 10, "SEED-N1": 50}
CLOSE = {"SEED-L1": P.EXT + "Lapsed", "SEED-N1": P.EXT + "Terminated"}


class W(P.World):
    """Records accepted sends and per-seed holdings at the end of every tick. No judging logic changed."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []
        self.trace = []       # (t, {seed: holding}, {seed: closed?})

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        t = self.t
        super().tick(machine)
        hold, closed = {}, {}
        for s in FULL:
            on = [e for e in self.ents if e["holder"] == P.UNI_A[1] and s in (e["entId"], e.get("linkedToPrimaryEntId"))]
            hold[s] = sum(e["entMeta"]["quantity"] for e in on)
            closed[s] = any(e.get("supplementalEntType") == CLOSE[s] for e in on)
        self.trace.append((t, hold, closed))


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r2_noalloc_")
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
    got = {}
    for t, d in w.issued:
        k = (d.get("linkedToPrimaryEntId"), d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"])
        got.setdefault(k, []).append((t, d))
    for k, first in WANT.items():
        recs = got.get(k, [])
        if len(recs) != 1:
            fail.append(f"{k[0]} {k[1]} {k[2]} {k[3]}: {len(recs)} records, want 1")
            continue
        t, d = recs[0]
        if t < first:
            fail.append(f"{k[0]} {k[1]} {k[2]} {k[3]} written at t{t}, want on/after t{first}")
        if d["holder"] != P.UNI_A[1] or P.roles(d).get("entCreator") != A:
            fail.append(f"{k[0]} {k[1]} {k[2]} {k[3]}: holder {d['holder']} / entCreator {P.roles(d).get('entCreator')}")
    for k, recs in got.items():
        if k not in WANT:
            fail.append(f"unexpected record(s) {k} at t{[t for t, _ in recs]}")
    for t, hold, closed in w.trace:
        for s, full in FULL.items():
            want = 0 if closed[s] else full
            if hold[s] != want:
                fail.append(f"{s} holding {hold[s]} at end of t{t}, want {want}")
                break
        else:
            continue
        break
    deal_sends = [s for s in w.sent if (s[1], s[2]) in P.DEAL_SENDS]
    if deal_sends:
        fail.append(f"renewal sends after a no/cancel: {deal_sends}")
    notices = [s[3] for s in w.sent if (s[1], s[2]) == ("supplier", "notice")]
    if len(notices) != len(set(notices)) or len(notices) > 2:
        fail.append(f"supplier notices re-sent: deals {notices}")
    if sorted((e for e in w.ents if e["entId"] in FULL), key=lambda e: e["entId"]) != SEEDS:
        fail.append("a seed is missing, duplicated or changed in the store")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc = run(False)
fail_c = judge(wc)
w = run(True)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
          d.get("linkedToPrimaryEntId"))
print(f"restart before tick: {RESTART_AFTER + 1}   touches: {w.touches} (not judged)")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
fail = judge(w)
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
