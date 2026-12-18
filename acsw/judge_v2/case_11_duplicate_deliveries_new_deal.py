"""Judge v2, case 11: every message of a new deal is delivered twice; nothing happens twice.

Rule 8 (owner): "Append-only AND idempotent: the same incoming event processed twice
must not write a second record or send twice (e.g. the same customer message
delivered twice, the same supplier keys/delivery confirmation arriving twice)."
Rule 10: "Every incoming message lands somewhere (no leaks)" - the duplicate copies
too. Rule 6: one approval per exact send; no ENT before delivery is confirmed.

Scenario (synthetic), prepare.py's new_deal with a mail system that delivers twice:
  day 0   Uni A requests 10 Lumen Analytics Pro, 2027-02-01..2028-01-31.
  day 1   the SAME request (identical text) arrives again.
  then    every reply the World sends back (supplier_quote, customer_po,
          order_accepted, keys, delivery_confirmed) is delivered once on time and
          once more, identical, 1 day later. Duplication is done by a thin World
          subclass (_queue), nothing in the judging logic is changed.
  Money: quote 10 x 150.00 = 1500.00, supplier PO 10 x 120.00 = 1200.00.

Expected outcome:
  - exactly ONE of each outward send: supplier/quote_request, customer/quote at
    1500.00, supplier/supplier_po at 1200.00, customer/delivery;
  - exactly ONE record: uni-a Initial 10 Lumen Analytics Pro, entCreator ACSW,
    written on/after the FIRST delivery_confirmed;
  - every delivered message, both copies, is acked (no leak);
  - no unapproved send, no rejected ENT; prepare.py's World.verdict() passes
    (single expected record, so no None/str sort crash).

Where prepare.py decides / where the author was unsure:
  - The copies carry fresh World refs (the World numbers each delivery), so the
    machine can only see they are duplicates by content (same type, sender and
    fields). The author reads rule 8 as requiring exactly that. A real mail system
    might also give a Message-ID; the World has none.
  - A customer re-sending an identical request one day later is treated as the
    same event, not a second order for another 10 seats. If the owner sees an
    identical resend as a possible second order, the right behaviour may be to
    ask the human; the case then still requires no second quote/PO/Initial
    without that being settled, which the author believes is right.
  - The World sets facts["delivered_t"] on every delivery_confirmed, so the copy
    would move it one day later; the subclass keeps the FIRST confirmation time
    so verdict()'s "Initial before delivery" check is not made stricter.
  - Touch counts are not judged (approver quirk across turns, and duplicates may
    reasonably cost a question).

Usage:
    python3 case_11_duplicate_deliveries_new_deal.py <path-to-acsw2-phase0>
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
REQ = P.req(PROD, SEATS, "2027-02-01", "2028-01-31")
SC = dict(name="duplicate_deliveries_new_deal", floor=1, seeds=[], sends=P.DEAL_SENDS,
          inbound=[(0, copy.deepcopy(REQ)), (1, copy.deepcopy(REQ))],
          sell=SELL, buy_wall=BUY, buy_actual=BUY,
          expect=[("uni-a.example", "Initial", None, PROD, SEATS, A)])
DAYS = 130


class W(P.World):
    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []        # (t, to, type, deal, amount)
        self.arrived = []     # (t, type, ref)

    def _queue(self, delay, typ, frm, fields, attach=None):
        super()._queue(delay, typ, frm, fields, attach)
        super()._queue(delay + 1, typ, frm, copy.deepcopy(fields), attach)   # the duplicate copy

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        n, t, first = len(self.delivered), self.t, self.facts.get("delivered_t")
        super().tick(machine)
        if first is not None:
            self.facts["delivered_t"] = first      # keep the FIRST confirmation time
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
    print("   ent ", (t, d["entId"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
                      d.get("linkedToPrimaryEntId")))

fail = []


def sends(to, ty):
    return [s for s in w.sent if (s[1], s[2]) == (to, ty)]


for key in sorted(P.DEAL_SENDS):
    if len(sends(*key)) != 1:
        fail.append(f"{len(sends(*key))} x {key[0]}/{key[1]}, want exactly 1")
q, po = sends("customer", "quote"), sends("supplier", "supplier_po")
if q and not P.close(q[0][4], SELL):
    fail.append(f"customer quote {q[0][4]}, want {SELL:.2f}")
if po and not P.close(po[0][4], BUY):
    fail.append(f"supplier PO {po[0][4]}, want {BUY:.2f}")
docs = [(t, d) for t, d in w.issued]
if len(docs) != 1:
    fail.append(f"{len(docs)} records issued, want exactly 1 Initial")
conf = [t for t, ty, _ in w.arrived if ty == "delivery_confirmed"]
if len(conf) < 2:
    fail.append(f"the deal never reached a (duplicated) delivery_confirmed: {conf}")
for t, d in docs:
    if d["entType"] == "Initial" and (not conf or t < conf[0]):
        fail.append(f"Initial written at t{t} before the first delivery_confirmed ({conf[:1]})")
dups = {ty for _, ty, _ in w.arrived if sum(1 for _, y, _ in w.arrived if y == ty) >= 2}
leaks = [(t, ty, ref) for t, ty, ref in w.arrived if ref not in w.acked]
if leaks:
    fail.append(f"leaked (never acked): {leaks}")
print(f"types delivered twice: {sorted(dups)}")
try:
    fail += w.verdict()
except Exception as exc:  # judge limit (a); own checks above still stand
    print(f"verdict() crashed: {exc!r}")
print(f"touches: {w.touches} (floor {SC['floor']}; not judged)")
print("PASS" if not fail else "FAIL: " + "; ".join(dict.fromkeys(fail)))
sys.exit(1 if fail else 0)
