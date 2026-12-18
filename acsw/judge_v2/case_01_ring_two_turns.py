"""Judge v2, case 01: the ring runs two turns.

Rule (ring v4): "The ring stops only when the institution says no."
One EntId, 10 seats, the client never says no. Over ~1.5 terms the ring must
append a Renewal for turn 1 and turn 2, and never write Lapsed.

Runs against the phase-0 repo (prepare.py World, machine.py) without editing it:
    python3 case_01_ring_two_turns.py <path-to-acsw2-phase0>
Result on phase-0 (judge b3901cbb5224, machine 265943955b22), 2026-12-18:
FAIL. Turn 2 never opens; Lapsed -10 is written.
Note: the case author had read machine.py; later cases need an independent author.
All data is synthetic.
"""
import sys
import types
from pathlib import Path

P0 = Path(sys.argv[1])
sys.path.insert(0, str(P0))
import prepare as P  # noqa: E402

mod = types.ModuleType("machine")
exec(compile((P0 / "machine.py").read_text(), "machine.py", "exec"), mod.__dict__)

END0 = P.day(P.S0, 95)
SC = dict(name="ring_two_turns", floor=2, sends=P.DEAL_SENDS, sell=1500.0, buy_wall=1200.0, buy_actual=1200.0,
          seeds=[P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END0)],
          inbound=[], expect=[])
DAYS = 560
WANT_ENDS = [P.day(END0, 365), P.day(END0, 730)]

w = P.World(SC)
m = mod.Machine(w)
for _ in range(DAYS):
    w.tick(m)

rows = [(d["entCreationDate"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
         d["entMeta"].get("right", {}).get("limitEnd")) for _, d in w.issued]
for r in rows:
    print("  ", r)
got_ends = [r[3] for r in rows if r[1] == P.EXT + "Renewal"]
fail = []
if got_ends != WANT_ENDS:
    fail.append(f"renewals end {got_ends}, want {WANT_ENDS}")
if any(r[1] == P.EXT + "Lapsed" for r in rows):
    fail.append("Lapsed written though the client never said no")
if w.violations or w.rejected:
    fail.append(f"violations={w.violations} rejected={w.rejected}")
print(f"touches: {w.touches} (floor {SC['floor']})")
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
