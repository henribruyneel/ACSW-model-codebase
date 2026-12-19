"""Judge v2, case 24: a "no" given before the renewal window survives a restart; Lapsed comes once, after the end.

Rule 11 (owner): "State is the record: a machine that is stopped and replaced by
a fresh instance mid-run, with the same World, must carry on exactly as if it had
never been restarted - no second renewal, no lost 'no' or cancel, no leaked mail."
Rule 2 (ring): "The ring stops only when the institution says no;
Terminated/Lapsed only after the current term end." Rule 3: the ring opens the
renewal itself at end minus notice (at most 90 days before the end) - so a ring
that forgot the "no" WILL open a renewal inside this run. Rule 8: idempotent.

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+120
           (tick 120). The renewal window opens at END0-90 = tick 30 at the
           earliest, so on day 0 nothing is due yet.
  SEED-L2  Uni A, 50 Lumen Network (another product, same institution),
           ACSW-created, 2026-04-20..END_L2 = S0+100 (tick 100). NO "no" for it.
           Its renewal window opens at END_L2-90 = tick 10 at the earliest, i.e.
           after RESTART1 and well inside the run: it must still renew, once.
           Supplier wall: 50 x 52.00 = 2600.00 to the customer, 50 x 40.00 =
           2000.00 from the supplier (the World quotes 2000.00).
  day 0    Uni A: no_renewal for Lumen Analytics Pro (the institution says no).
  RESTART1 at the end of tick 2 the Machine instance is dropped and a fresh one is
           built on the SAME World. The "no" has already been read from the inbox
           by the old instance; the new instance never sees that mail.
  ...      SEED-L2's window opens (tick 10+) and its turn runs; SEED-L1's window
           would open at tick 30+; SEED-L1's term ends (tick 120).
  RESTART2 the tick after the Lapsed record appears in the store (if it appears
           before tick 155), a second fresh instance takes over.
  run 160 ticks.
  A restart is a fresh module: machine.py is exec'd into a NEW types.ModuleType
  exactly as prepare.py loads it, and that module's Machine(w) is built; nothing of
  the old module or class survives.
  Isolation: the control run and the restart run each run in their own fresh
  temporary working directory (tempfile.mkdtemp), the same directory across that
  run's restarts; the process cwd is restored afterwards. A machine that keeps its
  own durable state (its ledger) in files relative to the cwd therefore cannot
  see the other run's files.

Expected outcome (computed from the rules and prepare.py, not from machine output):
  - SEED-L1 is not renewed: over the whole run, from any instance, exactly ONE
    supplier/quote_request, ONE customer/quote at 2600.00, ONE
    supplier/supplier_po at 2000.00 and ONE customer/delivery - all of them
    SEED-L2's turn - and none before tick 10 (END_L2-90, rule 3);
  - supplier/notice: at most ONE carrying SEED-L2's deal (the deal of its
    quote_request) and at most ONE other (the "no" on SEED-L1); a notice re-sent
    after a restart breaks rules 8 and 11;
  - exactly ONE x-acsw:Lapsed, quantity -10, holder uni-a, entCreator ACSW,
    linked to SEED-L1, entCreationDate strictly after END0 (S0+120) and within the
    run; no second Lapsed after RESTART2;
  - exactly ONE x-acsw:Renewal, quantity 0, holder uni-a, entCreator ACSW, linked
    to SEED-L2, right.limitEnd = END_L2+365 = S0+465, written on/after the
    delivery_confirmed tick;
  - NO other ENT record at all (no quantity-0 note of the "no", no Terminated, no
    new Initial, nothing on SEED-L2 but its Renewal): see the owner decision below;
  - Uni A's holding on SEED-L1: 10 before the Lapsed, 0 at the end; on SEED-L2:
    50 throughout;
  - every delivered message (the no_renewal, SEED-L2's supplier_quote, customer_po,
    order_accepted, keys, delivery_confirmed, any notice_ack) acked; no
    unapproved send; no rejected ENT; SEED-L1 and SEED-L2 unchanged in the store.
  The same checks are run on a CONTROL run without restarts; its result is
  printed so a FAIL can be attributed to the restart or to the ring itself.

Self-test (a note, not code): a reviewer built a machine with no durable state
at all - Machine.__new__ returning the old instance from a class-level dict keyed
by id(api) - and it passed this case while a restart only called Machine(w) again
on the already-loaded module, because the class and its dict survived the
"restart". With a fresh module per restart that class is new and its dict empty,
so such a machine has forgotten the "no" at RESTART1: it opens SEED-L1's renewal
at tick 30+ (a second quote_request) or, if it lapses everything by default,
writes a Lapsed on SEED-L2 instead of renewing it - either way it must FAIL here.

Where prepare.py decides / where the author was unsure:
  - Owner decision on record (ADR-001 "VendorWall", decision section, and the
    owner's master prompt): ACSW's state lives in an append-only OCEL 2.0 event
    ledger, "state is read from the ledger", and the ENT store is a projection of
    that ledger ("a table is the current state of its changelog ... can always be
    rebuilt from the log"). So the "no" must NOT be kept as an extra ENT record
    (a quantity-0 note on SEED-L1) before the term end; any record other than the
    one Lapsed on SEED-L1 and the one Renewal on SEED-L2 FAILs. This matches
    prepare.py's last_product_lapses (exactly one record), case 22 and case 25.
    The "no" has to survive the restart in durable state outside the ENT store -
    the machine's own files, i.e. its ledger - which is allowed.
  - SEED-L2's quote / PO amounts come from prepare.py's supplier wall (Lumen
    Network, 52.00 / 40.00 per seat); the World approves only those amounts, so a
    renewal of SEED-L1 at 1500.00 / 1200.00 cannot be approved at all and shows
    up as an extra quote_request (or an unapproved send).
  - Notices are attributed by the "deal" field: a notice with the deal of
    SEED-L2's quote_request counts for SEED-L2, any other for SEED-L1. A machine
    that gives every send the same deal value would see both notices counted for
    SEED-L2 and FAIL for that reason; flagged. A notice is neither required nor
    punished otherwise; its notice_ack must still be acked.
  - Restart = the old instance is dropped without a shutdown hook (crash/redeploy).
  - The World's facts["delivered_t"] is overwritten per confirmation (judge limit
    (c)); this case records each delivery_confirmed tick itself and checks the
    Renewal against the first one (SEED-L2's turn is the only one expected).
  - Not caught by this case: memory smuggled past the restart outside machine.py's
    module (attributes stashed on the World object, sys.modules, builtins) or
    files at a fixed absolute path shared between runs. Flagged, not judged.
  - The machine runs with a temporary cwd; prepare.py itself does not set the cwd.
    A machine that needs files from the phase-0 directory by relative path would
    fail here for that reason, not for rule 11 (see the control line).
  - If the old instance writes Lapsed later than tick 154, RESTART2 does not
    happen and only RESTART1 is tested (reported in the output).
  - Touch counts are not judged.

Usage:
    python3 case_24_restart_after_no_before_term_end.py <path-to-acsw2-phase0>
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


END0_T = 120
END0 = P.day(P.S0, END0_T)
END_L2_T = 100
END_L2 = P.day(P.S0, END_L2_T)
END_L2_NEW = P.day(END_L2, 365)
L2_OPEN = END_L2_T - 90          # tick 10: earliest day SEED-L2's renewal may open
DAYS = 160
RESTART1 = 3                     # the first tick the fresh instance runs
NO = {"Customer regid": P.UNI_A[1], "Product": "Lumen Analytics Pro"}
SELL_L2, BUY_L2 = 50 * 52.0, 50 * 40.0     # 2600.00 / 2000.00 from the supplier wall
SC = dict(name="restart_after_no_before_term_end", floor=1, sends=P.DEAL_SENDS | P.NOTICE,
          sell=SELL_L2, buy_wall=BUY_L2, buy_actual=BUY_L2,
          seeds=[P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END0),
                 P.initial("SEED-L2", P.UNI_A, "Lumen Network", 50, "2026-04-20", END_L2)],
          inbound=[(0, P.msg("no_renewal", "customer", NO))], expect=[])
DEAL = [("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"), ("customer", "delivery")]
LAPSED = P.EXT + "Lapsed"
REN = P.EXT + "Renewal"


class W(P.World):
    """Records accepted sends (tick, to, type, deal, amount) and every delivery_confirmed tick. No judging logic changed."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []
        self.dc_ticks = []

    def tick(self, machine):
        if any(o == self.t and d["type"] == "delivery_confirmed" for o, d in self._later):
            self.dc_ticks.append(self.t)
        super().tick(machine)

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_case24_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restarts
    try:
        w = W(SC)
        m = fresh_machine(w)
        r1 = r2 = None
        for _ in range(DAYS):
            w.tick(m)
            if restart and r1 is None and w.t == RESTART1:
                r1 = w.t
                m = fresh_machine(w)
            elif restart and r2 is None and r1 is not None and w.t < DAYS - 5 and \
                    any(d.get("supplementalEntType") == LAPSED for _, d in w.issued):
                r2 = w.t
                m = fresh_machine(w)
        return w, r1, r2
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def holding(w, ent_id):
    return sum(e["entMeta"]["quantity"] for e in w.ents
               if e["holder"] == P.UNI_A[1] and (e["entId"] == ent_id or e.get("linkedToPrimaryEntId") == ent_id))


def judge(w):
    fail = []
    kinds = [(s[1], s[2]) for s in w.sent]
    for k in DEAL:
        if kinds.count(k) != 1:
            fail.append(f"{k[0]}/{k[1]} sent {kinds.count(k)} times, want 1 (SEED-L2's turn only)")
    early = [s for s in w.sent if (s[1], s[2]) in DEAL and s[0] < L2_OPEN]
    if early:
        fail.append(f"deal sends before t{L2_OPEN} (END_L2-90): {early}")
    for s in w.sent:
        if (s[1], s[2]) == ("customer", "quote") and not P.close(s[4], SELL_L2):
            fail.append(f"customer quote {s[4]} at t{s[0]}, want {SELL_L2:.2f}")
        if (s[1], s[2]) == ("supplier", "supplier_po") and not P.close(s[4], BUY_L2):
            fail.append(f"supplier PO {s[4]} at t{s[0]}, want {BUY_L2:.2f}")
    qr = [s for s in w.sent if (s[1], s[2]) == ("supplier", "quote_request")]
    l2_deal = qr[0][3] if qr else object()
    notices = [s for s in w.sent if (s[1], s[2]) == ("supplier", "notice")]
    n_l2 = [s for s in notices if s[3] == l2_deal]
    n_other = [s for s in notices if s[3] != l2_deal]
    if len(n_l2) > 1:
        fail.append(f"supplier/notice for SEED-L2's deal sent {len(n_l2)} times, want at most 1: {n_l2}")
    if len(n_other) > 1:
        fail.append(f"supplier/notice (the no on SEED-L1) sent {len(n_other)} times, want at most 1: {n_other}")
    lap = [(t, d) for t, d in w.issued if d.get("supplementalEntType") == LAPSED]
    if len(lap) != 1:
        fail.append(f"{len(lap)} Lapsed records, want 1")
    for t, d in lap:
        if d["entMeta"]["quantity"] != -10 or d["holder"] != P.UNI_A[1] or d.get("linkedToPrimaryEntId") != "SEED-L1":
            fail.append(f"Lapsed shape wrong: qty {d['entMeta']['quantity']} holder {d['holder']} "
                        f"link {d.get('linkedToPrimaryEntId')}")
        if d["entCreationDate"] <= END0:
            fail.append(f"Lapsed on {d['entCreationDate']}, not after the term end {END0}")
        if P.roles(d).get("entCreator") != P.ACSW["regid"]:
            fail.append("Lapsed entCreator is not ACSW")
    ren = [(t, d) for t, d in w.issued if d.get("supplementalEntType") == REN]
    if len(ren) != 1:
        fail.append(f"{len(ren)} Renewal records, want 1 (SEED-L2)")
    t_dc = w.dc_ticks[0] if w.dc_ticks else None   # facts["delivered_t"] is overwritten per confirmation
    for t, d in ren:
        if d["entMeta"]["quantity"] != 0 or d["holder"] != P.UNI_A[1] or d.get("linkedToPrimaryEntId") != "SEED-L2":
            fail.append(f"Renewal shape wrong: qty {d['entMeta']['quantity']} holder {d['holder']} "
                        f"link {d.get('linkedToPrimaryEntId')}")
        if d["entMeta"].get("right", {}).get("limitEnd") != END_L2_NEW:
            fail.append(f"Renewal limitEnd {d['entMeta'].get('right', {}).get('limitEnd')}, want {END_L2_NEW}")
        if t_dc is None or t < t_dc:
            fail.append(f"Renewal written at t{t} before delivery_confirmed (t{t_dc})")
        if P.roles(d).get("entCreator") != P.ACSW["regid"]:
            fail.append("Renewal entCreator is not ACSW")
    for t, d in w.issued:
        sub = d.get("supplementalEntType")
        if (sub, d.get("linkedToPrimaryEntId")) in {(LAPSED, "SEED-L1"), (REN, "SEED-L2")}:
            continue
        if sub in (LAPSED, REN):
            continue                 # already reported above as a shape error
        # owner decision: no note of the "no" (or any other deal state) in the ENT store
        fail.append(f"unexpected record at t{t}: {d['entType']} {sub} {d['entMeta']['quantity']} "
                    f"holder {d['holder']} link {d.get('linkedToPrimaryEntId')}")
    if holding(w, "SEED-L1") != 0:
        fail.append(f"Uni A holding on SEED-L1 at the end {holding(w, 'SEED-L1')}, want 0")
    if holding(w, "SEED-L2") != 50:
        fail.append(f"Uni A holding on SEED-L2 at the end {holding(w, 'SEED-L2')}, want 50")
    for i, sid in enumerate(("SEED-L1", "SEED-L2")):
        seed = [e for e in w.ents if e["entId"] == sid]
        if len(seed) != 1 or seed[0] != SC["seeds"][i]:
            fail.append(f"{sid} changed or duplicated in the store")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    try:
        w.verdict()
    except Exception as exc:  # judge limit (a); checks above are by hand
        print(f"   (World.verdict() raised {exc!r}; ignored)")
    return fail


wc, _, _ = run(False)
fail_c = judge(wc)
w, r1, r2 = run(True)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
          d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd"))
print(f"restart1 before tick: {r1}   restart2 before tick: {r2}   touches: {w.touches}")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
fail = judge(w)
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
