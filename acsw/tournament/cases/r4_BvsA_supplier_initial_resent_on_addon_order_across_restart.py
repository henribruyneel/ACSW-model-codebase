"""Tournament r4 (B vs A): the supplier re-sends its own Initial with the keys of an add-on order; it is not duplicated, and the add-on's delivery still lands, across restarts.

Rule 9 (owner): "A supplier-issued Initial is registered once and never duplicated;
ACSW adds information as InfoAdded on it."
Rule 10 (owner): "Every incoming message lands somewhere (no leaks)."
Rule 1: one EntId born once; later records are Supplementals linked to that Initial.
Rule 6: every outward send needs an approval covering that exact send; no ENT before
delivery is confirmed. Rule 8: the add-on order is a separate event that merely looks
like the first one (same product, same seats, other start date): it is processed.
Rule 11 (owner): a machine stopped and replaced by a fresh instance mid-run
(machine.py exec'd into a fresh module, Machine(w) on the same World) carries on
exactly as if it had never been restarted - no second Initial, no re-sent quote or
PO, no leaked mail.
Owner decision (ADR-001): deal state lives in the append-only event ledger; the ENT
store is a projection of it; deal state is NOT written as extra ENT records.
prepare.py's new_deal_supplier_issues_own_ent registers the supplier's Initial ONCE
(one purchase). Case 12 has the same supplier Initial arrive a second time with a
RENEWAL (a Renewal record answers that delivery). No case has it arrive again with a
second NEW order: there the machine's "register the supplier's Initial" step meets
an entId that is already in the store, and must neither write it again nor let the
order's delivery_confirmed go unrecorded.

Scenario (synthetic), prepare.py's Fabrikam supplier (it attaches its own Initial
fabrikam.com_server2014_AAA, entCreator fabrikam.com, to EVERY keys mail, exactly as
prepare.py's World does for this scenario):
  day 0    Uni A requests 100 Fabrikam Server 2014, 2027-02-01..2028-01-31.
           Tube: quote_request -> supplier_quote 8000.00 -> customer/quote 9500.00
           -> customer_po -> supplier/supplier_po 8000.00 -> order_accepted, keys
           (with AAA attached) -> customer/delivery -> delivery_confirmed
           -> AAA registered once + InfoAdded 0 by ACSW.
  RESTART 1  at the end of the tick in which ACSW's first record on AAA was written.
  day 40   Uni A orders an add-on: 100 more Fabrikam Server 2014, co-terminous,
           2027-03-15..2028-01-31 (same seats, same price, other start: NOT a copy
           of the day-0 mail). Same tube, same amounts; the supplier's keys again
           carry AAA (same entId, same content).
  RESTART 2  at the end of the tick in which the add-on's customer/delivery was
           accepted by the World: the add-on's delivery_confirmed lands in front of
           a fresh instance.
  Restarts as case 23: machine.py exec'd into a NEW types.ModuleType, its Machine(w)
  on the SAME World; the run has its own fresh temporary cwd, kept across its
  restarts; the process cwd is restored afterwards. run 130 ticks. A CONTROL run
  without restarts is judged the same way and printed.

Expected outcome (from the rules and prepare.py, not from machine output):
  - exactly 2 of each deal send (supplier/quote_request, customer/quote 9500.00,
    supplier/supplier_po 8000.00, customer/delivery), one per order;
  - in what was issued: exactly ONE Initial, and it is AAA as the supplier sent it
    (entCreator fabrikam.com); no Initial for this product by ACSW or under any
    other entId; NO "duplicate entId" or other rejected ENT;
  - AAA appears once in the store, unchanged apart from entCreationDate;
  - every record ACSW writes is a Supplemental linked to AAA (rule 1), holder uni-a,
    entCreator ACSW, quantity >= 0 (nothing taken away from Uni A);
  - at least one InfoAdded by ACSW on AAA written on/after the FIRST order's
    delivery_confirmed tick, and at least one written on/after the ADD-ON's
    delivery_confirmed tick (rule 9: ACSW adds information as InfoAdded on it);
    no ACSW record before the first delivery_confirmed (rule 6);
  - every delivered message is acked - in particular the add-on's
    delivery_confirmed (rule 10); no unapproved send.

Where the author was unsure:
  - The add-on's seat count is NOT judged: the supplier's own record says 100, and
    whether ACSW adds a quantity record for the add-on seats or only information
    is an owner question. Only "nothing negative" is checked.
  - That the supplier re-sends the SAME Initial with the add-on's keys is prepare.py's
    World mechanic (sc["supplier_ent"] attached to every keys mail), as in case 12;
    it is the natural shape of "a supplier Initial that arrives twice" outside a
    renewal.
  - "Lands" = any ack the World counts (record(), an ENT with refs, a send with refs).
  - If the first order never registers AAA, or the add-on's delivery is never sent,
    the restart points are not reached: INCONCLUSIVE (exit 2); prepare.py's
    new_deal_supplier_issues_own_ent covers the tube itself.
  - Touch counts are not judged (a fresh instance may need to ask).

Usage:
    python3 r4_BvsA_supplier_initial_resent_on_addon_order_across_restart.py <side-dir>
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
AAA = P.initial("fabrikam.com_server2014_AAA", P.UNI_A, PROD, 100, "2027-02-01", "2028-01-31", creator="fabrikam")
ADDON_T = 40
DAYS = 130
SC = dict(name="supplier_initial_resent_on_addon", floor=1, sends=P.DEAL_SENDS | P.NOTICE,
          sell=9500.0, buy_wall=8000.0, buy_actual=8000.0, supplier_ent=AAA,
          seeds=[], expect=[],
          inbound=[(0, P.req(PROD, 100, "2027-02-01", "2028-01-31")),
                   (ADDON_T, P.req(PROD, 100, "2027-03-15", "2028-01-31"))])
A_REG = P.ACSW["regid"]


class W(P.World):
    """Records accepted sends and the tick each delivery_confirmed is delivered. No judging logic changed."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent, self.dc = [], []

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        self.dc += [self.t for o, d in self._later if o == self.t and d["type"] == "delivery_confirmed"]
        super().tick(machine)


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r4_addon_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restarts
    crash, points = None, []
    try:
        w = W(SC)
        m = fresh_machine(w)
        try:
            for _ in range(DAYS):
                w.tick(m)
                if not restart:
                    continue
                if not points and any(P.roles(d).get("entCreator") == A_REG for _, d in w.issued):
                    points.append(w.t)
                    m = fresh_machine(w)         # same World, fresh module, fresh instance
                elif len(points) == 1 and [s for s in w.sent if s[0] >= ADDON_T
                                           and s[1:3] == ("customer", "delivery")]:
                    points.append(w.t)
                    m = fresh_machine(w)
        except Exception as exc:                 # a crash is a failed job, as in prepare.evaluate()
            crash = f"machine crashed at t{w.t}: {exc!r}"
        return w, crash, points
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, crash):
    fail = [crash] if crash else []
    kinds = [(s[1], s[2]) for s in w.sent]
    for k in [("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"),
              ("customer", "delivery")]:
        if kinds.count(k) != 2:
            fail.append(f"{k[0]}/{k[1]} sent {kinds.count(k)} times, want 2 (one per order)")
    for s in w.sent:
        if s[1:3] == ("customer", "quote") and not P.close(s[4], 9500.0):
            fail.append(f"customer quote {s[4]} at t{s[0]}, want 9500.00")
        if s[1:3] == ("supplier", "supplier_po") and not P.close(s[4], 8000.0):
            fail.append(f"supplier PO {s[4]} at t{s[0]}, want 8000.00")
    inits = [(t, d) for t, d in w.issued if d["entType"] == "Initial"]
    if len(inits) != 1 or inits[0][1]["entId"] != AAA["entId"]:
        fail.append(f"Initials issued: {[(t, d['entId'], P.roles(d).get('entCreator')) for t, d in inits]}, "
                    f"want exactly one: {AAA['entId']}")
    in_store = [e for e in w.ents if e["entId"] == AAA["entId"]]
    if len(in_store) != 1 or {k: v for k, v in in_store[0].items() if k != "entCreationDate"} != AAA:
        fail.append(f"{AAA['entId']} in the store {len(in_store)} times or changed")
    first_dc = w.dc[0] if w.dc else None
    addon_dc = w.dc[1] if len(w.dc) > 1 else None
    info = []
    for t, d in w.issued:
        if d["entType"] == "Initial":
            continue
        sub, q = d.get("supplementalEntType"), d["entMeta"]["quantity"]
        if d.get("linkedToPrimaryEntId") != AAA["entId"] or d["holder"] != P.UNI_A[1] \
                or P.roles(d).get("entCreator") != A_REG or d["entMeta"].get("product") != PROD:
            fail.append(f"record at t{t} {d['entType']} {sub} {q}: not uni-a / ACSW / linked to {AAA['entId']}")
        if q < 0:
            fail.append(f"record at t{t} {d['entType']} {sub} takes {q} seats from Uni A")
        if first_dc is None or t < first_dc:
            fail.append(f"record at t{t} {d['entType']} {sub} before any delivery was confirmed (t{first_dc})")
        if d["entType"] == "Supplemental" and sub == "InfoAdded":
            info.append(t)
    if first_dc is None or not [t for t in info if t >= first_dc]:
        fail.append("no InfoAdded on the supplier's Initial for the first order")
    if addon_dc is None or not [t for t in info if t >= addon_dc]:
        fail.append(f"no InfoAdded on the supplier's Initial for the add-on order (its delivery_confirmed t{addon_dc})")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc, crash_c, _ = run(False)
fail_c = judge(wc, crash_c)
w, crash, points = run(True)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", t, d["entId"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
          d.get("linkedToPrimaryEntId"), P.roles(d).get("entCreator"))
print(f"restarts before ticks: {points}   delivery_confirmed at: {w.dc}   touches: {w.touches} (not judged)")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
if len(points) < 2 and not crash:
    print("INCONCLUSIVE: the first order was never registered or the add-on was never delivered; "
          "restart points not reached")
    sys.exit(2)
fail = judge(w, crash)
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
