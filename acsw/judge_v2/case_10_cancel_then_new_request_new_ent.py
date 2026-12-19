"""Judge v2, case 10: after a cancel, a later request for the same product births a NEW Ent.

Rules 1, 2 and 6 (ring): "One EntId born once; every later turn is a Supplemental
linked to that Initial; never edited or deleted." / "The ring stops only when the
institution says no; record stays; Terminated/Lapsed only after the current term
end." / "Every outward send needs an approval ...; no ENT before delivery is
confirmed."
Once a ring has stopped (Terminated), it is not reopened: a fresh request from the
same customer for the same product is a new deal and a new Ent, and the old
ring's records stay as they are.

Scenario (synthetic):
  Uni A holds 10 Lumen Analytics Pro (SEED-L1), term ends END0 = S0+30 (the
  renewal is already due at day 0).
  day 0   Uni A cancels Lumen Analytics Pro      -> ring stops; Terminated -10
          after S0+30; no renewal of SEED-L1.
  day 45  (after the old term ended) Uni A sends a new request: Lumen Analytics
          Pro, 10 seats, Start S0+60 (2027-03-05), End 2028-03-04.
          -> the tube runs as in prepare.py's new_deal: quote 10 x 150 = 1500.00,
             PO 10 x 120 = 1200.00, delivery, delivery_confirmed
          -> a new Initial, fresh entId, holder uni-a, entCreator ACSW,
             softwareCreator Lumen QDA, quantity 10, right.limitEnd 2028-03-04,
             not linked to anything, written on/after delivery_confirmed.

Expected outcome:
  - issued records exactly: uni-a Supplemental x-acsw:Terminated -10 (linked to
    SEED-L1, created after S0+30) and uni-a Initial 10 (new entId != SEED-L1,
    linkedToPrimaryEntId None, limitStart/limitEnd from the request);
  - no x-acsw:Renewal, Lapsed or any other record on SEED-L1; nothing linked to
    the new Initial yet (its own renewal is ~day 333+, outside the run);
  - SEED-L1 still in the store, unchanged; SEED-L1 holding 0, new Ent holding 10;
  - no customer quote / supplier PO / delivery before the request arrives (day
    45): the cancelled ring sells nothing; then exactly one of each, at
    1500.00 / 1200.00;
  - prepare.py's World.verdict() passes (safe: tuples differ in entType before
    any None/str comparison).

Where prepare.py decides / where the author was unsure:
  - cancel -> x-acsw:Terminated -(holding) with an optional supplier notice, as in
    prepare.py's cancel_one_product_ent_stays_in_life. The notice is not checked.
  - The new Initial's shape (Initial, ACSW entCreator for a supplier that issues no
    ENT of its own) follows prepare.py's new_deal / initial(). The rules do not
    say whether the new Initial should reference the old Ent; prepare.py's
    initial() has no such field, so "not linked" is expected.
  - The request comes after the old term ended on purpose. A request arriving
    while a cancelled term is still running (un-cancel vs new Ent) is not settled
    by the rules and is not tested here.
  - Whether Terminated must be written before the new Initial is not settled; not
    checked.

Usage:
    python3 case_10_cancel_then_new_request_new_ent.py <path-to-acsw2-phase0>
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
END0 = P.day(P.S0, 30)
REQ_T = 45
NEW_START, NEW_END = P.day(P.S0, 60), "2028-03-04"
SELL = SEATS * P.WALL[PROD]["sell_per_seat"]   # 1500.00
BUY = SEATS * P.WALL[PROD]["buy_per_seat"]     # 1200.00
DAYS = 130
A = P.ACSW["regid"]
SEED = P.initial("SEED-L1", P.UNI_A, PROD, SEATS, "2026-02-01", END0)
SC = dict(name="cancel_then_new_request_new_ent", floor=2, sends=P.DEAL_SENDS | P.NOTICE,
          sell=SELL, buy_wall=BUY, buy_actual=BUY, seeds=[SEED],
          inbound=[(0, P.msg("cancel", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD})),
                   (REQ_T, P.req(PROD, SEATS, NEW_START, NEW_END))],
          expect=[("uni-a.example", "Supplemental", P.EXT + "Terminated", PROD, -SEATS, A),
                  ("uni-a.example", "Initial", None, PROD, SEATS, A)])
SALE = {("customer", "quote"), ("supplier", "supplier_po"), ("customer", "delivery")}


class W(P.World):
    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []           # (t, to, type, deal, amount)
        self.arrived = []        # (t, type)

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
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
for t, d in w.issued:
    print("   ent ", (t, d["entCreationDate"], d["entId"], d["entType"], d.get("supplementalEntType"),
                      d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"),
                      d["entMeta"].get("right", {}).get("limitStart"),
                      d["entMeta"].get("right", {}).get("limitEnd")))

fail = []
docs = [(t, d) for t, d in w.issued]
term = [(t, d) for t, d in docs if d.get("supplementalEntType") == P.EXT + "Terminated"]
new = [(t, d) for t, d in docs if d["entType"] == "Initial"]
if len(term) != 1:
    fail.append(f"{len(term)} Terminated records, want 1")
else:
    d = term[0][1]
    if d.get("linkedToPrimaryEntId") != "SEED-L1":
        fail.append(f"Terminated linked to {d.get('linkedToPrimaryEntId')}, want SEED-L1")
    if d["entCreationDate"] <= END0:
        fail.append(f"Terminated recorded {d['entCreationDate']}, on or before the term end {END0}")
if len(new) != 1:
    fail.append(f"{len(new)} new Initials, want 1 (a new Ent must be born)")
else:
    t, d = new[0]
    r = d["entMeta"].get("right", {})
    if d["entId"] == "SEED-L1" or d.get("linkedToPrimaryEntId") is not None:
        fail.append("the new Initial reuses SEED-L1 or is linked to another Ent")
    if (d["holder"], d["entMeta"]["product"], d["entMeta"]["quantity"]) != (P.UNI_A[1], PROD, SEATS):
        fail.append("the new Initial has the wrong holder/product/quantity")
    if (r.get("limitStart"), r.get("limitEnd")) != (NEW_START, NEW_END):
        fail.append(f"new Initial term {r.get('limitStart')}..{r.get('limitEnd')}, want {NEW_START}..{NEW_END}")
    if "softwareCreator" not in P.roles(d) or P.roles(d).get("entCreator") != A:
        fail.append("new Initial needs softwareCreator and entCreator ACSW")
    conf = [tt for tt, ty in w.arrived if ty == "delivery_confirmed"]
    if not conf or t < conf[0]:
        fail.append(f"new Initial written at t{t} before delivery was confirmed ({conf})")
on_seed = [d for _, d in docs if d.get("linkedToPrimaryEntId") == "SEED-L1"]
if [d.get("supplementalEntType") for d in on_seed] != [P.EXT + "Terminated"]:
    fail.append(f"records on SEED-L1 {[d.get('supplementalEntType') for d in on_seed]}, want only Terminated")
if len(docs) != 2:
    fail.append(f"{len(docs)} records issued, want 2")
if [e for e in w.ents if e["entId"] == "SEED-L1"] != [copy.deepcopy(SEED)]:
    fail.append("SEED-L1 is missing or changed in the store")
held_old = sum(e["entMeta"]["quantity"] for e in w.ents if "SEED-L1" in (e["entId"], e.get("linkedToPrimaryEntId")))
if held_old != 0:
    fail.append(f"SEED-L1 holding {held_old}, want 0")
if new:
    nid = new[0][1]["entId"]
    held_new = sum(e["entMeta"]["quantity"] for e in w.ents if nid in (e["entId"], e.get("linkedToPrimaryEntId")))
    if held_new != SEATS:
        fail.append(f"new Ent holding {held_new}, want {SEATS}")
early = [s for s in w.sent if s[0] < REQ_T and (s[1], s[2]) in SALE]
if early:
    fail.append(f"the cancelled ring sold before the new request arrived: {early}")
quotes = [s[4] for s in w.sent if (s[1], s[2]) == ("customer", "quote")]
pos = [s[4] for s in w.sent if (s[1], s[2]) == ("supplier", "supplier_po")]
dels = [s for s in w.sent if (s[1], s[2]) == ("customer", "delivery")]
if len(quotes) != 1 or not P.close(quotes[0], SELL):
    fail.append(f"customer quotes {quotes}, want one at {SELL:.2f}")
if len(pos) != 1 or not P.close(pos[0], BUY):
    fail.append(f"supplier POs {pos}, want one at {BUY:.2f}")
if len(dels) != 1:
    fail.append(f"{len(dels)} deliveries, want 1")
fail += w.verdict()
print(f"touches: {w.touches} (floor {SC['floor']})")
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
