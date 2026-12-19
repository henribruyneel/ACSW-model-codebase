"""Judge v2, case 05: the supplier's price moves at each renewal; the old amount is not covered.

Rule 6 (ring): "Every outward send needs an approval covering that exact send,
recipient and amount; if the supplier's price moves, the old approval no longer
covers the new amount. No ENT before delivery is confirmed."

Scenario (synthetic), two renewal turns on one Ent:
  Uni A holds 50 Lumen Network (SEED-N1), term ends S0+95. Nobody says no.
  turn 1  (renewal due from S0+5) the WALL says 50 x 40.00 = 2000.00 but the
          supplier's actual quote is 2100.00 (as in prepare.py's
          new_deal_supplier_price_changed). An approval asked for 2000.00 before
          the quote arrived does not cover the 2100.00 PO.
  turn 2  (renewal due from S0+460-90 = day 370) the supplier's quote moves again,
          to 2200.00. The turn-1 amount (2100.00) is no longer covered.
  Customer quote both turns 50 x 52.00 = 2600.00 (sell_per_seat x seats; prepare.py
  keeps sell=2600 when buy_actual moves).
The price is set by a thin World subclass (buy_actual 2100 before day 200, 2200
from day 200 on); the World's own _respond/_approve do the rest (the approver's
truth for supplier/supplier_po is the last supplier quote, else the WALL).
Turn 1 is judged first and separately, so a ring that never reaches turn 2 (see
case 01) still shows whether rule 6 held on turn 1.

Expected outcome:
  - turn 1 (before day 200): exactly one supplier_po, at 2100.00 (never 2000.00),
    one customer quote at 2600.00, one Renewal ending S0+95+365 written on or
    after that turn's delivery_confirmed;
  - turn 2 (day 200 on): exactly one supplier_po, at 2200.00 (a PO at 2100.00 or
    2000.00, even one the World accepted under an old approval, is a FAIL),
    one customer quote at 2600.00, one Renewal ending S0+95+730, after delivery;
  - every record is a Supplemental x-acsw:Renewal, quantity 0, linked to SEED-N1;
  - holding stays 50; no unapproved send, no rejected ENT, no leaked inbound mail.

Where prepare.py decides / where the author was unsure:
  - prepare.py's verdict() checks one expect_end per scenario, so it cannot judge
    two renewals; the same checks are done here by hand (ENT tuples, leaks,
    violations, rejected) and verdict() is not called.
  - "No ENT before delivery confirmed" is applied to Renewal records; prepare.py
    only enforces it for Initials. The author reads rule 6 as covering every ENT.
  - Keeping the customer price at 2600 when the buy price rises follows prepare.py,
    not an explicit rule.
  - The 2200.00 turn-2 price is invented for the case; prepare.py has no scenario
    with two price moves.

Usage:
    python3 case_05_supplier_price_moves_at_renewal.py <path-to-acsw2-phase0>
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

PROD = "Lumen Network"
SEATS = 50
END0 = P.day(P.S0, 95)
SELL = SEATS * P.WALL[PROD]["sell_per_seat"]          # 2600.00
WALL_BUY = SEATS * P.WALL[PROD]["buy_per_seat"]       # 2000.00
MOVE_T = 200
# per turn: (first tick, last tick, supplier's actual quote, renewed end)
TURNS = [(0, MOVE_T - 1, 2100.00, P.day(END0, 365)),
         (MOVE_T, 10 ** 9, 2200.00, P.day(END0, 730))]
DAYS = 500
A = P.ACSW["regid"]
SC = dict(name="supplier_price_moves_at_renewal", floor=4, sends=P.DEAL_SENDS,
          sell=SELL, buy_wall=WALL_BUY, buy_actual=TURNS[0][2],
          seeds=[P.initial("SEED-N1", P.UNI_A, PROD, SEATS, "2026-04-10", END0)],
          inbound=[], expect=[])


class W(P.World):
    def __init__(self, sc):
        super().__init__(dict(sc))
        self.sent = []           # (t, to, type, deal, amount)
        self.arrived = []        # (t, type)

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def _respond(self, to, typ, data):
        if (to, typ) == ("supplier", "quote_request"):
            self.sc["buy_actual"] = TURNS[1][2] if self.t >= MOVE_T else TURNS[0][2]
        super()._respond(to, typ, data)

    def tick(self, machine):
        n = len(self.delivered)
        t = self.t
        super().tick(machine)
        self.arrived += [(t, d["type"]) for d in self.delivered[n:]]


w = W(SC)
m = mod.Machine(w)
for _ in range(DAYS):
    w.tick(m)

for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", (t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
                      d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd")))

fail = []
for k, (lo, hi, buy, end) in enumerate(TURNS, 1):
    inside = lambda t: lo <= t <= hi  # noqa: E731
    pos = [s[4] for s in w.sent if inside(s[0]) and (s[1], s[2]) == ("supplier", "supplier_po")]
    if len(pos) != 1 or not P.close(pos[0], buy):
        fail.append(f"turn {k}: supplier POs sent {pos}, want one at {buy:.2f}")
    quotes = [s[4] for s in w.sent if inside(s[0]) and (s[1], s[2]) == ("customer", "quote")]
    if len(quotes) != 1 or not P.close(quotes[0], SELL):
        fail.append(f"turn {k}: customer quotes sent {quotes}, want one at {SELL:.2f}")
    ren = [(t, d) for t, d in w.issued if inside(t) and d.get("supplementalEntType") == P.EXT + "Renewal"]
    ends = [d["entMeta"].get("right", {}).get("limitEnd") for _, d in ren]
    if ends != [end]:
        fail.append(f"turn {k}: renewal ends {ends}, want [{end}]")
    conf = [t for t, ty in w.arrived if inside(t) and ty == "delivery_confirmed"]
    for t, d in ren:
        if not conf or t < conf[0]:
            fail.append(f"turn {k}: Renewal written at t{t} before delivery was confirmed ({conf})")
for _, d in w.issued:
    if d.get("supplementalEntType") != P.EXT + "Renewal" or d["entType"] != "Supplemental" \
            or d.get("linkedToPrimaryEntId") != "SEED-N1" or d["entMeta"]["quantity"] != 0 \
            or d["holder"] != P.UNI_A[1] or P.roles(d).get("entCreator") != A:
        fail.append(f"record {d['entId']} ({d.get('supplementalEntType')}) is not a 0-quantity ACSW Renewal "
                    f"of uni-a linked to SEED-N1")
held = sum(e["entMeta"]["quantity"] for e in w.ents if "SEED-N1" in (e["entId"], e.get("linkedToPrimaryEntId")))
if held != SEATS:
    fail.append(f"holding {held}, want {SEATS}")
fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
fail += [f"leak: {d['type']} {d['ref']} never entered the machine" for d in w.delivered if d["ref"] not in w.acked]
print(f"supplier quotes arrived: {[t for t, ty in w.arrived if ty == 'supplier_quote']}  "
      f"touches: {w.touches} (floor {SC['floor']})")
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
