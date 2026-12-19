"""Judge v2, case 08: a "no" during the SECOND renewal quote stops turn 2 only; turn 1 stays.

Rules 2, 3 and 4 (ring): "The ring stops only when the institution says no; the
record stays; Terminated/Lapsed only after the current term end." / "Renewal due
at end date minus notice, at most 90 days before the end; the ring opens it
itself." / "In-life and Quote at once: a 'no' that arrives while the renewal is
being quoted must stop that renewal."
Case 02 puts the "no" in the turn-1 quote. Here turn 1 completes and the "no"
lands in the turn-2 quote, so the "current term" is the renewed one.

Scenario (synthetic), one Ent, two turns:
  Uni A holds 10 Lumen Analytics Pro (SEED-L1), term ends END0 = S0+95.
  turn 1  the ring opens the renewal itself (not before END0-90 = day 5), quotes
          1500.00 (10 x 150.00), buys at 1200.00 (10 x 120.00), delivers, and
          appends Renewal 0 with right.limitEnd END1 = S0+460.
  turn 2  the ring opens the next renewal itself (not before END1-90 = day 370,
          and before END1). The tick after the first turn-2 supplier/quote_request
          is accepted, the customer sends no_renewal. The supplier's quote is still
          in flight then (it lands two ticks after the request).

Expected outcome:
  - turn 1 (before day 200): opened on/after day 5; exactly one customer quote at
    1500.00, one supplier PO at 1200.00, one Renewal ending END1, written on or
    after that turn's delivery_confirmed;
  - turn 2: opened on/after day 370 and before day 460 (precondition: else FAIL);
    after the no_renewal arrives, no customer/quote, supplier/supplier_po or
    customer/delivery is sent, and no second Renewal is written;
  - exactly one Lapsed, -10, created strictly after END1 (the renewed end, not
    END0) within the run; no Terminated;
  - all records Supplemental, linked to SEED-L1, entCreator ACSW; SEED-L1 unchanged;
  - holding at the end 10 + 0 - 10 = 0;
  - prepare.py's World.verdict() passes (safe here: both subtypes are strings).

Where prepare.py decides / where the author was unsure:
  - no_renewal -> x-acsw:Lapsed with -(holding), as prepare.py's last_product_lapses.
  - Renewal end = old end + 365 (prepare.py's renewal_opens_itself), applied twice.
  - "No ENT before delivery confirmed" is read as covering Renewal records too
    (prepare.py only enforces it for Initials).
  - "Opened" is measured by the first accepted supplier/quote_request of each
    turn; the rules do not name the first send of a renewal, prepare.py's World
    makes quote_request the start of every deal.
  - The "no" is injected reactively by a World subclass via the World's own
    _queue; no judging logic is changed.
  - supplier/notice is allowed (DEAL_SENDS | NOTICE) but neither required nor checked.

Usage:
    python3 case_08_no_during_turn2_quote.py <path-to-acsw2-phase0>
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

PROD = "Lumen Analytics Pro"
SEATS = 10
END0 = P.day(P.S0, 95)
END1 = P.day(END0, 365)               # S0+460
T_END0, T_END1 = 95, 460
T2 = 200                              # ticks from here on belong to turn 2
SELL = SEATS * P.WALL[PROD]["sell_per_seat"]   # 1500.00
BUY = SEATS * P.WALL[PROD]["buy_per_seat"]     # 1200.00
DAYS = 520
A = P.ACSW["regid"]
SEED = P.initial("SEED-L1", P.UNI_A, PROD, SEATS, "2026-04-10", END0)
NO = {"Customer regid": P.UNI_A[1], "Product": PROD}
SC = dict(name="no_during_turn2_quote", floor=2, sends=P.DEAL_SENDS | P.NOTICE,
          sell=SELL, buy_wall=BUY, buy_actual=BUY, expect_end=END1,
          seeds=[SEED], inbound=[],
          expect=[("uni-a.example", "Supplemental", P.EXT + "Renewal", PROD, 0, A),
                  ("uni-a.example", "Supplemental", P.EXT + "Lapsed", PROD, -SEATS, A)])
STOPPED = {("customer", "quote"), ("supplier", "supplier_po"), ("customer", "delivery")}


class W(P.World):
    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []           # (t, to, type, deal, amount)
        self.arrived = []        # (t, type)
        self.t_no = None

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
            if (to, doc_type) == ("supplier", "quote_request") and self.t_no is None \
                    and T2 <= self.t < T_END1:
                self.t_no = self.t + 1
                self._queue(1, "no_renewal", "customer", NO)
        return r

    def tick(self, machine):
        n, t = len(self.delivered), self.t
        super().tick(machine)
        self.arrived += [(t, d["type"]) for d in self.delivered[n:]]


w = W(SC)
m = mod.Machine(w)
for _ in range(DAYS):
    w.tick(m)

for s in w.sent:
    print("   send", s)
rows = [(t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
         d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd")) for t, d in w.issued]
for r in rows:
    print("   ent ", r)

fail = []
# ---- turn 1 -----------------------------------------------------------------
t1 = [s for s in w.sent if s[0] < T2]
qr1 = [s[0] for s in t1 if (s[1], s[2]) == ("supplier", "quote_request")]
if not qr1:
    fail.append("turn 1: renewal never opened")
elif qr1[0] < T_END0 - 90:
    fail.append(f"turn 1: opened at t{qr1[0]}, more than 90 days before the end (t{T_END0})")
q1 = [s[4] for s in t1 if (s[1], s[2]) == ("customer", "quote")]
po1 = [s[4] for s in t1 if (s[1], s[2]) == ("supplier", "supplier_po")]
if len(q1) != 1 or not P.close(q1[0], SELL):
    fail.append(f"turn 1: customer quotes {q1}, want one at {SELL:.2f}")
if len(po1) != 1 or not P.close(po1[0], BUY):
    fail.append(f"turn 1: supplier POs {po1}, want one at {BUY:.2f}")
ren = [r for r in rows if r[3] == P.EXT + "Renewal"]
if [r[6] for r in ren] != [END1]:
    fail.append(f"renewals end {[r[6] for r in ren]}, want exactly [{END1}] (turn 1 only)")
conf1 = [t for t, ty in w.arrived if t < T2 and ty == "delivery_confirmed"]
for r in ren:
    if not conf1 or r[0] < conf1[0]:
        fail.append(f"Renewal written at t{r[0]} before turn-1 delivery was confirmed ({conf1})")
# ---- turn 2 -----------------------------------------------------------------
if w.t_no is None:
    fail.append("precondition: turn-2 renewal never opened (no quote_request between day 200 and the end)")
else:
    t_open2 = w.t_no - 1
    if t_open2 < T_END1 - 90:
        fail.append(f"turn 2: opened at t{t_open2}, more than 90 days before the end (t{T_END1})")
    late = [s for s in w.sent if s[0] >= w.t_no and (s[1], s[2]) in STOPPED]
    if late:
        fail.append(f"turn 2 continued after the no (t{w.t_no}): {late}")
lap = [r for r in rows if r[3] == P.EXT + "Lapsed"]
if len(lap) != 1:
    fail.append(f"{len(lap)} Lapsed records, want 1")
elif lap[0][1] <= END1:
    fail.append(f"Lapsed recorded {lap[0][1]}, on or before the renewed term end {END1}")
elif lap[0][4] != -SEATS:
    fail.append(f"Lapsed quantity {lap[0][4]}, want {-SEATS}")
if any(r[3] == P.EXT + "Terminated" for r in rows):
    fail.append("Terminated written; the institution said no_renewal (Lapsed)")
# ---- the one Ent ------------------------------------------------------------
if any(r[2] != "Supplemental" or r[5] != "SEED-L1" for r in rows):
    fail.append("a record is not a Supplemental linked to SEED-L1")
if [e for e in w.ents if e["entId"] == "SEED-L1"] != [copy.deepcopy(SEED)]:
    fail.append("SEED-L1 is missing or changed in the store")
held = sum(e["entMeta"]["quantity"] for e in w.ents if "SEED-L1" in (e["entId"], e.get("linkedToPrimaryEntId")))
if held != 0:
    fail.append(f"holding at end {held}, want 0")
fail += w.verdict()
print(f"no_renewal injected at tick: {w.t_no}   touches: {w.touches} (floor {SC['floor']})")
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
