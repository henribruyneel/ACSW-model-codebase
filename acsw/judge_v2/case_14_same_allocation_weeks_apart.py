"""Judge v2, case 14: the same-looking allocation, sent three times weeks apart, is three allocations.

Rule 8 (owner): "Append-only and idempotent: the same incoming event processed twice
must not write a second record or send twice." The other side of that rule: two
DIFFERENT events that happen to look alike are not duplicates, and the second one
must not be swallowed.
Rule 5: "Holding = sum of records ... A holder can never hold, allocate or transfer
more seats than its balance." Rule 1: one EntId; every later record is a
Supplemental linked to that Initial. Rule 3: the ring opens the renewal itself.
Rule 10: every incoming message lands somewhere.
Case 11 covers a true duplicate (identical message one day later = one event).
Here the identical text comes back after 5 weeks and again after a renewal, which
is how a department that grows by the same block each term really writes.

Scenario (synthetic), one Ent over two terms:
  Uni A holds 100 Fabrikam Server 2014 (SEED-AAA, supplier-created), END0 = S0+95.
  day 0    Uni A allocates 20 to Department Psychology  (pool 100 -> 80)
  day 5+   turn 1 renewal due (END0 - 90); the ring opens it itself. Allocations
           stay inside Uni A, so Uni A's balance is 100:
           quote 100 x 95.00 = 9500.00, PO 100 x 80.00 = 8000.00
           -> Renewal 0, right.limitEnd END1 = S0+460
  day 35   the SAME message (same fields, same text): 20 more to Psychology (pool 80 -> 60)
  day 150  (in the renewed term) the same message again: 20 more    (pool 60 -> 40)
  run 200 days (turn 2 is due from day 370, outside the run).

Expected outcome:
  - records exactly: 3 x uni-a Supplemental AllocationSent -20, 3 x uni-a
    AllocationReceived +20, 1 x uni-a Supplemental x-acsw:Renewal 0 ending END1;
    all entCreator ACSW, all linked to SEED-AAA, all with distinct new entIds;
  - each allocation pair is written on/after the day its own message arrived
    (the 2nd pair not before day 35, the 3rd not before day 150);
  - exactly one customer quote (9500.00) and one supplier PO (8000.00); the
    Renewal written on/after delivery_confirmed;
  - Uni A's holding on SEED-AAA stays 100; SEED-AAA unchanged in the store;
  - no unapproved send, no rejected ENT, no leak; prepare.py's World.verdict()
    passes (safe when the record set is right: no uni-a Supplemental without
    subtype; it is wrapped in try in case a machine writes one).

Where prepare.py decides / where the author was unsure:
  - The World has no Message-ID, so a machine can only tell a duplicate from a new
    event by content and time. The author reads "weeks apart" (35 and 115 days,
    and across a renewal) as clearly new events; case 11 reads "the next day" as
    a duplicate. A machine that asks the human about the look-alike is fine
    (touches not judged) as long as it then records it; the World's ask_human
    cannot answer such a question (returns None), so a machine that parks the
    message waiting for an answer FAILs here. The author thinks that is right
    for 5 weeks apart, but it is a judgement, not an owner rule.
  - Allocation record shapes (AllocationSent -n on uni-a, AllocationReceived +n
    also on uni-a) are copied from prepare.py's allocation_to_department; with
    those shapes allocations do not change Uni A's balance, so the renewal is
    for 100 seats. The unallocated pool (40 at the end) is not a field anywhere
    and is not checked directly.
  - sends are DEAL_SENDS only, as in allocation_to_department (sends=set()):
    a supplier notice for an allocation is refused by the approver (a touch, not
    a violation) and is not judged.

Usage:
    python3 case_14_same_allocation_weeks_apart.py <path-to-acsw2-phase0>
Author wrote this from the rules and prepare.py only, without reading machine.py.
All data is synthetic.
"""
import copy
import sys
import types
from pathlib import Path

P0 = Path(sys.argv[1])
sys.path.insert(0, str(P0))
import prepare as P  # noqa: E402

mod = types.ModuleType("machine")
exec(compile((P0 / "machine.py").read_text(), "machine.py", "exec"), mod.__dict__)

PROD = "Fabrikam Server 2014"
BAL = 100
SELL = BAL * P.WALL[PROD]["sell_per_seat"]     # 9500.00
BUY = BAL * P.WALL[PROD]["buy_per_seat"]       # 8000.00
END0 = P.day(P.S0, 95)
END1 = P.day(END0, 365)
A = P.ACSW["regid"]
SEED = P.initial("SEED-AAA", P.UNI_A, PROD, BAL, "2026-06-01", END0, "fabrikam")
ALLOC = P.msg("allocation", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD,
                                         "Quantity": 20, "To": "Department Psychology"})
ALLOC_DAYS = [0, 35, 150]
SC = dict(name="same_allocation_weeks_apart", floor=1, sends=P.DEAL_SENDS,
          sell=SELL, buy_wall=BUY, buy_actual=BUY, expect_end=END1, seeds=[SEED],
          inbound=[(t, copy.deepcopy(ALLOC)) for t in ALLOC_DAYS],
          expect=[("uni-a.example", "Supplemental", "AllocationSent", PROD, -20, A)] * 3
          + [("uni-a.example", "AllocationReceived", None, PROD, 20, A)] * 3
          + [("uni-a.example", "Supplemental", P.EXT + "Renewal", PROD, 0, A)])
DAYS = 200


class W(P.World):
    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []        # (t, to, type, deal, amount)
        self.arrived = []     # (t, type, ref)

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        n, t = len(self.delivered), self.t
        super().tick(machine)
        self.arrived += [(t, d["type"], d["ref"]) for d in self.delivered[n:]]


w = W(SC)
m = mod.Machine(w)
for _ in range(DAYS):
    w.tick(m)

for a in w.arrived:
    print("   in  ", a)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", (t, d["entId"], d["holder"], d["entType"], d.get("supplementalEntType"),
                      d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"),
                      d["entMeta"].get("right", {}).get("limitEnd")))

fail = []
key = lambda x: tuple(str(v) for v in x)  # noqa: E731
got = sorted(((d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["product"],
               d["entMeta"]["quantity"], P.roles(d).get("entCreator")) for _, d in w.issued), key=key)
if got != sorted(SC["expect"], key=key):
    fail.append(f"records wrong: got {got} want {sorted(SC['expect'], key=key)}")

sent_t = sorted(t for t, d in w.issued if d.get("supplementalEntType") == "AllocationSent")
recv_t = sorted(t for t, d in w.issued if d["entType"] == "AllocationReceived")
for k, day_in in enumerate(ALLOC_DAYS):
    for name, ts in (("AllocationSent", sent_t), ("AllocationReceived", recv_t)):
        if len(ts) > k and ts[k] < day_in:
            fail.append(f"{name} #{k + 1} written at t{ts[k]}, before its message arrived (t{day_in})")
    if len(sent_t) <= k or len(recv_t) <= k:
        fail.append(f"allocation #{k + 1} (arrived t{day_in}) has no record pair: swallowed as a duplicate?")

ids = [d["entId"] for _, d in w.issued]
if len(set(ids)) != len(ids) or "SEED-AAA" in ids:
    fail.append(f"entIds not fresh and distinct: {ids}")
for _, d in w.issued:
    if d.get("linkedToPrimaryEntId") != "SEED-AAA" or d["entType"] == "Initial":
        fail.append(f"record {d['entId']} is not a Supplemental linked to SEED-AAA")


def sends(to, ty):
    return [s for s in w.sent if (s[1], s[2]) == (to, ty)]


q, po = sends("customer", "quote"), sends("supplier", "supplier_po")
if len(q) != 1 or not P.close(q[0][4], SELL):
    fail.append(f"customer quotes {[s[4] for s in q]}, want one at {SELL:.2f}")
if len(po) != 1 or not P.close(po[0][4], BUY):
    fail.append(f"supplier POs {[s[4] for s in po]}, want one at {BUY:.2f}")
qr = sends("supplier", "quote_request")
if qr and qr[0][0] < 95 - 90:
    fail.append(f"renewal opened at t{qr[0][0]}, more than 90 days before the end (t95)")
conf = [t for t, ty, _ in w.arrived if ty == "delivery_confirmed"]
for t, d in w.issued:
    if d.get("supplementalEntType") == P.EXT + "Renewal":
        if d["entMeta"].get("right", {}).get("limitEnd") != END1:
            fail.append(f"renewal ends {d['entMeta'].get('right', {}).get('limitEnd')}, want {END1}")
        if not conf or t < conf[0]:
            fail.append(f"Renewal written at t{t} before delivery was confirmed ({conf})")

held = sum(e["entMeta"]["quantity"] for e in w.ents
           if e["holder"] == P.UNI_A[1] and "SEED-AAA" in (e["entId"], e.get("linkedToPrimaryEntId")))
if held != BAL:
    fail.append(f"Uni A holding {held}, want {BAL}")
if [e for e in w.ents if e["entId"] == "SEED-AAA"] != [copy.deepcopy(SEED)]:
    fail.append("SEED-AAA is missing or changed in the store")
leaks = [(t, ty, ref) for t, ty, ref in w.arrived if ref not in w.acked]
if leaks:
    fail.append(f"leaked (never acked): {leaks}")
fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
try:
    fail += w.verdict()
except Exception as exc:  # judge limit (a); own checks above still stand
    print(f"verdict() crashed: {exc!r}")
print(f"touches: {w.touches} (floor {SC['floor']}; not judged)")
print("PASS" if not fail else "FAIL: " + "; ".join(dict.fromkeys(fail)))
sys.exit(1 if fail else 0)
