"""Judge v2, case 04: a cancel in the second term stops the ring at the RENEWED term end.

Rule 2 (ring): "The ring stops only when the institution says no (cancel /
no_renewal); even then the record stays (Terminated/Lapsed recorded after the
term end, never before)."

Scenario (synthetic), two turns on one Ent:
  turn 1  Uni A holds 10 Lumen Analytics Pro (SEED-L1), term ends S0+95. Nobody
          says no, so the ring renews: Renewal, new end S0+95+365 = S0+460.
  turn 2  day 200 (well inside the renewed term, and before turn 2's renewal can
          come due at S0+460-90 = day 370) Uni A sends cancel.
The "term end" that matters for the cancel is the CURRENT term's end (S0+460),
not the Initial's limitEnd (S0+95). prepare.py's verdict only checks against the
Initial's limitEnd, which in this case is already in the past, so this case adds
the stricter check itself.

Expected outcome:
  - exactly two records, both Supplemental, entCreator ACSW, linked to SEED-L1:
      x-acsw:Renewal     0   right.limitEnd = S0+460
      x-acsw:Terminated -10  entCreationDate > S0+460 (the renewed end), within the run
  - no second Renewal (the institution said no before turn 2 came due);
  - SEED-L1 itself is still in the store, unchanged (the record stays);
  - holding at the end = 10 + 0 - 10 = 0;
  - no unapproved send, no rejected ENT, no leak (prepare.py's World.verdict()).

Where prepare.py decides / where the author was unsure:
  - cancel -> x-acsw:Terminated, quantity -(holding), and a supplier/notice is
    allowed, as in prepare.py's cancel_one_product_ent_stays_in_life (sends there
    are NOTICE only; here DEAL_SENDS | NOTICE because the renewal also happens).
    Whether the supplier notice is REQUIRED is not checked.
  - Renewal end = old end + 365 follows prepare.py's renewal_opens_itself.
  - "after the term end" is read as strictly after the renewed limitEnd; any day
    after it within the run is accepted (the rules do not pin the exact day).

Usage:
    python3 case_04_cancel_in_second_term.py <path-to-acsw2-phase0>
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

END0 = P.day(P.S0, 95)
END1 = P.day(END0, 365)          # S0+460
CANCEL_T = 200
DAYS = 500                        # runs to S0+499: room for the Terminated after S0+460
SEED = P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END0)
A = P.ACSW["regid"]
SC = dict(name="cancel_in_second_term", floor=2, sends=P.DEAL_SENDS | P.NOTICE,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0, expect_end=END1,
          seeds=[SEED],
          inbound=[(CANCEL_T, P.msg("cancel", "customer", {"Customer regid": P.UNI_A[1],
                                                           "Product": "Lumen Analytics Pro"}))],
          expect=[("uni-a.example", "Supplemental", P.EXT + "Renewal", "Lumen Analytics Pro", 0, A),
                  ("uni-a.example", "Supplemental", P.EXT + "Terminated", "Lumen Analytics Pro", -10, A)])

w = P.World(SC)
m = mod.Machine(w)
for _ in range(DAYS):
    w.tick(m)

rows = [(d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
         d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd")) for _, d in w.issued]
for r in rows:
    print("   ent ", r)

fail = []
term = [r for r in rows if r[2] == P.EXT + "Terminated"]
if len(term) != 1:
    fail.append(f"{len(term)} Terminated records, want 1")
elif term[0][0] <= END1:
    fail.append(f"Terminated recorded {term[0][0]}, before or on the renewed term end {END1}")
if sum(r[2] == P.EXT + "Renewal" for r in rows) > 1:
    fail.append("a second Renewal was written after the institution cancelled")
if any(r[2] == P.EXT + "Lapsed" for r in rows):
    fail.append("Lapsed written; the institution cancelled (Terminated)")
if any(r[1] != "Supplemental" or r[4] != "SEED-L1" for r in rows):
    fail.append("a record is not a Supplemental linked to SEED-L1")
seed_now = [e for e in w.ents if e["entId"] == "SEED-L1"]
if seed_now != [copy.deepcopy(SEED)]:
    fail.append("SEED-L1 is missing or changed in the store")
held = sum(e["entMeta"]["quantity"] for e in w.ents if "SEED-L1" in (e["entId"], e.get("linkedToPrimaryEntId")))
if held != 0:
    fail.append(f"holding at end {held}, want 0")
fail += w.verdict()
print(f"touches: {w.touches} (floor {SC['floor']})")
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
