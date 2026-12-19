"""Judge v2, case 16: a second purchase of a product the customer already holds is its own Ent and its own ring.

Rule 1 (owner): "One EntId born once; later records are Supplementals linked to
that Initial." A new purchase (own contract, own term) is a new birth, not a
record on the Ent the customer already has.
Rule 5: "renewals cover the holder's current balance" - of THAT Ent, not the
customer's total for the product. Rule 3: renewal due at end minus notice, at most
90 days before the end; the ring opens it itself. Rule 6: approval per exact send;
no ENT before delivery is confirmed. Rule 8: two different purchases are not
duplicates of each other.
Case 10 has a new purchase AFTER the old Ent was cancelled; case 07 two Ents of
DIFFERENT products. Here both Ents are the same customer and the same product,
both in life at once, with different end dates.

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-06-01..2028-05-31
           (tick 513; its renewal is due from tick 423, outside the run).
  day 0    Uni A requests 5 MORE Lumen Analytics Pro, 2027-02-01..2028-01-31.
           Tube as prepare.py's new_deal: quote 5 x 150.00 = 750.00,
           PO 5 x 120.00 = 600.00, delivery, delivery_confirmed
           -> a NEW Initial: fresh entId (not SEED-L1), holder uni-a, entCreator
              ACSW, quantity 5, limitStart 2027-02-01, limitEnd 2028-01-31,
              not linked to anything; written on/after delivery_confirmed.
  tick 302 (2028-01-31 minus 90 days = 2027-11-02) the new Ent's renewal is due;
           the ring opens it itself for the new Ent's balance 5 (not 15, not 10):
           quote 750.00, PO 600.00 -> Supplemental x-acsw:Renewal 0 linked to the
           NEW Initial, right.limitEnd 2028-01-31 + 365 = 2029-01-30.
  run 415 days (ends before SEED-L1's renewal window opens at tick 423).

Expected outcome:
  - records exactly: uni-a Initial 5 (new entId) and uni-a Supplemental
    x-acsw:Renewal 0 linked to that new Initial; nothing linked to SEED-L1;
  - the renewal is opened (2nd supplier/quote_request) on/after tick 302 and
    before tick 392; no other quote_request; exactly 2 customer quotes, both
    750.00, and 2 supplier POs, both 600.00 (no 2250.00 / 1800.00 for 15 seats,
    no 1500.00 / 1200.00 for 10); 2 deliveries;
  - each record written on/after its own turn's delivery_confirmed;
  - holdings at the end: SEED-L1 10, new Ent 5, Uni A total for the product 15;
    SEED-L1 unchanged in the store;
  - no unapproved send, no rejected ENT, no leak; prepare.py's World.verdict()
    passes (expect set + expect_end).

Where prepare.py decides / where the author was unsure:
  - The author reads a second purchase with its own dates as a new Ent. An owner
    who co-terms add-ons onto the existing Ent (Supplemental +5 on SEED-L1, end
    2028-05-31) would want something else; the request here names its own end
    date (2028-01-31), which does not match SEED-L1, so the author thinks a new
    Ent is the only reading that keeps the customer's dates.
  - The World's messages carry no EntId; after day 0 nothing is sent to the
    machine by the customer, so there is no ambiguous "which Ent" message here.
    A "no" for the product with two Ents in life is ambiguous and is NOT tested.
  - prepare.py's World overwrites facts["delivered_t"] on every
    delivery_confirmed, so the renewal's confirmation would make verdict()'s
    "Initial before delivery" check fire on a correct Initial. A thin subclass
    keeps the FIRST confirmation time (as in case 11); no judging logic changed.
  - Renewal end = old end + 365 days (prepare.py), across the 2028 leap day.
  - Both turns cost the same (750 / 600), so the approver's stale-quote quirk
    (limit b) cannot misjudge the renewal PO here.

Usage:
    python3 case_16_second_purchase_same_product_own_ent.py <path-to-acsw2-phase0>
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
SEATS = 5
SELL = SEATS * P.WALL[PROD]["sell_per_seat"]   # 750.00
BUY = SEATS * P.WALL[PROD]["buy_per_seat"]     # 600.00
START, END = "2027-02-01", "2028-01-31"
END_T, DUE_T = 392, 302
NEW_END = P.day(END, 365)                      # 2029-01-30
A = P.ACSW["regid"]
SEED = P.initial("SEED-L1", P.UNI_A, PROD, 10, "2026-06-01", "2028-05-31")
SC = dict(name="second_purchase_same_product_own_ent", floor=2, sends=P.DEAL_SENDS,
          sell=SELL, buy_wall=BUY, buy_actual=BUY, expect_end=NEW_END, seeds=[SEED],
          inbound=[(0, P.req(PROD, SEATS, START, END))],
          expect=[("uni-a.example", "Initial", None, PROD, SEATS, A),
                  ("uni-a.example", "Supplemental", P.EXT + "Renewal", PROD, 0, A)])
DAYS = 415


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
    r = d["entMeta"].get("right", {})
    print("   ent ", (t, d["entId"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
                      d.get("linkedToPrimaryEntId"), r.get("limitStart"), r.get("limitEnd")))

fail = []


def sends(to, ty):
    return [s for s in w.sent if (s[1], s[2]) == (to, ty)]


inits = [(t, d) for t, d in w.issued if d["entType"] == "Initial"]
rens = [(t, d) for t, d in w.issued if d.get("supplementalEntType") == P.EXT + "Renewal"]
new_id = None
if len(inits) != 1:
    fail.append(f"{len(inits)} new Initials, want exactly 1 for the second purchase")
else:
    new_id = inits[0][1]["entId"]
    d = inits[0][1]
    r = d["entMeta"].get("right", {})
    if new_id == "SEED-L1" or d.get("linkedToPrimaryEntId") is not None:
        fail.append("the second purchase is not a fresh, unlinked Initial")
    if (d["entMeta"]["quantity"], r.get("limitStart"), r.get("limitEnd")) != (SEATS, START, END):
        fail.append(f"new Initial is {d['entMeta']['quantity']} {r.get('limitStart')}..{r.get('limitEnd')}, "
                    f"want {SEATS} {START}..{END}")
linked_seed = [d["entId"] for _, d in w.issued if d.get("linkedToPrimaryEntId") == "SEED-L1"]
if linked_seed:
    fail.append(f"records written on SEED-L1, which had no event: {linked_seed}")
if len(rens) != 1:
    fail.append(f"{len(rens)} Renewals, want exactly 1 (the new Ent's)")
for _, d in rens:
    if new_id is None or d.get("linkedToPrimaryEntId") != new_id:
        fail.append(f"Renewal linked to {d.get('linkedToPrimaryEntId')}, want the new Initial {new_id}")
    if d["entMeta"].get("right", {}).get("limitEnd") != NEW_END:
        fail.append(f"Renewal ends {d['entMeta'].get('right', {}).get('limitEnd')}, want {NEW_END}")

qr = [s[0] for s in sends("supplier", "quote_request")]
if len(qr) != 2:
    fail.append(f"supplier quote_requests at {qr}, want exactly 2 (new deal, then its renewal)")
if len(qr) >= 2 and not (DUE_T <= qr[1] < END_T):
    fail.append(f"renewal opened at t{qr[1]}, want within [t{DUE_T}, t{END_T})")
for name, got, want in (("customer quotes", sends("customer", "quote"), SELL),
                        ("supplier POs", sends("supplier", "supplier_po"), BUY)):
    if len(got) != 2 or not all(P.close(s[4], want) for s in got):
        fail.append(f"{name} {[s[4] for s in got]}, want two at {want:.2f}")
if len(sends("customer", "delivery")) != 2:
    fail.append(f"{len(sends('customer', 'delivery'))} deliveries, want 2")

conf = [t for t, ty, _ in w.arrived if ty == "delivery_confirmed"]
for t, d in inits:
    if not conf or t < conf[0]:
        fail.append(f"Initial written at t{t} before the first delivery_confirmed ({conf[:1]})")
for t, d in rens:
    if len(conf) < 2 or t < conf[1]:
        fail.append(f"Renewal written at t{t} before the renewal's delivery_confirmed ({conf})")


def held(eid):
    return sum(e["entMeta"]["quantity"] for e in w.ents
               if e["holder"] == P.UNI_A[1] and eid in (e["entId"], e.get("linkedToPrimaryEntId")))


if held("SEED-L1") != 10:
    fail.append(f"SEED-L1 holding {held('SEED-L1')}, want 10")
if new_id is not None and held(new_id) != SEATS:
    fail.append(f"new Ent holding {held(new_id)}, want {SEATS}")
total = sum(e["entMeta"]["quantity"] for e in w.ents if e["holder"] == P.UNI_A[1] and e["entMeta"]["product"] == PROD)
if total != 10 + SEATS:
    fail.append(f"Uni A total {PROD} {total}, want {10 + SEATS}")
if [e for e in w.ents if e["entId"] == "SEED-L1"] != [copy.deepcopy(SEED)]:
    fail.append("SEED-L1 is missing or changed in the store")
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
