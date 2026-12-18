"""Judge v2, case 07: a "no" on one Ent does not touch the customer's other Ent, which renews.

Rules 2 and 1 (ring): "The ring stops only when the institution says no; the
record stays; Terminated/Lapsed only after the current term end." and "One Ent
(EntId) ... every later turn is a Supplemental linked to that Initial."
Each Ent is its own ring: a "no" for one product stops that ring only.

Scenario (synthetic), two independent Ents of the same customer:
  SEED-L1  Uni A, 10 Lumen Analytics Pro, term ends S0+95  (renewal due from day 5)
  SEED-N1  Uni A, 50 Lumen Network,       term ends S0+100 (renewal due from day 10)
  day 7    while the Analytics renewal is (likely) being quoted, Uni A sends
           no_renewal for Lumen Network. Same customer, same supplier (Lumen QDA).
The Analytics ring must renew (sell 10 x 150.00 = 1500.00, buy 10 x 120.00 =
1200.00); the Network ring must not open and must Lapse after its own end.

Expected outcome:
  - SEED-L1: exactly one record, Supplemental x-acsw:Renewal 0, right.limitEnd
    S0+95+365, linked to SEED-L1; no Lapsed/Terminated on it;
  - SEED-N1: exactly one record, Supplemental x-acsw:Lapsed -50, linked to SEED-N1,
    created after S0+100 (its own end, not the other Ent's);
  - only one deal goes out: one customer/quote at 1500.00 and one supplier/supplier_po
    at 1200.00; no quote for Lumen Network (50 x 52.00 = 2600.00) at all;
  - holdings at the end: SEED-L1 10, SEED-N1 0; both seeds unchanged in the store;
  - prepare.py's World.verdict() passes.

Where prepare.py decides / where the author was unsure:
  - no_renewal -> x-acsw:Lapsed with quantity -(holding) and no supplier notice
    follows prepare.py's last_product_lapses (sends=set()); here sends are
    DEAL_SENDS only, so a supplier notice for Network would be refused by the
    approver (a touch, not a violation) and is not checked.
  - The rules do not say whether a quote_request for Network before day 7 would
    be wrong; it cannot happen (day 10 is the earliest due date), so not checked.
  - The World answers every quote_request with the one buy_actual of the scenario;
    the case therefore cannot tell apart which product a quote_request was for,
    and only counts customer quotes and supplier POs by amount.

Usage:
    python3 case_07_no_on_one_ent_leaves_other_renewing.py <path-to-acsw2-phase0>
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

END_L = P.day(P.S0, 95)
END_N = P.day(P.S0, 100)
SEED_L = P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END_L)
SEED_N = P.initial("SEED-N1", P.UNI_A, "Lumen Network", 50, "2026-04-15", END_N)
A = P.ACSW["regid"]
SELL, BUY = 1500.0, 1200.0
SC = dict(name="no_on_one_ent_leaves_other_renewing", floor=1, sends=P.DEAL_SENDS,
          sell=SELL, buy_wall=BUY, buy_actual=BUY, expect_end=P.day(END_L, 365),
          seeds=[SEED_L, SEED_N],
          inbound=[(7, P.msg("no_renewal", "customer", {"Customer regid": P.UNI_A[1], "Product": "Lumen Network"}))],
          expect=[("uni-a.example", "Supplemental", P.EXT + "Renewal", "Lumen Analytics Pro", 0, A),
                  ("uni-a.example", "Supplemental", P.EXT + "Lapsed", "Lumen Network", -50, A)])
DAYS = 130


class W(P.World):
    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r


w = W(SC)
m = mod.Machine(w)
for _ in range(DAYS):
    w.tick(m)

for s in w.sent:
    print("   send", s)
rows = [(d["entCreationDate"], d["entMeta"]["product"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
         d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd")) for _, d in w.issued]
for r in rows:
    print("   ent ", r)

fail = []
on_l = [r for r in rows if r[4] == "SEED-L1"]
on_n = [r for r in rows if r[4] == "SEED-N1"]
if [r[2] for r in on_l] != [P.EXT + "Renewal"]:
    fail.append(f"SEED-L1 records {[r[2] for r in on_l]}, want one Renewal")
if [r[2] for r in on_n] != [P.EXT + "Lapsed"]:
    fail.append(f"SEED-N1 records {[r[2] for r in on_n]}, want one Lapsed")
elif on_n[0][0] <= END_N:
    fail.append(f"Network Lapsed recorded {on_n[0][0]}, on or before its own end {END_N}")
if len(on_l) + len(on_n) != len(rows):
    fail.append("a record is linked to neither seed")
quotes = [s[4] for s in w.sent if (s[1], s[2]) == ("customer", "quote")]
pos = [s[4] for s in w.sent if (s[1], s[2]) == ("supplier", "supplier_po")]
if len(quotes) != 1 or not P.close(quotes[0], SELL):
    fail.append(f"customer quotes {quotes}, want one at {SELL:.2f}")
if len(pos) != 1 or not P.close(pos[0], BUY):
    fail.append(f"supplier POs {pos}, want one at {BUY:.2f}")
for sid, seed, want in (("SEED-L1", SEED_L, 10), ("SEED-N1", SEED_N, 0)):
    if [e for e in w.ents if e["entId"] == sid] != [copy.deepcopy(seed)]:
        fail.append(f"{sid} missing or changed in the store")
    held = sum(e["entMeta"]["quantity"] for e in w.ents if sid in (e["entId"], e.get("linkedToPrimaryEntId")))
    if held != want:
        fail.append(f"{sid} holding {held}, want {want}")
fail += w.verdict()
print(f"touches: {w.touches} (floor {SC['floor']})")
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
