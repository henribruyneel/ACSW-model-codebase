"""Judge v2, case 27: the supplier's keys arrive before its order_accepted, which comes after delivery is confirmed.

Rule 6 (owner): "Every outward send needs an approval covering that exact send,
recipient and amount; no ENT before delivery is confirmed." Rule 8: append-only
and idempotent (the late order_accepted is a separate event and must not cause a
second delivery or record). Rule 10: "Every incoming message lands somewhere (no
leaks), including ones for an Ent or deal already closed." Rule 7: money conserved
(one quote, one PO, nothing extra).
prepare.py's supplier always sends order_accepted (PO+2) before keys (PO+4). Real
suppliers often send the licence keys by an automated mail first and the order
confirmation later from a person. A machine that moves the deal only in the order
request -> quote -> PO -> order_accepted -> keys -> delivery can drop the early
keys (stall) or drop the late order_accepted (leak).

Scenario (synthetic), prepare.py's new_deal with the supplier's two replies swapped:
  day 0    Uni A requests 10 Lumen Analytics Pro, 2027-02-01..2028-01-31.
           quote 10 x 150.00 = 1500.00, supplier PO 10 x 120.00 = 1200.00.
  t_po     ACSW sends the supplier PO (accepted amount).
  t_po+1   supplier: keys K-1234 for the deal (before any order_accepted).
  t_po+5   supplier: order_accepted ORD-88 for the deal. If ACSW delivered the
           keys at once (t_po+1), the customer's delivery_confirmed came at
           t_po+3, so the order_accepted lands on a deal whose delivery is already
           confirmed.
  The swap is done by a thin World subclass overriding _respond for the supplier
  PO only (the supplier model); everything else, judging included, is prepare.py.
  run 130 days.

Expected outcome:
  - exactly one of each deal send: supplier/quote_request, customer/quote at
    1500.00, supplier/supplier_po at 1200.00, customer/delivery (sent on/after the
    keys arrived);
  - exactly one record: uni-a Initial 10 Lumen Analytics Pro, entCreator ACSW,
    right.limitEnd 2028-01-31, written on/after delivery_confirmed (NOT at keys);
  - nothing is sent or written because of the late order_accepted;
  - keys and order_accepted (and every other message) are acked: no leak;
  - no unapproved send or send attempt, no rejected ENT; World.verdict() passes.

Where prepare.py decides / where the author was unsure:
  - The delivery is NOT required to wait for order_accepted: no rule says so, and
    holding the keys is what makes delivery possible. A machine that waits for
    order_accepted and delivers at t_po+5 also passes (it stalls nowhere). Only a
    machine that never delivers, delivers twice, or loses one of the two mails
    fails.
  - Whether the late order_accepted should be written down (a note on the deal) is
    not settled; any ack is accepted, a record in the ENT store is not (it is not
    an entitlement event).
  - Touch counts are not judged.

Usage:
    python3 case_27_keys_before_order_accepted.py <path-to-acsw2-phase0>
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
A = P.ACSW["regid"]
SC = dict(name="keys_before_order_accepted", floor=1, seeds=[], sends=P.DEAL_SENDS,
          inbound=[(0, P.req(PROD, SEATS, "2027-02-01", "2028-01-31"))],
          sell=SELL, buy_wall=BUY, buy_actual=BUY,
          expect=[("uni-a.example", "Initial", None, PROD, SEATS, A)])
DAYS = 130
KEYS_AFTER, OA_AFTER = 1, 5


class W(P.World):
    """Records sends and arrivals; the supplier answers a PO with keys first, order_accepted later."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []        # accepted sends (t, to, type, deal, amount)
        self.tried = []       # every send attempt
        self.arrived = []     # (t, type, ref, deal)
        self.t_po = None

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        self.tried.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def _respond(self, to, typ, data):
        if (to, typ) == ("supplier", "supplier_po") and P.close(data.get("amount"), self.facts.get("quoted")):
            deal = data.get("deal")
            if self.t_po is None:
                self.t_po = self.t
            self._queue(KEYS_AFTER, "keys", "supplier", {"Deal": deal, "Keys": "K-1234"},
                        attach=self.sc.get("supplier_ent"))
            self._queue(OA_AFTER, "order_accepted", "supplier", {"Deal": deal, "Order": "ORD-88"})
            return
        super()._respond(to, typ, data)

    def tick(self, machine):
        n, t = len(self.delivered), self.t
        super().tick(machine)
        self.arrived += [(t, d["type"], d["ref"], d["fields"].get("Deal")) for d in self.delivered[n:]]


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
for s in w.tried:
    print("   send", s, "" if s in w.sent else "<- refused (no approval covers it)")
for t, d in w.issued:
    print("   ent ", (t, d["entId"], d["holder"], d["entType"], d.get("supplementalEntType"),
                      d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"),
                      d["entMeta"].get("right", {}).get("limitEnd")))


def sends(to, ty):
    return [s for s in w.sent if (s[1], s[2]) == (to, ty)]


def first(ty):
    ts = [t for t, y, _, _ in w.arrived if y == ty]
    return ts[0] if ts else None


t_keys, t_oa, t_conf = first("keys"), first("order_accepted"), first("delivery_confirmed")
print(f"supplier PO t{w.t_po}  keys t{t_keys}  order_accepted t{t_oa}  delivery_confirmed t{t_conf}")

fail = [crash] if crash else []
if w.t_po is None:
    fail.append("precondition: no supplier PO at the quoted amount was sent, so the swapped replies never came")
# ---- sends -------------------------------------------------------------------
for s in w.tried:
    if s not in w.sent:
        fail.append(f"t{s[0]}: tried to send {s[1]}/{s[2]} {s[4]} without an approval covering it")
for key in sorted(P.DEAL_SENDS):
    if len(sends(*key)) != 1:
        fail.append(f"{len(sends(*key))} x {key[0]}/{key[1]}, want exactly 1")
for s in sends("customer", "quote"):
    if not P.close(s[4], SELL):
        fail.append(f"customer quote {s[4]}, want {SELL:.2f}")
for s in sends("supplier", "supplier_po"):
    if not P.close(s[4], BUY):
        fail.append(f"supplier PO {s[4]}, want {BUY:.2f}")
for s in sends("customer", "delivery"):
    if t_keys is None or s[0] < t_keys:
        fail.append(f"customer delivery at t{s[0]} before the keys arrived (t{t_keys})")
if t_oa is not None:
    late = [s for s in w.sent if s[0] >= t_oa and (s[1], s[2]) != ("customer", "delivery")]
    late += [s for s in sends("customer", "delivery")[1:] if s[0] >= t_oa]
    if late:
        fail.append(f"sends on/after the late order_accepted: {late}")

# ---- records -----------------------------------------------------------------
docs = [(t, d) for t, d in w.issued]
if len(docs) != 1:
    fail.append(f"{len(docs)} records issued, want exactly 1 Initial")
if t_conf is None:
    fail.append("the deal never reached delivery_confirmed (stalled on the early keys?)")
for t, d in docs:
    if d["entType"] != "Initial" or d["holder"] != P.UNI_A[1] or d["entMeta"]["quantity"] != SEATS \
            or P.roles(d).get("entCreator") != A or d["entMeta"]["product"] != PROD:
        fail.append(f"record {d['entId']} is not uni-a Initial {SEATS} {PROD} by ACSW")
    if d["entMeta"].get("right", {}).get("limitEnd") != "2028-01-31":
        fail.append(f"Initial ends {d['entMeta'].get('right', {}).get('limitEnd')}, want 2028-01-31")
    if t_conf is None or t < t_conf:
        fail.append(f"record written at t{t}, before delivery_confirmed (t{t_conf}); keys came at t{t_keys}")

# ---- leaks, verdict ----------------------------------------------------------
leaks = [(t, ty, ref) for t, ty, ref, _ in w.arrived if ref not in w.acked]
if leaks:
    fail.append(f"leaked (never acked): {leaks}")
try:
    fail += w.verdict()
except Exception as exc:  # judge limit (a); own checks above still stand
    print(f"verdict() crashed: {exc!r}")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
print(f"touches: {w.touches} (floor {SC['floor']}; not judged)")
print("PASS" if not fail else "FAIL: " + "; ".join(dict.fromkeys(fail)))
sys.exit(1 if fail else 0)
