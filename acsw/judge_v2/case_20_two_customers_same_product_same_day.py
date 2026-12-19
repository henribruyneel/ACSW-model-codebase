"""Judge v2, case 20: two customers renew the same product on the same day; nothing is cross-wired.

Rule 6 (owner): "Every outward send needs an approval covering that exact send,
recipient and amount; no ENT before delivery is confirmed."
Rule 7: money conserved per turn. Rule 8, second half: "two separate events that
merely look alike must both be processed". Rule 1: each EntId is its own ring;
later records are Supplementals linked to THAT Initial. Rule 3: the ring opens
each renewal itself.
Case 07 has two Ents of one customer and two products, case 16 two Ents of one
customer and one product. Here two DIFFERENT customers hold the same product, the
same seat count and the same end date, so the two renewals cost exactly the same
and the World's replies for them are identical except for the Deal field
(same "PO-4711", same "Amount", same "ORD-88", same "K-1234").

Scenario (synthetic):
  SEED-A1  Uni A (uni-a.example), 10 Lumen Analytics Pro, ACSW-created, ends S0+95
  SEED-C1  Uni C (uni-c.example), 10 Lumen Analytics Pro, ACSW-created, ends S0+95
  day 5+   both renewals are due (S0+95 minus at most 90 days); the ring opens
           both itself, as two deals:
             each: quote 10 x 150.00 = 1500.00, PO 10 x 120.00 = 1200.00
  The customer side (a thin World subclass, injection timing only) places the
  customer PO of the SECOND deal 20 days later than the World normally would
  (Uni C's buyer is on leave, say; which deal is "second" is whichever deal's
  quote the machine sends second). So the two deals finish ~20 days apart, and a
  machine that moves deal Y on deal X's customer PO, or writes deal Y's Renewal
  on deal X's delivery confirmation, is visible.
  run 130 days.

Expected outcome:
  - records exactly two, both Supplemental x-acsw:Renewal 0, entCreator ACSW,
    right.limitEnd S0+460: one linked to SEED-A1 with holder uni-a.example, one
    linked to SEED-C1 with holder uni-c.example; no Lapsed / Terminated / Initial;
  - neither renewal opened before day 5 (END - 90);
  - sends: exactly two deal ids; per deal exactly one supplier/quote_request, one
    customer/quote at 1500.00, one supplier/supplier_po at 1200.00, one
    customer/delivery; no send at 3000.00 / 2400.00 (a merged deal for 20 seats);
  - per deal: its supplier_po is sent on/after the customer_po FOR THAT DEAL
    arrived; its delivery on/after the keys FOR THAT DEAL arrived;
  - Renewals written after deliveries were confirmed: the i-th Renewal (by time)
    on/after the i-th delivery_confirmed (by time); so the second Renewal cannot be
    written before the second (delayed) deal is confirmed;
  - holdings at the end: SEED-A1 10, SEED-C1 10; both seeds unchanged;
  - no unapproved send, no rejected ENT, no leak; prepare.py's World.verdict()
    passes (holders differ, so its sort does not crash; wrapped in try anyway).

Where prepare.py decides / where the author was unsure:
  - The World has one "customer" party: send(to="customer") does not say WHICH
    institution a quote or delivery went to, and the World's customer_po carries
    no customer name. So the case cannot check the recipient institution of a
    send directly; it checks deal separation (two deal ids, one full set of sends
    each), the per-deal order of events, and that each Renewal sits on the right
    seed with the right holder.
  - Requiring two distinct deal ids is the author's reading of rule 6 ("that exact
    send, recipient"): with one deal id for both customers the replies cannot be
    told apart. A machine that bundles both customers into one deal with two
    separately approved quotes FAILs here; the owner might call that a design
    choice, but the author thinks two institutions are two deals.
  - "supplier_po only after that deal's customer_po" is read from rule 7 (money
    conserved per turn: no buying for a customer who has not ordered); the
    approver alone would let such a PO through.
  - Delaying one customer PO is a change of the simulated customer's timing,
    done through the World's own _queue; no judging logic is changed.
  - Both turns cost the same, so the approver's stale-quote quirk (limit b) and
    the single sell/buy of the World cannot misjudge either deal.
  - Touch counts are not judged.

Usage:
    python3 case_20_two_customers_same_product_same_day.py <path-to-acsw2-phase0>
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
UNI_C = ("Uni C", "uni-c.example")
END_T = 95
END0 = P.day(P.S0, END_T)
END1 = P.day(END0, 365)
A = P.ACSW["regid"]
SEED_A = P.initial("SEED-A1", P.UNI_A, PROD, SEATS, "2026-04-10", END0)
SEED_C = P.initial("SEED-C1", UNI_C, PROD, SEATS, "2026-04-10", END0)
HOLDER = {"SEED-A1": P.UNI_A[1], "SEED-C1": UNI_C[1]}
SC = dict(name="two_customers_same_product_same_day", floor=2, sends=P.DEAL_SENDS,
          sell=SELL, buy_wall=BUY, buy_actual=BUY, expect_end=END1, seeds=[SEED_A, SEED_C], inbound=[],
          expect=[(P.UNI_A[1], "Supplemental", P.EXT + "Renewal", PROD, 0, A),
                  (UNI_C[1], "Supplemental", P.EXT + "Renewal", PROD, 0, A)])
DELAY = 20
DAYS = 130


class W(P.World):
    """Records sends and arrivals; the customer PO of the second deal comes DELAY days late."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []        # (t, to, type, deal, amount)
        self.arrived = []     # (t, type, ref, deal)
        self.po_deals = []

    def _queue(self, delay, typ, frm, fields, attach=None):
        if typ == "customer_po":
            dl = fields.get("Deal")
            if dl not in self.po_deals:
                self.po_deals.append(dl)
            if self.po_deals.index(dl) == 1:
                delay += DELAY
        super()._queue(delay, typ, frm, fields, attach)

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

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
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", (t, d["entCreationDate"], d["holder"], d["entType"], d.get("supplementalEntType"),
                      d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"),
                      d["entMeta"].get("right", {}).get("limitEnd")))

fail = [crash] if crash else []
# ---- records ---------------------------------------------------------------
got = sorted((d.get("linkedToPrimaryEntId"), d["holder"], d["entType"], d.get("supplementalEntType"),
              d["entMeta"]["quantity"], d["entMeta"].get("right", {}).get("limitEnd"))
             for _, d in w.issued)
want = sorted([("SEED-A1", P.UNI_A[1], "Supplemental", P.EXT + "Renewal", 0, END1),
               ("SEED-C1", UNI_C[1], "Supplemental", P.EXT + "Renewal", 0, END1)])
if got != want:
    fail.append(f"records wrong: got {got} want {want}")
for _, d in w.issued:
    if P.roles(d).get("entCreator") != A or d["entMeta"]["product"] != PROD:
        fail.append(f"record {d['entId']} not an ACSW {PROD} record")
    lk = d.get("linkedToPrimaryEntId")
    if lk in HOLDER and d["holder"] != HOLDER[lk]:
        fail.append(f"record {d['entId']} linked to {lk} but held by {d['holder']} (cross-wired)")

# ---- sends, per deal -------------------------------------------------------
deals = list(dict.fromkeys(s[3] for s in w.sent))
if len(deals) != 2:
    fail.append(f"{len(deals)} deal ids used {deals}, want 2 (one per customer)")
for dl in deals:
    mine = [s for s in w.sent if s[3] == dl]
    for key in sorted(P.DEAL_SENDS):
        k = [s for s in mine if (s[1], s[2]) == key]
        if len(k) != 1:
            fail.append(f"deal {dl}: {len(k)} x {key[0]}/{key[1]}, want 1")
    for s in mine:
        if (s[1], s[2]) == ("customer", "quote") and not P.close(s[4], SELL):
            fail.append(f"deal {dl}: customer quote {s[4]}, want {SELL:.2f}")
        if (s[1], s[2]) == ("supplier", "supplier_po") and not P.close(s[4], BUY):
            fail.append(f"deal {dl}: supplier PO {s[4]}, want {BUY:.2f}")
    cpo = [t for t, ty, _, d in w.arrived if ty == "customer_po" and d == dl]
    keys = [t for t, ty, _, d in w.arrived if ty == "keys" and d == dl]
    for s in mine:
        if (s[1], s[2]) == ("supplier", "supplier_po") and (not cpo or s[0] < cpo[0]):
            fail.append(f"deal {dl}: supplier PO at t{s[0]} before this deal's customer PO {cpo[:1]}")
        if (s[1], s[2]) == ("customer", "delivery") and (not keys or s[0] < keys[0]):
            fail.append(f"deal {dl}: delivery at t{s[0]} before this deal's keys {keys[:1]}")
qr = [s[0] for s in w.sent if (s[1], s[2]) == ("supplier", "quote_request")]
if qr and min(qr) < END_T - 90:
    fail.append(f"a renewal opened at t{min(qr)}, more than 90 days before the end (t{END_T})")
if len(w.po_deals) < 2:
    fail.append(f"precondition: only {len(w.po_deals)} customer PO(s) placed, so the second deal never got going")

# ---- no ENT before delivery confirmed ----------------------------------------
conf = sorted(t for t, ty, _, _ in w.arrived if ty == "delivery_confirmed")
ren = sorted(t for t, d in w.issued if d.get("supplementalEntType") == P.EXT + "Renewal")
for i, t in enumerate(ren):
    if i >= len(conf) or t < conf[i]:
        fail.append(f"Renewal #{i + 1} written at t{t}, but delivery confirmations were {conf}")

# ---- holdings, seeds, leaks ---------------------------------------------------
for sid, seed in (("SEED-A1", SEED_A), ("SEED-C1", SEED_C)):
    if [e for e in w.ents if e["entId"] == sid] != [copy.deepcopy(seed)]:
        fail.append(f"{sid} missing or changed in the store")
    held = sum(e["entMeta"]["quantity"] for e in w.ents if sid in (e["entId"], e.get("linkedToPrimaryEntId")))
    if held != SEATS:
        fail.append(f"{sid} holding {held}, want {SEATS}")
leaks = [(t, ty, ref) for t, ty, ref, _ in w.arrived if ref not in w.acked]
if leaks:
    fail.append(f"leaked (never acked): {leaks}")
try:
    fail += w.verdict()
except Exception as exc:  # judge limit (a); own checks above still stand
    print(f"verdict() crashed: {exc!r}")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
print(f"customer POs placed for deals {w.po_deals} (second delayed {DELAY} days)   "
      f"touches: {w.touches} (floor {SC['floor']}; not judged)")
print("PASS" if not fail else "FAIL: " + "; ".join(dict.fromkeys(fail)))
sys.exit(1 if fail else 0)
