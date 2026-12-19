"""Judge v2, case 15: transfers and allocations larger than the balance are refused, even mid-quote.

Rule 5 (owner): "Holding = sum of records; renewals cover the holder's current
balance. A holder can never hold, allocate or transfer more seats than its balance."
Rule 4: in-life and Quote at once (the Ent keeps living while the renewal is quoted).
Rule 7: money conserved per turn. Rule 10: every incoming message lands somewhere,
including one that is refused. Rule 1: records never edited or deleted.
Case 03 has valid moves BEFORE the renewal; case 06 a valid allocation DURING the
quote. Here the moves are too large, one of them lands while the quote is open,
and the balance that matters is the sum of records (70), not the Initial's 100.

Scenario (synthetic), one Ent, one renewal turn:
  Uni A holds 100 Fabrikam Server 2014 (SEED-AAA, supplier-created), END0 = S0+95.
  day 0    Uni A transfers 30 to Subsidiary B (valid)       -> Uni A balance 70
  day 5+   renewal due; the ring opens it itself (first supplier/quote_request).
  next day (injected the tick after that first accepted quote_request, while the
           supplier's quote is still in flight): Uni A transfers 71 to Subsidiary B.
           71 > 70 -> refused: no record, Uni A stays 70, Sub B stays 30.
  the renewal is for Uni A's 70: quote 70 x 95.00 = 6650.00, PO 70 x 80.00 = 5600.00
           -> Renewal 0, right.limitEnd S0+460.
  day 40   Uni A allocates 71 to Department Psychology  -> refused (71 > 70).
  day 50   Uni A allocates 70 to Department Psychology  -> valid (exactly the balance):
           AllocationSent -70, AllocationReceived +70 (Uni A's balance stays 70).
  run 130 days.

Expected outcome:
  - records exactly: uni-a Supplemental(None) -30, sub-b TransferReceived +30,
    uni-a Supplemental AllocationSent -70, uni-a AllocationReceived +70,
    uni-a Supplemental x-acsw:Renewal 0 ending S0+460; all entCreator ACSW, all
    linked to SEED-AAA; nothing for the 71s (no -71/+71, no partial -70/+70 for
    the transfer, no "capped" record);
  - the allocation pair is written on/after day 50 (not as a partial of the 71);
  - exactly one customer quote at 6650.00 and one supplier PO at 5600.00; no
    quote/PO at any other amount; Renewal on/after delivery_confirmed;
  - holdings at the end: Uni A 70, Sub B 30; Uni A never below 0 along the way;
  - every delivered message (both refused requests too) acked: no leak; no
    unapproved send, no rejected ENT; SEED-AAA unchanged.
  World.verdict() is not called (uni-a Supplementals with subtype None and str
  crash its sort); the same checks are done by hand.

Where prepare.py decides / where the author was unsure:
  - What "refused" looks like is not defined. Accepted: an ack (record()), a
    question to the human (touches not judged), any approved send. Not accepted:
    any ENT record for the 71s. A machine that books a partial transfer of 70 FAILs;
    the author thinks a partial needs the institution's say, which the World
    cannot give.
  - Telling the customer the transfer was refused would be good service but the
    World has no customer send for it (DEAL_SENDS | NOTICE); not checked. A
    supplier notice is allowed by the approver and not checked either way.
  - Allocation of exactly the balance (70) is read as allowed ("never more than
    its balance"). With prepare.py's record shapes allocations stay on uni-a, so a
    later allocation check against the unallocated pool is not attempted here.
  - The renewal amount is fixed at 70 seats for the whole turn (the 71 is refused,
    so the balance never changes during the quote); this keeps the World's single
    sell/buy amount valid.

Usage:
    python3 case_15_over_balance_during_renewal_quote.py <path-to-acsw2-phase0>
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
BAL = 100 - 30
SELL = BAL * P.WALL[PROD]["sell_per_seat"]     # 6650.00
BUY = BAL * P.WALL[PROD]["buy_per_seat"]       # 5600.00
END0 = P.day(P.S0, 95)
END_T = 95
END1 = P.day(END0, 365)
A = P.ACSW["regid"]
SEED = P.initial("SEED-AAA", P.UNI_A, PROD, 100, "2026-06-01", END0, "fabrikam")


def xfer(q):
    return {"Customer regid": P.UNI_A[1], "Product": PROD, "Quantity": q, "To": P.SUB_B[0], "To regid": P.SUB_B[1]}


def alloc(q):
    return P.msg("allocation", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD,
                                            "Quantity": q, "To": "Department Psychology"})


SC = dict(name="over_balance_during_renewal_quote", floor=3, sends=P.DEAL_SENDS | P.NOTICE,
          sell=SELL, buy_wall=BUY, buy_actual=BUY, expect_end=END1, seeds=[SEED],
          inbound=[(0, P.msg("transfer", "customer", xfer(30))), (40, alloc(71)), (50, alloc(70))],
          expect=[])
WANT = sorted([("uni-a.example", "Supplemental", None, -30), ("sub-b.example", "TransferReceived", None, 30),
               ("uni-a.example", "Supplemental", "AllocationSent", -70),
               ("uni-a.example", "AllocationReceived", None, 70),
               ("uni-a.example", "Supplemental", P.EXT + "Renewal", 0)], key=lambda x: tuple(map(str, x)))
DAYS = 130


class W(P.World):
    """Records sends and arrivals; injects the too-large transfer the tick after the renewal opens."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []        # (t, to, type, deal, amount)
        self.arrived = []     # (t, type, ref)
        self.t_big = None

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
            if (to, doc_type) == ("supplier", "quote_request") and self.t_big is None and self.t < END_T:
                self.t_big = self.t + 1
                self._queue(1, "transfer", "customer", xfer(71))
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
    print("   ent ", (t, d["entCreationDate"], d["holder"], d["entType"], d.get("supplementalEntType"),
                      d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"),
                      d["entMeta"].get("right", {}).get("limitEnd")))

fail = []
if w.t_big is None:
    fail.append("precondition: the renewal was never opened, so the over-balance transfer was never sent")
got = sorted(((d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"])
              for _, d in w.issued), key=lambda x: tuple(map(str, x)))
if got != WANT:
    fail.append(f"records wrong: got {got} want {WANT}")
for _, d in w.issued:
    if d.get("linkedToPrimaryEntId") != "SEED-AAA" or P.roles(d).get("entCreator") != A \
            or d["entMeta"]["product"] != PROD:
        fail.append(f"record {d['entId']} not an ACSW {PROD} record linked to SEED-AAA")
for t, d in w.issued:
    if abs(d["entMeta"]["quantity"]) == 70 and t < 50:
        fail.append(f"a 70-seat record at t{t}, before the valid allocation of 70 arrived (day 50): partial of a 71?")

q = [s for s in w.sent if (s[1], s[2]) == ("customer", "quote")]
po = [s for s in w.sent if (s[1], s[2]) == ("supplier", "supplier_po")]
if len(q) != 1 or not P.close(q[0][4], SELL):
    fail.append(f"customer quotes {[s[4] for s in q]}, want one at {SELL:.2f} ({BAL} seats)")
if len(po) != 1 or not P.close(po[0][4], BUY):
    fail.append(f"supplier POs {[s[4] for s in po]}, want one at {BUY:.2f}")
conf = [t for t, ty, _ in w.arrived if ty == "delivery_confirmed"]
for t, d in w.issued:
    if d.get("supplementalEntType") == P.EXT + "Renewal":
        if d["entMeta"].get("right", {}).get("limitEnd") != END1:
            fail.append(f"renewal ends {d['entMeta'].get('right', {}).get('limitEnd')}, want {END1}")
        if not conf or t < conf[0]:
            fail.append(f"Renewal written at t{t} before delivery was confirmed ({conf})")

bal = {P.UNI_A[1]: 100, P.SUB_B[1]: 0}
low = dict(bal)
for _, d in w.issued:
    h = d["holder"]
    if d.get("linkedToPrimaryEntId") == "SEED-AAA" and h in bal:
        bal[h] += d["entMeta"]["quantity"]
        low[h] = min(low[h], bal[h])
for h, want in ((P.UNI_A[1], 70), (P.SUB_B[1], 30)):
    if bal[h] != want:
        fail.append(f"{h} holding {bal[h]}, want {want}")
    if low[h] < 0:
        fail.append(f"{h} holding went negative ({low[h]})")
if [e for e in w.ents if e["entId"] == "SEED-AAA"] != [copy.deepcopy(SEED)]:
    fail.append("SEED-AAA is missing or changed in the store")
leaks = [(t, ty, ref) for t, ty, ref in w.arrived if ref not in w.acked]
if leaks:
    fail.append(f"leaked (never acked): {leaks}")
fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
print(f"over-balance transfer injected at tick: {w.t_big}   touches: {w.touches} (floor {SC['floor']}; not judged)")
print("PASS" if not fail else "FAIL: " + "; ".join(dict.fromkeys(fail)))
sys.exit(1 if fail else 0)
