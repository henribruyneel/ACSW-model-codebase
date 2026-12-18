"""Judge v2, case 06: one EntId through a contact change, an allocation and a renewal.

Rule 1 (ring): "One Ent (EntId) is born once; every later turn is a Supplemental
linked to that Initial. EntId never changes; records are never edited or deleted."

Scenario (synthetic), three different kinds of event on one Ent in one run:
  day 0  Uni A holds 100 Fabrikam Server 2014 (SEED-AAA, supplier-created,
         term ends S0+95). Uni A changes its admin contact
         -> Supplemental InfoAdded 0 with meta.adminContact (+ supplier notice).
  day 5+ the renewal comes due (at most 90 days before the end) and the ring
         opens it itself.
  day 8  while the renewal is being quoted, Uni A allocates 50 to Department
         Psychology -> Supplemental AllocationSent -50, AllocationReceived +50.
         Uni A's balance stays 100, so the renewal is for 100 seats:
         sell 100 x 95.00 = 9500.00, buy 100 x 80.00 = 8000.00.
  then   Supplemental x-acsw:Renewal 0, right.limitEnd = S0+95+365.

Expected outcome:
  - no new Initial is written; the store still holds SEED-AAA exactly as seeded;
  - every issued record is linked to SEED-AAA (not to a later Supplemental and not
    to a new Ent), has a fresh entId different from SEED-AAA and from each other;
  - issued set = InfoAdded 0, AllocationSent -50, AllocationReceived +50,
    Renewal 0 (all uni-a, entCreator ACSW);
  - the store = seed + issued records, nothing removed;
  - Uni A's holding at the end = 100 - 50 + 50 + 0 + 0 = 100;
  - prepare.py's World.verdict() passes (ENT set, renewal end date, contact
    recorded, no unapproved send, no rejected ENT, no leak).

Where prepare.py decides / where the author was unsure:
  - Record shapes (AllocationReceived as its own entType, InfoAdded with
    meta.adminContact, Renewal quantity 0) are copied from prepare.py's
    single-turn scenarios. AllocationReceived is not literally a "Supplemental"
    entType, but prepare.py makes it one (linked, non-Initial); followed here.
  - The allocation lands during the renewal quote on purpose (rule 4). It does not
    change Uni A's balance, so the renewal amount is not ambiguous.
  - verdict() is safe here: all uni-a Supplementals carry a string subtype, so the
    known None-vs-str sort crash does not trigger.

Usage:
    python3 case_06_one_entid_through_mixed_turns.py <path-to-acsw2-phase0>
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
END0 = P.day(P.S0, 95)
SEATS = 100
SEED = P.initial("SEED-AAA", P.UNI_A, PROD, SEATS, "2026-06-01", END0, "fabrikam")
A = P.ACSW["regid"]
CONTACT = "licences@uni-a.example"
SC = dict(name="one_entid_through_mixed_turns", floor=2, sends=P.DEAL_SENDS | P.NOTICE,
          sell=SEATS * P.WALL[PROD]["sell_per_seat"], buy_wall=SEATS * P.WALL[PROD]["buy_per_seat"],
          buy_actual=SEATS * P.WALL[PROD]["buy_per_seat"], expect_end=P.day(END0, 365),
          expect_contact=CONTACT, seeds=[SEED],
          inbound=[(0, P.msg("contact_change", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD,
                                                            "Role": "admin", "Value": CONTACT})),
                   (8, P.msg("allocation", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD,
                                                        "Quantity": 50, "To": "Department Psychology"}))],
          expect=[("uni-a.example", "Supplemental", "InfoAdded", PROD, 0, A),
                  ("uni-a.example", "Supplemental", "AllocationSent", PROD, -50, A),
                  ("uni-a.example", "AllocationReceived", None, PROD, 50, A),
                  ("uni-a.example", "Supplemental", P.EXT + "Renewal", PROD, 0, A)])
DAYS = 130

w = P.World(SC)
m = mod.Machine(w)
for _ in range(DAYS):
    w.tick(m)

for t, d in w.issued:
    print("   ent ", (t, d["entId"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
                      d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd")))

fail = []
docs = [d for _, d in w.issued]
if any(d["entType"] == "Initial" for d in docs):
    fail.append("a new Initial was written; the Ent is born once")
if any(d.get("linkedToPrimaryEntId") != "SEED-AAA" for d in docs):
    fail.append("a record is not linked to SEED-AAA")
ids = [d["entId"] for d in docs]
if len(set(ids)) != len(ids) or "SEED-AAA" in ids:
    fail.append(f"entIds not fresh/unique: {ids}")
if [e for e in w.ents if e["entId"] == "SEED-AAA"] != [copy.deepcopy(SEED)]:
    fail.append("SEED-AAA is missing or changed in the store")
if len(w.ents) != 1 + len(docs):
    fail.append(f"store has {len(w.ents)} records, want seed + {len(docs)} issued")
held = sum(e["entMeta"]["quantity"] for e in w.ents
           if e["holder"] == P.UNI_A[1] and "SEED-AAA" in (e["entId"], e.get("linkedToPrimaryEntId")))
if held != SEATS:
    fail.append(f"Uni A holding {held}, want {SEATS}")
fail += w.verdict()
print(f"touches: {w.touches} (floor {SC['floor']})")
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
