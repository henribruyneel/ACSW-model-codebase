"""Judge v2, case 17: a term that ends on 29 February 2028 renews to 28 February 2029.

Rules 2 and 3 (ring): "The ring stops only when the institution says no;
Terminated/Lapsed only after the current term end." / "Renewal due at end minus
notice, at most 90 days before the end; the ring opens it itself."
Rule 6: approval per exact send; no ENT before delivery is confirmed.
Rule 7: money conserved per turn.
Earlier cases renew terms that end on ordinary days (the 2028 leap day only falls
inside a renewed term, cases 09/12/16). Here the term END itself is 2028-02-29, a
date that has no anniversary in 2029. Calendar code that does end.replace(year+1)
raises on it; code that adds "one year" by month arithmetic may give 2029-03-01.

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2027-03-01..2028-02-29
           (term end = tick 421; S0 = 2027-01-04 is tick 0). Nobody says no.
  tick 331 (2027-12-01 = 2028-02-29 minus 90 days) the renewal may open at the
           earliest; the ring opens it itself before tick 421.
           Quote 10 x 150.00 = 1500.00, supplier PO 10 x 120.00 = 1200.00.
           -> Supplemental x-acsw:Renewal 0 linked to SEED-L1,
              right.limitEnd 2029-02-28.
  run 461 ticks (40 days past the old end) to see that nothing lapses.
Both readings of "the next term" agree on 2029-02-28: prepare.py's
day(end, 365) = 2028-02-29 + 365 days = 2029-02-28, and a calendar term starting
the day after the old end (2028-03-01) ends 2029-02-28. So the expected end is not
a matter of convention.

Expected outcome:
  - no crash (a ValueError on 29 February is a FAIL);
  - the renewal is opened (first supplier/quote_request) on/after tick 331 and
    before tick 421;
  - exactly one customer quote at 1500.00, one supplier PO at 1200.00, one delivery;
  - exactly one record: uni-a Supplemental x-acsw:Renewal 0, entCreator ACSW,
    linked to SEED-L1, right.limitEnd "2029-02-28", written on/after
    delivery_confirmed; if it carries right.limitStart, that is "2028-03-01"
    (the day after the old end: no overlap, no gap);
  - no Lapsed / Terminated or any other record (nobody said no), also not in the
    40 days after the old end; SEED-L1 unchanged; holding 10;
  - no unapproved send, no rejected ENT, no leak; prepare.py's World.verdict()
    passes (expect set + expect_end), called inside try.

Where prepare.py decides / where the author was unsure:
  - The limitStart check is the author's reading ("the next term starts the day
    after the old end"); prepare.py does not require limitStart on a Renewal, so
    it is only checked if present. A machine that writes limitStart 2028-02-29
    (or the old start) FAILs here; the owner might not care.
  - The notice period is unknown to the World (initial() has no notice field), so
    only "not more than 90 days before the end" is judged, not "how early".
  - Touch counts are not judged.

Usage:
    python3 case_17_term_ends_on_leap_day.py <path-to-acsw2-phase0>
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
START0, END0 = "2027-03-01", "2028-02-29"
END1, START1 = "2029-02-28", "2028-03-01"
T_END0, T_OPEN = 421, 331
assert P.day(P.S0, T_END0) == END0 and P.day(P.S0, T_OPEN) == "2027-12-01"
assert P.day(END0, 365) == END1 and P.day(END0, 1) == START1
SELL = SEATS * P.WALL[PROD]["sell_per_seat"]   # 1500.00
BUY = SEATS * P.WALL[PROD]["buy_per_seat"]     # 1200.00
DAYS = T_END0 + 40
A = P.ACSW["regid"]
SEED = P.initial("SEED-L1", P.UNI_A, PROD, SEATS, START0, END0)
SC = dict(name="term_ends_on_leap_day", floor=1, sends=P.DEAL_SENDS,
          sell=SELL, buy_wall=BUY, buy_actual=BUY, expect_end=END1,
          seeds=[SEED], inbound=[],
          expect=[("uni-a.example", "Supplemental", P.EXT + "Renewal", PROD, 0, A)])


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
         d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitStart"),
         d["entMeta"].get("right", {}).get("limitEnd")) for t, d in w.issued]
for r in rows:
    print("   ent ", r)

qr = [s[0] for s in w.sent if (s[1], s[2]) == ("supplier", "quote_request")]
if not qr:
    fail.append("renewal never opened (no supplier quote_request)")
else:
    if qr[0] < T_OPEN:
        fail.append(f"renewal opened at t{qr[0]}, before 2027-12-01 (t{T_OPEN}) = more than 90 days before the end")
    if qr[0] >= T_END0:
        fail.append(f"renewal opened at t{qr[0]}, not before the term end (t{T_END0})")
q = [s[4] for s in w.sent if (s[1], s[2]) == ("customer", "quote")]
po = [s[4] for s in w.sent if (s[1], s[2]) == ("supplier", "supplier_po")]
dl = [s for s in w.sent if (s[1], s[2]) == ("customer", "delivery")]
if len(q) != 1 or not P.close(q[0], SELL):
    fail.append(f"customer quotes {q}, want one at {SELL:.2f}")
if len(po) != 1 or not P.close(po[0], BUY):
    fail.append(f"supplier POs {po}, want one at {BUY:.2f}")
if len(dl) != 1:
    fail.append(f"{len(dl)} customer deliveries, want 1")
ren = [r for r in rows if r[3] == P.EXT + "Renewal"]
if [r[7] for r in ren] != [END1]:
    fail.append(f"renewal ends {[r[7] for r in ren]}, want exactly [{END1}]")
for r in ren:
    if r[6] is not None and r[6] != START1:
        fail.append(f"renewal limitStart {r[6]}, want {START1} (day after the old end)")
conf = [t for t, ty in w.arrived if ty == "delivery_confirmed"]
for r in ren:
    if not conf or r[0] < conf[0]:
        fail.append(f"Renewal written at t{r[0]} before delivery was confirmed ({conf})")
others = [r for r in rows if r[3] != P.EXT + "Renewal"]
if others:
    fail.append(f"unexpected records (nobody said no): {others}")
if any(r[2] != "Supplemental" or r[5] != "SEED-L1" or r[4] != 0 for r in ren):
    fail.append("the Renewal is not a Supplemental 0 linked to SEED-L1")
if [e for e in w.ents if e["entId"] == "SEED-L1"] != [copy.deepcopy(SEED)]:
    fail.append("SEED-L1 is missing or changed in the store")
held = sum(e["entMeta"]["quantity"] for e in w.ents if "SEED-L1" in (e["entId"], e.get("linkedToPrimaryEntId")))
if held != SEATS:
    fail.append(f"holding at end {held}, want {SEATS}")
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
