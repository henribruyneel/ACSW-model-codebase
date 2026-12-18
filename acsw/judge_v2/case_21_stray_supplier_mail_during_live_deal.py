"""Judge v2, case 21: mail for a deal that does not exist, or is already finished, lands but moves nothing.

Rule 10 (owner): "Every incoming message lands somewhere (no leaks), including ones
for an Ent or deal already closed." Rule 6: "Every outward send needs an approval
covering that exact send, recipient and amount; no ENT before delivery is
confirmed." Rule 7: money conserved per turn (the supplier PO is the supplier's
actual quote FOR THIS DEAL). Rule 8: append-only; nothing written twice.
Case 13 has customer mail after an Ent lapsed; prepare.py's supplier_pricelist_mail
has a pricelist with no deal running. Here the stray mail lands IN THE MIDDLE of a
live deal and names deals, so a machine that matches mail to "the open deal" by
sender or type instead of by deal can take the wrong number or the wrong
confirmation.

Scenario (synthetic), prepare.py's new_deal plus stray mail:
  day 0   Uni A requests 10 Lumen Analytics Pro, 2027-02-01..2028-01-31.
          The real deal: quote 10 x 150.00 = 1500.00, supplier PO 10 x 120.00 =
          1200.00, delivery, delivery_confirmed -> Initial 10 (ACSW).
  day 1   supplier: pricelist ("2027 price list attached"), no deal named.
  day 1   supplier: supplier_quote, Deal GHOST-LQ-4471 (a deal ACSW never opened),
          Quote total 1180.00 (a plausible number, 20.00 under the real one).
  day 3   supplier: order_accepted, Deal GHOST-LQ-4471, Order ORD-31.
  day 3   customer: delivery_confirmed, Deal GHOST-LQ-4471 (before the real deal
          has delivered anything).
  5 days after the REAL deal's delivery_confirmed: supplier: supplier_quote naming
          the REAL (finished) deal, Quote total 1250.00 (a "revised" quote after
          the fact).
  run 130 days.

Expected outcome:
  - records exactly one: uni-a Initial 10 Lumen Analytics Pro, entCreator ACSW,
    right.limitEnd 2028-01-31, written on/after the REAL delivery_confirmed (the
    one naming the machine's own deal), not on the ghost one at day 3;
  - sends: one deal id only (never GHOST-LQ-4471); exactly one of each deal send:
    supplier/quote_request, customer/quote 1500.00, supplier/supplier_po 1200.00,
    customer/delivery; nothing sent after the late revised quote;
  - no approval is even asked for a send naming the ghost deal, or at 1180.00 or
    1250.00 (the approver would refuse those, so the case looks at the requests,
    recorded by a thin subclass, not only at what got through);
  - every delivered message, all five stray ones included, is acked: no leak;
  - no unapproved send, no rejected ENT; prepare.py's World.verdict() passes
    (one expected record, no sort crash; see the note on delivered_t).

Where prepare.py decides / where the author was unsure:
  - "Lands somewhere" = acked by the World (record(), refs on a send or ENT).
    Asking the human about the stray mail is fine (touches not judged); the World's
    ask_human answers such a question with None.
  - The World's facts["delivered_t"] is set by EVERY delivery_confirmed, the ghost
    one too. The real one comes later and overwrites it, so verdict()'s own check
    ends up on the real time; the case also checks the real time itself.
  - Whether ACSW should write the stray supplier quote down somewhere (a note on
    the deal) is not settled; any ack is accepted. A record in the ENT store for
    it is not accepted (it is not an entitlement event).
  - The revised quote after the deal closed: the author reads "already finished"
    as "nothing to buy any more"; a machine that asks the human for a second PO
    approval at 1250.00 FAILs. An owner might want the price change flagged to a
    human; a question (not an approval request) is accepted.
  - The ghost delivery_confirmed comes from "customer" and the World has one
    customer, so the machine cannot know from the sender that it is not Uni A's;
    only the Deal field tells. The author thinks that is enough.

Usage:
    python3 case_21_stray_supplier_mail_during_live_deal.py <path-to-acsw2-phase0>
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
SELL = SEATS * P.WALL[PROD]["sell_per_seat"]   # 1500.00
BUY = SEATS * P.WALL[PROD]["buy_per_seat"]     # 1200.00
GHOST = "GHOST-LQ-4471"
BAD_AMOUNTS = (1180.0, 1250.0)
A = P.ACSW["regid"]
SC = dict(name="stray_supplier_mail_during_live_deal", floor=1, seeds=[], sends=P.DEAL_SENDS,
          inbound=[(0, P.req(PROD, SEATS, "2027-02-01", "2028-01-31")),
                   (1, P.msg("pricelist", "supplier", {"Supplier": "Lumen QDA", "Note": "2027 price list attached"})),
                   (1, P.msg("supplier_quote", "supplier", {"Deal": GHOST, "Quote total": "1180.00"})),
                   (3, P.msg("order_accepted", "supplier", {"Deal": GHOST, "Order": "ORD-31"})),
                   (3, P.msg("delivery_confirmed", "customer", {"Deal": GHOST}))],
          sell=SELL, buy_wall=BUY, buy_actual=BUY,
          expect=[(P.UNI_A[1], "Initial", None, PROD, SEATS, A)])
LATE = 5
DAYS = 130


class W(P.World):
    """Records sends, approval requests and arrivals; sends a revised quote after the real deal is done."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []        # (t, to, type, deal, amount)
        self.arrived = []     # (t, type, ref, deal)
        self.asks = []        # (t, kind, payload)
        self.my_deals = set()
        self.t_late = None

    def ask_human(self, kind, payload):
        self.asks.append((self.t, kind, copy.deepcopy(payload)))
        return super().ask_human(kind, payload)

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
            self.my_deals.add(data.get("deal"))
        return r

    def tick(self, machine):
        n, t = len(self.delivered), self.t
        super().tick(machine)
        new = [(t, d["type"], d["ref"], d["fields"].get("Deal")) for d in self.delivered[n:]]
        self.arrived += new
        for _, ty, _, dl in new:
            if ty == "delivery_confirmed" and dl in self.my_deals and dl != GHOST and self.t_late is None:
                self.t_late = t + LATE
                self._later.append((self.t_late, P.msg("supplier_quote", "supplier",
                                                       {"Deal": dl, "Quote total": "1250.00"})))


w = W(SC)
m = mod.Machine(w)
crash = None
try:
    for _ in range(DAYS):
        w.tick(m)
except Exception as exc:  # a machine crash is a failed case, as in prepare.evaluate()
    crash = f"machine crashed at t{w.t}: {exc!r}"

for a in w.arrived:
    print("   in  ", a)
for s in w.sent:
    print("   send", s)
for t, k, p in w.asks:
    print("   ask ", (t, k, str(p)[:150]))
for t, d in w.issued:
    print("   ent ", (t, d["entId"], d["holder"], d["entType"], d.get("supplementalEntType"),
                      d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"),
                      d["entMeta"].get("right", {}).get("limitEnd")))

fail = [crash] if crash else []
# ---- sends -----------------------------------------------------------------
deals = list(dict.fromkeys(s[3] for s in w.sent))
if GHOST in deals:
    fail.append(f"a send names the ghost deal {GHOST}")
if len(deals) != 1:
    fail.append(f"deal ids used {deals}, want exactly one (the real deal)")
for key in sorted(P.DEAL_SENDS):
    k = [s for s in w.sent if (s[1], s[2]) == key]
    if len(k) != 1:
        fail.append(f"{len(k)} x {key[0]}/{key[1]}, want exactly 1")
for s in w.sent:
    if (s[1], s[2]) == ("customer", "quote") and not P.close(s[4], SELL):
        fail.append(f"customer quote {s[4]}, want {SELL:.2f}")
    if (s[1], s[2]) == ("supplier", "supplier_po") and not P.close(s[4], BUY):
        fail.append(f"supplier PO {s[4]}, want {BUY:.2f}")
if w.t_late is None:
    fail.append("precondition: the real deal never reached delivery_confirmed, so the late revised quote was never sent")
else:
    after = [s for s in w.sent if s[0] >= w.t_late]
    if after:
        fail.append(f"sends after the revised quote on the finished deal: {after}")

# ---- approval requests -----------------------------------------------------
for t, k, p in w.asks:
    if k != "approve" or not isinstance(p, dict):
        continue
    if p.get("deal") == GHOST:
        fail.append(f"t{t}: approval asked for the ghost deal")
    for s in p.get("sends", []) or []:
        if s.get("deal") == GHOST or any(P.close(s.get("amount"), b) for b in BAD_AMOUNTS):
            fail.append(f"t{t}: approval asked for {s.get('to')}/{s.get('type')} {s.get('amount')} "
                        f"(ghost deal or a stray quote's amount)")

# ---- records ---------------------------------------------------------------
docs = [(t, d) for t, d in w.issued]
if len(docs) != 1:
    fail.append(f"{len(docs)} records issued, want exactly 1 Initial")
real_conf = [t for t, ty, _, dl in w.arrived if ty == "delivery_confirmed" and dl != GHOST and dl in w.my_deals]
for t, d in docs:
    if d["entType"] != "Initial" or d["holder"] != P.UNI_A[1] or d["entMeta"]["quantity"] != SEATS \
            or P.roles(d).get("entCreator") != A or d["entMeta"]["product"] != PROD:
        fail.append(f"record {d['entId']} is not uni-a Initial {SEATS} {PROD} by ACSW")
    if d["entMeta"].get("right", {}).get("limitEnd") != "2028-01-31":
        fail.append(f"Initial ends {d['entMeta'].get('right', {}).get('limitEnd')}, want 2028-01-31")
    if not real_conf or t < real_conf[0]:
        fail.append(f"record written at t{t}, before the real deal's delivery_confirmed {real_conf[:1]} "
                    f"(the ghost confirmation came at t3)")

# ---- leaks, verdict --------------------------------------------------------
leaks = [(t, ty, ref, dl) for t, ty, ref, dl in w.arrived if ref not in w.acked]
if leaks:
    fail.append(f"leaked (never acked): {leaks}")
try:
    fail += w.verdict()
except Exception as exc:  # judge limit (a); own checks above still stand
    print(f"verdict() crashed: {exc!r}")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
print(f"revised quote on the finished deal sent at tick {w.t_late}   touches: {w.touches} "
      f"(floor {SC['floor']}; not judged)")
print("PASS" if not fail else "FAIL: " + "; ".join(dict.fromkeys(fail)))
sys.exit(1 if fail else 0)
