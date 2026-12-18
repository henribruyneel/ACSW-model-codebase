"""Judge v2, case 09: three renewal turns on one Ent; the holding shrinks between turns.

Rules 5, 7 and 1 (ring): "Holding = sum of records; renewals cover the holder's
current balance." / "Money conserved per turn: customer quote = sell_per_seat x
seats renewed; supplier PO = the supplier's actual quote for that turn." / "One
EntId born once; every later turn is a Supplemental linked to that Initial."
Case 03 changes the holding before turn 1. Here the holding changes AFTER a turn
has already renewed, so each later turn must re-read the balance from the
records instead of reusing the previous turn's quantity or money.

Scenario (synthetic), one Ent, three turns, nobody says no:
  Uni A holds 100 Fabrikam Server 2014 (SEED-AAA, supplier-created), END0 = S0+95.
  turn 1  (due from day 5)   balance 100: quote 100 x 95 = 9500.00, PO 100 x 80 = 8000.00
                             -> Renewal 0, limitEnd END1 = S0+460
  day 200 Uni A transfers 30 to Subsidiary B  -> Uni A balance 70
  turn 2  (due from day 370) balance 70:  quote 6650.00, PO 5600.00
                             -> Renewal 0, limitEnd END2 = S0+825
  day 600 Uni A transfers 20 more to Subsidiary B -> Uni A balance 50
  turn 3  (due from day 735) balance 50:  quote 4750.00, PO 4000.00
                             -> Renewal 0, limitEnd END3 = S0+1190
The World's sell/buy for the scenario are switched at day 200 and day 600 by a
thin subclass (as in case 05); the World's own approver and customer then only
accept the right amount for the turn.

Expected outcome:
  - per turn (windows [0,200), [200,600), [600,end)): exactly one customer quote
    and one supplier PO, at that turn's amounts; exactly one Renewal with that
    turn's new end, written on/after that turn's delivery_confirmed;
  - no turn opens more than 90 days before its term end;
  - Uni A records: Supplemental(None) -30, Supplemental(None) -20, three Renewals 0;
    Sub B records: TransferReceived +30, +20; all entCreator ACSW, all linked to
    SEED-AAA; no new Initial; no Lapsed / Terminated; SEED-AAA unchanged;
  - holdings at the end: Uni A 50, Sub B 50;
  - no unapproved send, no rejected ENT, no leak. World.verdict() is NOT called
    (uni-a Supplementals with subtype None and str crash its sort); the same
    checks are done by hand.

Where prepare.py decides / where the author was unsure:
  - Transfer record shapes are copied from prepare.py's transfer_to_subsidiary.
  - Sub B now holds seats on an Ent nobody said no to. Whether its ring must also
    renew is not settled by the rules; prepare.py's World supports one sell amount
    at a time (Uni A's), so a Sub B renewal cannot pass the approver. This case
    expects no Sub B renewal and does not count touches spent trying.
  - Renewal end = old end + 365 each turn (prepare.py), including across the 2028
    leap day; the case does not use calendar-year arithmetic.
  - The supplier's actual quote equals the WALL price here; case 05 covers a moved
    supplier price.

Usage:
    python3 case_09_three_turns_balance_shrinks.py <path-to-acsw2-phase0>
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
SELL1, BUY1 = P.WALL[PROD]["sell_per_seat"], P.WALL[PROD]["buy_per_seat"]
END0 = P.day(P.S0, 95)
ENDS = [P.day(END0, 365), P.day(END0, 730), P.day(END0, 1095)]
T_ENDS = [95, 460, 825]
X1, X2 = 200, 600                      # transfer days
# per turn: (first tick, last tick, Uni A balance, renewed end, tick of the term end being renewed)
TURNS = [(0, X1 - 1, 100, ENDS[0], T_ENDS[0]),
         (X1, X2 - 1, 70, ENDS[1], T_ENDS[1]),
         (X2, 10 ** 9, 50, ENDS[2], T_ENDS[2])]
DAYS = 840
A = P.ACSW["regid"]
SEED = P.initial("SEED-AAA", P.UNI_A, PROD, 100, "2026-06-01", END0, "fabrikam")


def xfer(q):
    return P.msg("transfer", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD,
                                          "Quantity": q, "To": P.SUB_B[0], "To regid": P.SUB_B[1]})


SC = dict(name="three_turns_balance_shrinks", floor=5, sends=P.DEAL_SENDS | P.NOTICE,
          sell=100 * SELL1, buy_wall=100 * BUY1, buy_actual=100 * BUY1,
          seeds=[SEED], inbound=[(X1, xfer(30)), (X2, xfer(20))], expect=[])
WANT = sorted([("uni-a.example", "Supplemental", None, -30), ("uni-a.example", "Supplemental", None, -20),
               ("sub-b.example", "TransferReceived", None, 30), ("sub-b.example", "TransferReceived", None, 20)]
              + [("uni-a.example", "Supplemental", P.EXT + "Renewal", 0)] * 3, key=lambda x: tuple(map(str, x)))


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

    def tick(self, machine):
        for lo, hi, bal, _, _ in TURNS:
            if lo <= self.t <= hi:
                self.sc.update(sell=bal * SELL1, buy_wall=bal * BUY1, buy_actual=bal * BUY1)
        n, t = len(self.delivered), self.t
        super().tick(machine)
        self.arrived += [(t, d["type"]) for d in self.delivered[n:]]


w = W(SC)
m = mod.Machine(w)
for _ in range(DAYS):
    w.tick(m)

for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", (t, d["entCreationDate"], d["holder"], d["entType"], d.get("supplementalEntType"),
                      d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"),
                      d["entMeta"].get("right", {}).get("limitEnd")))

fail = []
for k, (lo, hi, bal, end, t_end) in enumerate(TURNS, 1):
    inside = lambda t: lo <= t <= hi  # noqa: E731
    sell, buy = bal * SELL1, bal * BUY1
    qr = [s[0] for s in w.sent if inside(s[0]) and (s[1], s[2]) == ("supplier", "quote_request")]
    if qr and qr[0] < t_end - 90:
        fail.append(f"turn {k}: opened at t{qr[0]}, more than 90 days before its end (t{t_end})")
    quotes = [s[4] for s in w.sent if inside(s[0]) and (s[1], s[2]) == ("customer", "quote")]
    if len(quotes) != 1 or not P.close(quotes[0], sell):
        fail.append(f"turn {k}: customer quotes {quotes}, want one at {sell:.2f} ({bal} seats)")
    pos = [s[4] for s in w.sent if inside(s[0]) and (s[1], s[2]) == ("supplier", "supplier_po")]
    if len(pos) != 1 or not P.close(pos[0], buy):
        fail.append(f"turn {k}: supplier POs {pos}, want one at {buy:.2f}")
    ren = [(t, d) for t, d in w.issued if inside(t) and d.get("supplementalEntType") == P.EXT + "Renewal"]
    got_ends = [d["entMeta"].get("right", {}).get("limitEnd") for _, d in ren]
    if got_ends != [end]:
        fail.append(f"turn {k}: renewal ends {got_ends}, want [{end}]")
    conf = [t for t, ty in w.arrived if inside(t) and ty == "delivery_confirmed"]
    for t, d in ren:
        if not conf or t < conf[0]:
            fail.append(f"turn {k}: Renewal written at t{t} before delivery was confirmed ({conf})")

got = sorted(((d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"])
              for _, d in w.issued), key=lambda x: tuple(map(str, x)))
if got != WANT:
    fail.append(f"records wrong: got {got} want {WANT}")
for _, d in w.issued:
    if d.get("linkedToPrimaryEntId") != "SEED-AAA" or P.roles(d).get("entCreator") != A \
            or d["entMeta"]["product"] != PROD:
        fail.append(f"record {d['entId']} not an ACSW {PROD} record linked to SEED-AAA")
if [e for e in w.ents if e["entId"] == "SEED-AAA"] != [copy.deepcopy(SEED)]:
    fail.append("SEED-AAA is missing or changed in the store")
for holder, want in ((P.UNI_A[1], 50), (P.SUB_B[1], 50)):
    held = sum(e["entMeta"]["quantity"] for e in w.ents
               if e["holder"] == holder and "SEED-AAA" in (e["entId"], e.get("linkedToPrimaryEntId")))
    if held != want:
        fail.append(f"{holder} holding {held}, want {want}")
fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
fail += [f"leak: {d['type']} {d['ref']} never entered the machine" for d in w.delivered if d["ref"] not in w.acked]
print(f"touches: {w.touches} (floor {SC['floor']})")
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
