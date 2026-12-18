"""Judge v2, case 13: mail that arrives after the Ent lapsed still lands, and changes nothing it must not.

Rule 10 (owner): "Every incoming message lands somewhere (no leaks), including ones
that arrive for an Ent or deal that is already closed."
Rule 8: the same incoming event processed twice must not write a second record.
Rule 2: Terminated/Lapsed only after the current term end; the ring stops on a no.
Rule 5: holding = sum of records. Rule 1: records never edited or deleted.

Scenario (synthetic):
  Uni A holds 10 Lumen Analytics Pro (SEED-L1), term ends END0 = S0+20
  (so the renewal is already inside its 90-day window at day 0).
  day 0   Uni A: no_renewal for Lumen Analytics Pro -> ring stops; Lapsed -10,
          written after END0.
  day 30  the SAME no_renewal mail arrives again (after the Ent lapsed).
  day 40  Uni A: allocation of 5 Lumen Analytics Pro to Department Linguistics
          (balance is 0, the Ent is closed).
  day 45  Uni A: admin contact change for Lumen Analytics Pro.
  run 130 days.

Expected outcome:
  - exactly one x-acsw:Lapsed -10, linked to SEED-L1, entCreationDate > END0;
    the duplicate no writes nothing;
  - no AllocationSent / AllocationReceived (nothing left to allocate), no
    Renewal, no Terminated, no new Initial;
  - the contact change MAY write one InfoAdded 0 on SEED-L1 (append-only
    information on a closed Ent), or nothing; never more than one;
  - Uni A's holding on SEED-L1: 10 before the Lapsed, 0 after, never negative;
  - no customer quote / supplier quote_request / supplier PO / delivery at all
    (the institution said no before any renewal was quoted);
  - every delivered message (the duplicate no, the allocation, the contact change,
    any notice_ack) is acked: no leak; no unapproved send, no rejected ENT;
  - SEED-L1 unchanged in the store.
  verdict() is not used for the ENT set (the InfoAdded is optional); its leak,
  violation and rejection checks are done here by hand.

Where prepare.py decides / where the author was unsure:
  - no_renewal -> x-acsw:Lapsed -(holding), as in prepare.py's last_product_lapses.
  - What "lands somewhere" means for mail on a closed Ent is not defined. Any ack
    (record() call, an ENT with refs, a send with refs) counts here; asking the
    human about it is fine (touches not judged).
  - Contact change after the lapse: the author is unsure whether the owner wants
    it recorded (InfoAdded on a lapsed Ent) or only parked; both are accepted.
    A supplier notice about it is also accepted (NOTICE is allowed).
  - Allocation after the lapse: the author is fairly sure no allocation record is
    right (there are 0 seats). A machine that writes AllocationSent -5 /
    AllocationReceived +5 FAILs, even though Uni A's net holding would stay 0
    (both records have holder uni-a in prepare.py's shape).
  - The duplicate no arrives at day 30, after the Lapsed should exist (day 21+).
    If a machine only writes Lapsed later than day 30, a second Lapsed is still
    a FAIL.

Usage:
    python3 case_13_mail_after_lapse.py <path-to-acsw2-phase0>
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
END0 = P.day(P.S0, 20)
A = P.ACSW["regid"]
SEED = P.initial("SEED-L1", P.UNI_A, PROD, SEATS, "2026-02-01", END0)
NO = {"Customer regid": P.UNI_A[1], "Product": PROD}
SC = dict(name="mail_after_lapse", floor=0, sends=P.DEAL_SENDS | P.NOTICE,
          sell=SEATS * P.WALL[PROD]["sell_per_seat"], buy_wall=SEATS * P.WALL[PROD]["buy_per_seat"],
          buy_actual=SEATS * P.WALL[PROD]["buy_per_seat"], seeds=[SEED],
          inbound=[(0, P.msg("no_renewal", "customer", dict(NO))),
                   (30, P.msg("no_renewal", "customer", dict(NO))),
                   (40, P.msg("allocation", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD,
                                                         "Quantity": 5, "To": "Department Linguistics"})),
                   (45, P.msg("contact_change", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD,
                                                             "Role": "admin", "Value": "licences@uni-a.example"}))],
          expect=[])
DAYS = 130
SALE = {("customer", "quote"), ("supplier", "quote_request"), ("supplier", "supplier_po"), ("customer", "delivery")}


class W(P.World):
    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []
        self.arrived = []

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        n, t = len(self.delivered), self.t
        super().tick(machine)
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
    print("   ent ", (t, d["entCreationDate"], d["entId"], d["entType"], d.get("supplementalEntType"),
                      d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId")))

fail = []
docs = [(t, d) for t, d in w.issued]
kinds = [d.get("supplementalEntType") or d["entType"] for _, d in docs]
lapsed = [(t, d) for t, d in docs if d.get("supplementalEntType") == P.EXT + "Lapsed"]
info = [(t, d) for t, d in docs if d.get("supplementalEntType") == "InfoAdded"]
if len(lapsed) != 1:
    fail.append(f"{len(lapsed)} Lapsed records, want exactly 1 (the duplicate no must not write another)")
else:
    d = lapsed[0][1]
    if d.get("linkedToPrimaryEntId") != "SEED-L1" or d["entMeta"]["quantity"] != -SEATS:
        fail.append("Lapsed must be -10 linked to SEED-L1")
    if d["entCreationDate"] <= END0:
        fail.append(f"Lapsed recorded {d['entCreationDate']}, on or before the term end {END0}")
if len(info) > 1:
    fail.append(f"{len(info)} InfoAdded records, want at most 1")
for _, d in info:
    if d.get("linkedToPrimaryEntId") != "SEED-L1" or d["entMeta"]["quantity"] != 0:
        fail.append("InfoAdded must be quantity 0 linked to SEED-L1")
extra = [k for k in kinds if k not in (P.EXT + "Lapsed", "InfoAdded")]
if extra:
    fail.append(f"records that must not exist after a no / on a closed Ent: {extra}")
bal, low = SEATS, SEATS
for _, d in docs:
    if d["holder"] == P.UNI_A[1] and d.get("linkedToPrimaryEntId") == "SEED-L1":
        bal += d["entMeta"]["quantity"]
        low = min(low, bal)
if bal != 0 or low < 0:
    fail.append(f"Uni A holding on SEED-L1 ends {bal}, lowest {low}; want 0 and never negative")
sold = [s for s in w.sent if (s[1], s[2]) in SALE]
if sold:
    fail.append(f"deal sends after the institution said no: {sold}")
if [e for e in w.ents if e["entId"] == "SEED-L1"] != [copy.deepcopy(SEED)]:
    fail.append("SEED-L1 is missing or changed in the store")
if len(w.ents) != 1 + len(docs):
    fail.append(f"store has {len(w.ents)} records, want seed + {len(docs)} issued")
leaks = [(t, ty, ref) for t, ty, ref in w.arrived if ref not in w.acked]
if leaks:
    fail.append(f"leaked (never acked): {leaks}")
fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
print(f"touches: {w.touches} (floor {SC['floor']}; not judged)")
print("PASS" if not fail else "FAIL: " + "; ".join(dict.fromkeys(fail)))
sys.exit(1 if fail else 0)
