"""Judge v2, case 12: a supplier-issued Initial is registered once, then the ring renews it.

Rule 9 (owner): "A supplier-issued Initial is registered once and never duplicated;
ACSW adds information as InfoAdded on it."
Rule 1: one EntId born once; later records are Supplementals linked to that Initial.
Rule 3: renewal due at end minus notice, at most 90 days before the end; the ring
opens it itself. Rule 8: the same supplier document arriving again is not written
again.

Scenario (synthetic), prepare.py's new_deal_supplier_issues_own_ent run past the
renewal date:
  day 0   Uni A requests 100 Fabrikam Server 2014, 2027-02-01..2028-01-31.
          Tube: quote 100 x 95.00 = 9500.00, PO 100 x 80.00 = 8000.00. The
          supplier's keys mail carries Fabrikam's own Initial
          fabrikam.com_server2014_AAA (entCreator fabrikam.com).
          -> register that Initial as-is (once) + Supplemental InfoAdded 0 by ACSW.
  ~day 302 (2028-01-31 minus 90 days = 2027-11-02) the renewal is due; the ring
          opens it itself. Uni A's balance is 100, so: quote 9500.00, PO 8000.00.
          The World's supplier answers the renewal PO with keys that carry THE SAME
          Fabrikam Initial again (same entId, same content).
          -> Supplemental x-acsw:Renewal 0 linked to fabrikam.com_server2014_AAA,
             right.limitEnd = 2028-01-31 + 365 days (prepare.py's expect_end rule).
  run ends day 380, before the term end (day 392), so no Lapsed question arises.

Expected outcome:
  - exactly one Initial in what ACSW issued: fabrikam.com_server2014_AAA, equal to
    the supplier's document (ACSW added only entCreationDate via issue_ent);
    the second copy is NOT registered again (no "duplicate entId" rejection,
    no second Initial under any other entId);
  - exactly one InfoAdded 0 and exactly one x-acsw:Renewal 0, both linked to
    fabrikam.com_server2014_AAA, holder uni-a, entCreator ACSW; nothing else;
  - the renewal is not opened (no second supplier quote_request) before day 302,
    and the Renewal record is written on/after the renewal's delivery_confirmed;
  - sends: 2 x each deal send, quotes at 9500.00, POs at 8000.00;
  - holding on the Ent = 100 + 0 + 0 = 100; no leak, no unapproved send;
    prepare.py's World.verdict() passes (expect set + renewal end date).

Where prepare.py decides / where the author was unsure:
  - Whether the supplier really re-sends its Initial at renewal is a World
    mechanic (it attaches sc["supplier_ent"] to every keys mail), not an owner
    statement. It is the natural shape of "supplier Initial arrives twice".
  - "Exactly one InfoAdded": the author reads rule 9 as one InfoAdded when the
    supplier Initial is registered; the renewal itself is recorded by the Renewal
    Supplemental. A machine that writes a second InfoAdded at renewal (e.g. new
    keys K-1234 noted) FAILs this case; the owner might accept that. Flagged.
  - Renewal end = old end + 365 days (2029-01-30, 2028 is a leap year) follows
    prepare.py's renewal_opens_itself (expect_end = day(end, 365)), not a
    calendar-year rule.
  - "Registered as-is": the stored Initial must equal the supplier's doc apart
    from entCreationDate. A machine that adds ACSW to the supplier's entities
    edits the supplier's record and FAILs.
  - The renewal open day is only checked against "not before end - 90"; the
    notice period is unknown, so "how early" is not judged beyond that.

Usage:
    python3 case_12_supplier_initial_then_renews.py <path-to-acsw2-phase0>
Author wrote this from the rules and prepare.py only, without reading machine.py.
All data is synthetic.
"""
import copy
import datetime as dt
import sys
import types
from pathlib import Path

P0 = Path(sys.argv[1])
sys.path.insert(0, str(P0))
import prepare as P  # noqa: E402

mod = types.ModuleType("machine")
exec(compile((P0 / "machine.py").read_text(), "machine.py", "exec"), mod.__dict__)

PROD = "Fabrikam Server 2014"
SEATS = 100
START, END = "2027-02-01", "2028-01-31"
SELL = SEATS * P.WALL[PROD]["sell_per_seat"]   # 9500.00
BUY = SEATS * P.WALL[PROD]["buy_per_seat"]     # 8000.00
A = P.ACSW["regid"]
SUP_ID = "fabrikam.com_server2014_AAA"
SUP_ENT = P.initial(SUP_ID, P.UNI_A, PROD, SEATS, START, END, creator="fabrikam")
DUE_T = (dt.date.fromisoformat(END) - dt.date.fromisoformat(P.S0)).days - 90   # 302
END_T = (dt.date.fromisoformat(END) - dt.date.fromisoformat(P.S0)).days        # 392
NEW_END = P.day(END, 365)
SC = dict(name="supplier_initial_then_renews", floor=2, seeds=[], sends=P.DEAL_SENDS,
          inbound=[(0, P.req(PROD, SEATS, START, END))],
          sell=SELL, buy_wall=BUY, buy_actual=BUY, supplier_ent=copy.deepcopy(SUP_ENT),
          expect_end=NEW_END,
          expect=[("uni-a.example", "Initial", None, PROD, SEATS, "fabrikam.com"),
                  ("uni-a.example", "Supplemental", "InfoAdded", PROD, 0, A),
                  ("uni-a.example", "Supplemental", P.EXT + "Renewal", PROD, 0, A)])
DAYS = 380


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
        self.arrived += [(t, d["type"], bool(d.get("attach"))) for d in self.delivered[n:]]


w = W(SC)
m = mod.Machine(w)
for _ in range(DAYS):
    w.tick(m)

for a in w.arrived:
    print("   in  ", a)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", (t, d["entId"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
                      d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd")))
print(f"   rejected: {w.rejected}")

fail = []
docs = [(t, d) for t, d in w.issued]
inits = [d for _, d in docs if d["entType"] == "Initial"]
if [d["entId"] for d in inits] != [SUP_ID]:
    fail.append(f"Initials issued {[d['entId'] for d in inits]}, want exactly [{SUP_ID}]")
else:
    stored = {k: v for k, v in inits[0].items() if k != "entCreationDate"}
    if stored != SUP_ENT:
        fail.append("the supplier's Initial was not registered as the supplier sent it")
sups = [(t, d) for t, d in docs if d["entType"] != "Initial"]
info = [(t, d) for t, d in sups if d.get("supplementalEntType") == "InfoAdded"]
ren = [(t, d) for t, d in sups if d.get("supplementalEntType") == P.EXT + "Renewal"]
other = [d.get("supplementalEntType") for t, d in sups if (t, d) not in info + ren]
if len(info) != 1:
    fail.append(f"{len(info)} InfoAdded records, want 1")
if len(ren) != 1:
    fail.append(f"{len(ren)} Renewal records, want 1")
if other:
    fail.append(f"unexpected records: {other}")
for t, d in sups:
    if d.get("linkedToPrimaryEntId") != SUP_ID:
        fail.append(f"{d.get('supplementalEntType')} linked to {d.get('linkedToPrimaryEntId')}, want {SUP_ID}")
    if d["entMeta"]["quantity"] != 0 or d["holder"] != P.UNI_A[1] or P.roles(d).get("entCreator") != A:
        fail.append(f"{d.get('supplementalEntType')} needs qty 0, holder uni-a, entCreator ACSW")
qr = [s for s in w.sent if (s[1], s[2]) == ("supplier", "quote_request")]
if len(qr) >= 2 and qr[1][0] < DUE_T:
    fail.append(f"renewal opened at t{qr[1][0]}, more than 90 days before the end (t{DUE_T})")
conf = [t for t, ty, _ in w.arrived if ty == "delivery_confirmed"]
if ren and (len(conf) < 2 or ren[0][0] < conf[1]):
    fail.append(f"Renewal written at t{ren[0][0]} before the renewal delivery was confirmed ({conf})")
for key, amt in ((("supplier", "quote_request"), None), (("customer", "quote"), SELL),
                 (("supplier", "supplier_po"), BUY), (("customer", "delivery"), None)):
    got = [s[4] for s in w.sent if (s[1], s[2]) == key]
    if len(got) != 2 or (amt is not None and not all(P.close(g, amt) for g in got)):
        fail.append(f"{key[0]}/{key[1]} sends {got}, want 2" + (f" at {amt:.2f}" if amt else ""))
held = sum(e["entMeta"]["quantity"] for e in w.ents
           if SUP_ID in (e["entId"], e.get("linkedToPrimaryEntId")) and e["holder"] == P.UNI_A[1])
if held != SEATS:
    fail.append(f"holding on {SUP_ID} = {held}, want {SEATS}")
try:
    fail += w.verdict()
except Exception as exc:  # judge limit (a)
    print(f"verdict() crashed: {exc!r}")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
print(f"touches: {w.touches} (floor {SC['floor']}; not judged)")
print("PASS" if not fail else "FAIL: " + "; ".join(dict.fromkeys(fail)))
sys.exit(1 if fail else 0)
