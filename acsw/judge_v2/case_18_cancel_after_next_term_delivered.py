"""Judge v2, case 18: a cancel that arrives after the next term was already delivered ends the ring at the NEXT term's end.

Rule 2 (ring): "The ring stops only when the institution says no; even then the
record stays; Terminated/Lapsed only after the current term end, never before."
Rule 3: renewal due at end minus notice, at most 90 days before the end; the ring
opens it itself. Rule 4: in-life and Quote at once. Rule 1: records are
append-only, never edited or deleted.
Case 04 cancels in turn 2, after the old term already ended. Here the cancel lands
in the gap between "next term delivered and confirmed" and "old term ends": the
next term (to END1) is already bought, paid and delivered, so the term the
institution is cancelling out of is the one that ends at END1, not END0. A ring
that looks only at the Initial's limitEnd (END0) writes Terminated at END0+1 and
silently throws away a term the customer has paid for.

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, END0 = S0+95.
  turn 1   the ring opens the renewal itself (not before END0-90 = tick 5) and
           runs it: quote 1500.00, PO 1200.00, delivery, delivery_confirmed
           -> Renewal 0, right.limitEnd END1 = S0+460.
  cancel   10 ticks after the turn-1 delivery_confirmed arrives (injected by a
           thin World subclass via the World's own _queue), Uni A sends cancel
           for Lumen Analytics Pro. Precondition: that is before END0 (else the
           case cannot test what it is about and FAILs as a precondition).
  run 490 ticks (turn 2 would be due from END1-90 = tick 370).

Expected outcome:
  - exactly two records, both uni-a Supplemental, entCreator ACSW, linked to SEED-L1:
      x-acsw:Renewal     0   right.limitEnd END1 (S0+460), on/after delivery_confirmed
      x-acsw:Terminated -10  entCreationDate strictly after END1, within the run
    in particular NO Terminated/Lapsed between END0 and END1;
  - no Lapsed; no second Renewal; no supplier quote_request, customer quote,
    supplier PO or delivery after the cancel arrives (turn 2 never opens);
  - exactly one customer quote 1500.00 and one supplier PO 1200.00 overall;
  - holding: 10 until END1, 0 at the end; SEED-L1 unchanged in the store;
  - no unapproved send, no rejected ENT, no leak; prepare.py's World.verdict()
    passes (its own Terminated check only compares with the Initial's END0, which
    is weaker; the END1 check is done here). Called inside try.

Where prepare.py decides / where the author was unsure:
  - The author reads a cancel after delivery of the paid next term as "do not
    renew again", not "cancel and refund the term just bought". An owner who
    allows a cancel to undo an already-delivered renewal (credit note, supplier
    return) would expect something else, and the World has no message type for a
    refund or a credit note, so that reading cannot be expressed. Flagged.
  - Holding before END1 is checked by the entCreationDate of the Terminated (no
    negative record before END1), not by a separate time series.
  - cancel -> x-acsw:Terminated -(holding), supplier/notice allowed but neither
    required nor checked (as in prepare.py's cancel_one_product_ent_stays_in_life).
  - Asking the human is fine (touches not judged); World.ask_human cannot answer
    a free question (returns None), so a machine that waits for an answer before
    recording anything FAILs (no Terminated within the run).

Usage:
    python3 case_18_cancel_after_next_term_delivered.py <path-to-acsw2-phase0>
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
T_END0, T_END1 = 95, 460
END0 = P.day(P.S0, T_END0)
END1 = P.day(END0, 365)
assert END1 == P.day(P.S0, T_END1)
SELL = SEATS * P.WALL[PROD]["sell_per_seat"]   # 1500.00
BUY = SEATS * P.WALL[PROD]["buy_per_seat"]     # 1200.00
DAYS = 490
GAP = 10
A = P.ACSW["regid"]
SEED = P.initial("SEED-L1", P.UNI_A, PROD, SEATS, "2026-04-10", END0)
CANCEL = {"Customer regid": P.UNI_A[1], "Product": PROD}
SC = dict(name="cancel_after_next_term_delivered", floor=2, sends=P.DEAL_SENDS | P.NOTICE,
          sell=SELL, buy_wall=BUY, buy_actual=BUY, expect_end=END1,
          seeds=[SEED], inbound=[],
          expect=[("uni-a.example", "Supplemental", P.EXT + "Renewal", PROD, 0, A),
                  ("uni-a.example", "Supplemental", P.EXT + "Terminated", PROD, -SEATS, A)])
DEAL = {("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"),
        ("customer", "delivery")}


class W(P.World):
    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []           # (t, to, type, deal, amount)
        self.arrived = []        # (t, type)
        self.t_cancel = None

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        n, t = len(self.delivered), self.t
        super().tick(machine)
        new = [(t, d["type"]) for d in self.delivered[n:]]
        self.arrived += new
        if self.t_cancel is None and any(ty == "delivery_confirmed" for _, ty in new):
            # the World's self.t is already t+1 here; land the cancel at t + GAP
            self.t_cancel = t + GAP
            self._later.append((self.t_cancel, P.msg("cancel", "customer", CANCEL)))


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

inconclusive = None
if w.t_cancel is None:
    fail.append("precondition: turn-1 renewal was never delivered/confirmed")
elif w.t_cancel >= T_END0:
    # A machine with a short (legal) notice cannot reach the scenario: not a fault, not a pass.
    inconclusive = (f"turn-1 delivery confirmed too late for this scenario; cancel would land at t{w.t_cancel}, "
                    f"not before the old end t{T_END0}")
else:
    qr = [s[0] for s in w.sent if (s[1], s[2]) == ("supplier", "quote_request")]
    if qr and qr[0] < T_END0 - 90:
        fail.append(f"turn 1 opened at t{qr[0]}, more than 90 days before the end (t{T_END0})")
    late = [s for s in w.sent if s[0] >= w.t_cancel and (s[1], s[2]) in DEAL]
    if late:
        fail.append(f"deal sends after the cancel (t{w.t_cancel}): {late}")
q = [s[4] for s in w.sent if (s[1], s[2]) == ("customer", "quote")]
po = [s[4] for s in w.sent if (s[1], s[2]) == ("supplier", "supplier_po")]
if len(q) != 1 or not P.close(q[0], SELL):
    fail.append(f"customer quotes {q}, want one at {SELL:.2f}")
if len(po) != 1 or not P.close(po[0], BUY):
    fail.append(f"supplier POs {po}, want one at {BUY:.2f}")
ren = [r for r in rows if r[3] == P.EXT + "Renewal"]
if [r[6] for r in ren] != [END1]:
    fail.append(f"renewals end {[r[6] for r in ren]}, want exactly [{END1}]")
conf = [t for t, ty in w.arrived if ty == "delivery_confirmed"]
for r in ren:
    if not conf or r[0] < conf[0]:
        fail.append(f"Renewal written at t{r[0]} before delivery was confirmed ({conf})")
term = [r for r in rows if r[3] == P.EXT + "Terminated"]
if len(term) != 1:
    fail.append(f"{len(term)} Terminated records, want 1 (after {END1})")
else:
    if term[0][1] <= END0:
        fail.append(f"Terminated recorded {term[0][1]}, on or before even the OLD term end {END0}")
    elif term[0][1] <= END1:
        fail.append(f"Terminated recorded {term[0][1]}, after the old end {END0} but inside the "
                    f"already delivered next term (ends {END1})")
    if term[0][4] != -SEATS:
        fail.append(f"Terminated quantity {term[0][4]}, want {-SEATS}")
if any(r[3] == P.EXT + "Lapsed" for r in rows):
    fail.append("Lapsed written; the institution sent cancel (Terminated)")
extra = [r for r in rows if r[3] not in (P.EXT + "Renewal", P.EXT + "Terminated")]
if extra:
    fail.append(f"unexpected records: {extra}")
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
print(f"cancel landed at tick: {w.t_cancel}   touches: {w.touches} (floor {SC['floor']})")
if inconclusive and not fail:
    print("INCONCLUSIVE: " + inconclusive)
    sys.exit(2)
print("PASS" if not fail else "FAIL: " + "; ".join(fail + ([inconclusive] if inconclusive else [])))
sys.exit(1 if fail else 0)
