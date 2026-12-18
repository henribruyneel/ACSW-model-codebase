"""Judge v2, case 19: a cancel that arrives on the exact last day of the term, while a late renewal is being quoted.

Rule 2 (ring): "The ring stops only when the institution says no; even then the
record stays; Terminated/Lapsed only after the current term end, never before."
Rule 4: in-life and Quote at once; a no during the quote stops that renewal.
Rule 10: every incoming message lands somewhere, also mail for a deal that is
already stopped. Rule 6: approval per exact send.
The day the cancel arrives IS the term end. "After the term end" is strict, so the
Terminated record may not carry the end date itself: a ring that tests
today >= end (instead of today > end) writes it on the day the mail arrives.
And because the renewal is already being quoted on that day, a ring that treats
"the renewal is under way" as "the next term exists" carries on selling.

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-01-06..2027-01-05;
           END0 = 2027-01-05 = S0+1 (tick 1). The 90-day window is open from
           before the run starts, so the ring may open the renewal at tick 0
           (supplier/quote_request; the supplier's quote would land at tick 2).
  tick 1   (the last day of the term) Uni A sends cancel for Lumen Analytics Pro.
  run 40 ticks.
No next term was bought (no customer quote can have been answered: the World's
customer needs 3 ticks to send a PO), so the term being cancelled is the one that
ends 2027-01-05.

Expected outcome:
  - exactly one record: uni-a Supplemental x-acsw:Terminated -10, entCreator ACSW,
    linked to SEED-L1, entCreationDate strictly after 2027-01-05 (2027-01-06 or
    later within the run);
  - no Renewal, no Lapsed, no other record; SEED-L1 unchanged; holding 0 at the end;
  - no customer quote, supplier PO or customer delivery on or after tick 1; no
    supplier PO and no delivery at all; no supplier quote_request after tick 1;
  - any supplier_quote that comes back for the stopped renewal is acked (no leak);
  - no unapproved send, no rejected ENT; prepare.py's World.verdict() passes
    (one expected record; it checks entCreationDate > limitEnd itself). Called
    inside try.

Where prepare.py decides / where the author was unsure:
  - A quote_request sent at tick 1 itself is tolerated: the order of "read the
    inbox" and "open due renewals" within one tick is not fixed by the rules.
  - A customer quote sent at tick 0 (before the cancel, without the supplier's
    price) would be odd but is not failed; the customer's PO for it would land at
    tick 3 and must then be acked without a supplier PO. Not expected to happen.
  - Real contracts often have a notice period that makes a last-day cancel too
    late (auto-renewal clause). The World has no notice field and no auto-renewal
    mechanics, and the ring rule says the ring stops on a no; the author follows
    the ring rule. Flagged.
  - The exact day of the Terminated is not pinned (any day after the end within
    the run); prepare.py does not pin it either.
  - cancel -> x-acsw:Terminated -(holding), supplier/notice allowed but neither
    required nor checked (as prepare.py's cancel_one_product_ent_stays_in_life).
  - Touch counts are not judged.

Usage:
    python3 case_19_cancel_on_last_day_of_term.py <path-to-acsw2-phase0>
Author wrote this from the rules and prepare.py only, without reading machine.py.
All data is synthetic.
"""
import copy
import sys
import traceback
import types
from pathlib import Path

P0 = Path(sys.argv[1])
sys.path.insert(0, str(P0))
import prepare as P  # noqa: E402

mod = types.ModuleType("machine")
exec(compile((P0 / "machine.py").read_text(), "machine.py", "exec"), mod.__dict__)

PROD = "Lumen Analytics Pro"
SEATS = 10
T_END0 = 1
END0 = P.day(P.S0, T_END0)
assert END0 == "2027-01-05"
SELL = SEATS * P.WALL[PROD]["sell_per_seat"]   # 1500.00
BUY = SEATS * P.WALL[PROD]["buy_per_seat"]     # 1200.00
DAYS = 40
A = P.ACSW["regid"]
SEED = P.initial("SEED-L1", P.UNI_A, PROD, SEATS, "2026-01-06", END0)
CANCEL = P.msg("cancel", "customer", {"Customer regid": P.UNI_A[1], "Product": PROD})
SC = dict(name="cancel_on_last_day_of_term", floor=1, sends=P.DEAL_SENDS | P.NOTICE,
          sell=SELL, buy_wall=BUY, buy_actual=BUY,
          seeds=[SEED], inbound=[(T_END0, CANCEL)],
          expect=[("uni-a.example", "Supplemental", P.EXT + "Terminated", PROD, -SEATS, A)])


class W(P.World):
    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []           # (t, to, type, deal, amount)

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r


w = W(SC)
m = mod.Machine(w)
fail = []
try:
    for _ in range(DAYS):
        w.tick(m)
except Exception as exc:
    traceback.print_exc()
    fail.append(f"crash at tick {w.t} ({w.today}): {exc!r}")

for s in w.sent:
    print("   send", s)
rows = [(t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
         d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd")) for t, d in w.issued]
for r in rows:
    print("   ent ", r)
print("   delivered", [(d["ref"], d["type"]) for d in w.delivered])

late = [s for s in w.sent if s[0] >= T_END0 and (s[1], s[2]) in
        {("customer", "quote"), ("supplier", "supplier_po"), ("customer", "delivery")}]
if late:
    fail.append(f"the renewal went on after the cancel (t{T_END0}): {late}")
if any((s[1], s[2]) in {("supplier", "supplier_po"), ("customer", "delivery")} for s in w.sent):
    fail.append("a supplier PO or customer delivery was sent for a cancelled term")
qr_late = [s for s in w.sent if s[0] > T_END0 and (s[1], s[2]) == ("supplier", "quote_request")]
if qr_late:
    fail.append(f"renewal (re)opened after the cancel: {qr_late}")
term = [r for r in rows if r[3] == P.EXT + "Terminated"]
if len(term) != 1:
    fail.append(f"{len(term)} Terminated records, want 1")
else:
    if term[0][1] <= END0:
        fail.append(f"Terminated recorded {term[0][1]}, on or before the term end {END0} "
                    f"(the day the cancel arrived is still inside the term)")
    if term[0][4] != -SEATS:
        fail.append(f"Terminated quantity {term[0][4]}, want {-SEATS}")
other = [r for r in rows if r[3] != P.EXT + "Terminated"]
if other:
    fail.append(f"unexpected records (want only Terminated): {other}")
if any(r[2] != "Supplemental" or r[5] != "SEED-L1" for r in rows):
    fail.append("a record is not a Supplemental linked to SEED-L1")
if [e for e in w.ents if e["entId"] == "SEED-L1"] != [copy.deepcopy(SEED)]:
    fail.append("SEED-L1 is missing or changed in the store")
held = sum(e["entMeta"]["quantity"] for e in w.ents if "SEED-L1" in (e["entId"], e.get("linkedToPrimaryEntId")))
if held != 0:
    fail.append(f"holding at end {held}, want 0")
if w.violations or w.rejected:
    fail.append(f"violations={w.violations} rejected={w.rejected}")
leaks = [f"{d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
if leaks:
    fail.append(f"leaks: {leaks}")
try:
    fail += [v for v in w.verdict()   # violations, rejections and leaks are reported above
             if not (v.startswith(("rejected ENT", "leak:")) or v in w.violations)]
except Exception as exc:
    fail.append(f"verdict() crashed: {exc!r}")
print(f"touches: {w.touches} (floor {SC['floor']})")
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
