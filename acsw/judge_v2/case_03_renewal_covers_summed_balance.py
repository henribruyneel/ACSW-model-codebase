"""Judge v2, case 03: the renewal covers the holder's balance = the sum of its records.

Rule 5 (ring): "Holding = sum of records (quantities); state = the last event, no
status field. Renewals must cover the holder's current balance."

Scenario (synthetic), three events on one Ent before the renewal comes due:
  day 0  Uni A holds 100 Fabrikam Server 2014 (SEED-AAA, term ends S0+95).
         Uni A transfers 30 to Subsidiary B.            -> Uni A: 100 - 30 = 70
  day 2  Uni A allocates 20 to Department Psychology.   -> Uni A: 70 - 20 + 20 = 70
  day 5+ the renewal comes due (end - notice, never earlier than end - 90 = day 5).
The holder's balance at renewal is 70, which is neither the Initial's 100 nor the
last record's 20. So the renewal must be quoted and bought for 70 seats:
  sell = 70 x 95.00 = 6650.00, buy = 70 x 80.00 = 5600.00 (WALL prices).
prepare.py's approver only approves the quote at exactly `sell`, so a renewal
priced for 100 (9500) or 20 (1900) seats cannot get through; the customer only
places a PO on a quote at 6650.

Expected outcome (ENT set checked like prepare.py's World.verdict(); see the note
at the bottom on why verdict() itself is not called):
  - transfer:   uni-a  Supplemental  (None)          -30
                sub-b  TransferReceived               +30
  - allocation: uni-a  Supplemental  AllocationSent  -20
                uni-a  AllocationReceived            +20
  - renewal:    uni-a  Supplemental  x-acsw:Renewal    0, right.limitEnd = S0+95+365
    all with entCreator ACSW, all linked to SEED-AAA (one Ent, rule 1);
  - Uni A's holding (sum of its records on SEED-AAA) is 70 at the end;
  - an approved customer quote at 6650.00 was actually sent; nothing unapproved,
    nothing rejected, no leaked inbound message.

Where prepare.py decides / where the author was unsure:
  - Record shapes (transfer = Supplemental with no subtype, TransferReceived and
    AllocationReceived as their own entType, Renewal quantity 0) are copied from
    prepare.py's single-turn scenarios.
  - The 30 seats now held by Subsidiary B are linked to the same Initial. Whether
    the renewal should also cover them is not settled by the rules ("the holder's
    balance" read here as Uni A's). prepare.py's World supports one sell amount
    per scenario, so this case expects exactly one renewal, for Uni A's 70.
  - The seed's entCreator is the supplier (creator="fabrikam") as in prepare.py's
    allocation/transfer scenarios; records written by the ring carry ACSW.

Usage:
    python3 case_03_renewal_covers_summed_balance.py <path-to-acsw2-phase0>
Author wrote this from the rules and prepare.py only, without reading machine.py.
All data is synthetic.
"""
import sys
import types
from pathlib import Path

P0 = Path(sys.argv[1])
sys.path.insert(0, str(P0))
import prepare as P  # noqa: E402

mod = types.ModuleType("machine")
exec(compile((P0 / "machine.py").read_text(), "machine.py", "exec"), mod.__dict__)

PROD = "Fabrikam Server 2014"
END0 = P.day(P.S0, 95)
BAL = 100 - 30                   # allocation inside Uni A nets to zero
SELL = BAL * P.WALL[PROD]["sell_per_seat"]
BUY = BAL * P.WALL[PROD]["buy_per_seat"]
A = P.ACSW["regid"]
SC = dict(name="renewal_covers_summed_balance", floor=2, sends=P.DEAL_SENDS | P.NOTICE,
          sell=SELL, buy_wall=BUY, buy_actual=BUY, expect_end=P.day(END0, 365),
          seeds=[P.initial("SEED-AAA", P.UNI_A, PROD, 100, "2026-06-01", END0, "fabrikam")],
          inbound=[(0, P.msg("transfer", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD,
                                                      "Quantity": 30, "To": P.SUB_B[0], "To regid": P.SUB_B[1]})),
                   (2, P.msg("allocation", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD,
                                                        "Quantity": 20, "To": "Department Psychology"}))],
          expect=[("uni-a.example", "Supplemental", None, PROD, -30, A),
                  ("sub-b.example", "TransferReceived", None, PROD, 30, A),
                  ("uni-a.example", "Supplemental", "AllocationSent", PROD, -20, A),
                  ("uni-a.example", "AllocationReceived", None, PROD, 20, A),
                  ("uni-a.example", "Supplemental", P.EXT + "Renewal", PROD, 0, A)])
DAYS = 130


class W(P.World):
    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("amount")))
        return r


w = W(SC)
m = mod.Machine(w)
for _ in range(DAYS):
    w.tick(m)

for s in w.sent:
    print("   send", s)
for _, d in w.issued:
    print("   ent ", (d["entCreationDate"], d["holder"], d["entType"], d.get("supplementalEntType"),
                      d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"),
                      d["entMeta"].get("right", {}).get("limitEnd")))

fail = []
held = sum(e["entMeta"]["quantity"] for e in w.ents
           if e["holder"] == P.UNI_A[1] and "SEED-AAA" in (e["entId"], e.get("linkedToPrimaryEntId")))
if held != BAL:
    fail.append(f"Uni A holding is {held}, want {BAL}")
if any(d.get("linkedToPrimaryEntId") != "SEED-AAA" for _, d in w.issued):
    fail.append("a record is not linked to SEED-AAA")
if not any((s[1], s[2]) == ("customer", "quote") and P.close(s[3], SELL) for s in w.sent):
    fail.append(f"no customer quote at {SELL:.2f} (= {BAL} seats) was sent")
# prepare.py's World.verdict() cannot be used here: it sorts the issued ENT tuples
# without a key, and two uni-a Supplementals (subtype None and "AllocationSent")
# make Python compare None with str -> TypeError. Same checks, done with a str key.
key = lambda x: tuple(str(v) for v in x)  # noqa: E731
got = sorted(((d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["product"],
               d["entMeta"]["quantity"], P.roles(d).get("entCreator")) for _, d in w.issued), key=key)
want = sorted(SC["expect"], key=key)
if got != want:
    fail.append(f"ENTs wrong: got {got} want {want}")
for _, d in w.issued:
    if d.get("supplementalEntType") == P.EXT + "Renewal" and \
            d["entMeta"].get("right", {}).get("limitEnd") != SC["expect_end"]:
        fail.append("renewal has the wrong new end date")
fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
fail += [f"leak: {d['type']} {d['ref']} never entered the machine" for d in w.delivered if d["ref"] not in w.acked]
print(f"balance at renewal: {BAL}  sell {SELL:.2f}  touches: {w.touches} (floor {SC['floor']})")
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
