"""Judge v2, case 22: another customer's transfer, contact change and "no" for the same product land on ITS Ent only.

Rule 1 (owner): one EntId born once; later records are Supplementals linked to
THAT Initial. Rule 2: the ring stops only when THE institution says no;
Terminated/Lapsed only after the current term end. Rule 4: in-life and Quote at
once. Rule 5: holding = sum of records; renewals cover the holder's current
balance. Rule 6: approval per exact send/recipient/amount. Rule 7: money conserved
per turn. Rule 10: every incoming message lands somewhere.
Case 06 has mixed events on ONE customer's Ent during its own renewal; case 07 a
"no" from the same customer for another product. Here Uni A's renewal of Lumen
Analytics Pro is being quoted while a DIFFERENT customer, Uni C, who holds the SAME
product on its own Ent (not due), sends a transfer, a contact change and a "no".
Messages name the customer only by "Customer regid"; a machine that routes by
product alone would move Uni A's renewal (seats, money, or stop it).

Scenario (synthetic):
  SEED-A1  Uni A (uni-a.example), 10 Lumen Analytics Pro, ACSW-created,
           2026-04-10..S0+95 -> renewal due from day 5; the ring opens it itself.
  SEED-C1  Uni C (uni-c.example), 20 Lumen Analytics Pro, ACSW-created,
           2026-06-01..2028-05-31 (tick 513; due from tick 423, outside the run).
  t+1      (t = the tick of the first accepted supplier/quote_request, i.e. Uni A's
           renewal is open and the supplier's quote is still in flight)
           Uni C: transfer 5 Lumen Analytics Pro to Uni C Labs (uni-c-labs.example)
  t+2      Uni C: contact_change, Lumen Analytics Pro, admin -> licences@uni-c.example
  t+3      Uni C: no_renewal, Lumen Analytics Pro
  Uni A's renewal is for Uni A's balance, 10: quote 10 x 150.00 = 1500.00,
  PO 10 x 120.00 = 1200.00 -> Renewal 0, right.limitEnd S0+460.
  run 130 days.

Expected outcome:
  - SEED-A1: exactly one record, Supplemental x-acsw:Renewal 0, holder uni-a,
    limitEnd S0+460, written on/after delivery_confirmed; nothing else on SEED-A1;
  - SEED-C1: exactly three records: uni-c Supplemental (no subtype) -5,
    uni-c-labs TransferReceived +5, uni-c Supplemental InfoAdded 0 with
    entMeta.meta.adminContact = licences@uni-c.example; NO Lapsed / Terminated
    (Uni C's term ends 2028-05-31, after the run) and no Renewal;
  - all records entCreator ACSW, product Lumen Analytics Pro; no new Initial;
  - sends: exactly one customer/quote at 1500.00, one supplier/supplier_po at
    1200.00, one customer/delivery; no quote at any other amount (750.00 = 5
    seats, 3000.00 / 2250.00 = Uni C's 20 / 15 seats); supplier notices allowed;
  - holdings at the end: SEED-A1 uni-a 10; SEED-C1 uni-c 15, uni-c-labs 5;
    both seeds unchanged in the store;
  - every delivered message (Uni C's three, notice_acks) acked: no leak; no
    unapproved send, no rejected ENT.
  World.verdict() would crash here (uni-c Supplementals with subtype None and
  InfoAdded, judge limit (a)); it is called in try and the checks are done by hand.

Where prepare.py decides / where the author was unsure:
  - Record shapes (transfer = Supplemental with no subtype on the giver plus
    TransferReceived on the receiver, both linked to the giver's Initial;
    InfoAdded 0 with meta.adminContact) are copied from prepare.py's
    transfer_to_subsidiary and admin_contact_change.
  - A "no" well before the renewal window (Uni C's is ~16 months away): the rules
    say Lapsed only after the term end, which is outside the run, so NOTHING is
    expected in the store for it within the run, only an ack. A machine that
    writes Lapsed early FAILs (rule 2). Whether the "no" should also be noted
    somewhere (a record, InfoAdded) is not settled; an extra InfoAdded on SEED-C1
    FAILs here. The author is unsure: an owner might want the "no" recorded as
    information at once. Flagged.
  - Uni C Labs now holds 5 seats; nothing is due for it in the run.
  - A supplier notice for the transfer / contact change is allowed (NOTICE is in
    the sends) and neither required nor checked; the World has no customer send
    for confirmations.
  - Touch counts are not judged.

Usage:
    python3 case_22_other_customer_mail_during_renewal_quote.py <path-to-acsw2-phase0>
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
SEATS_A, SEATS_C, MOVE = 10, 20, 5
SELL = SEATS_A * P.WALL[PROD]["sell_per_seat"]   # 1500.00
BUY = SEATS_A * P.WALL[PROD]["buy_per_seat"]     # 1200.00
UNI_C = ("Uni C", "uni-c.example")
LABS = ("Uni C Labs", "uni-c-labs.example")
CONTACT = "licences@uni-c.example"
END_T = 95
END0 = P.day(P.S0, END_T)
END1 = P.day(END0, 365)
A = P.ACSW["regid"]
SEED_A = P.initial("SEED-A1", P.UNI_A, PROD, SEATS_A, "2026-04-10", END0)
SEED_C = P.initial("SEED-C1", UNI_C, PROD, SEATS_C, "2026-06-01", "2028-05-31")
SC = dict(name="other_customer_mail_during_renewal_quote", floor=3, sends=P.DEAL_SENDS | P.NOTICE,
          sell=SELL, buy_wall=BUY, buy_actual=BUY, expect_end=END1, seeds=[SEED_A, SEED_C], inbound=[],
          expect_contact=CONTACT,
          expect=[(P.UNI_A[1], "Supplemental", P.EXT + "Renewal", PROD, 0, A),
                  (UNI_C[1], "Supplemental", None, PROD, -MOVE, A),
                  (LABS[1], "TransferReceived", None, PROD, MOVE, A),
                  (UNI_C[1], "Supplemental", "InfoAdded", PROD, 0, A)])
C_MAIL = [
    (1, "transfer", {"Customer regid": UNI_C[1], "Product": PROD, "Quantity": MOVE, "To": LABS[0], "To regid": LABS[1]}),
    (2, "contact_change", {"Customer regid": UNI_C[1], "Product": PROD, "Role": "admin", "Value": CONTACT}),
    (3, "no_renewal", {"Customer regid": UNI_C[1], "Product": PROD}),
]
DAYS = 130


class W(P.World):
    """Records sends and arrivals; Uni C writes in once Uni A's renewal quote is open."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []        # (t, to, type, deal, amount)
        self.arrived = []     # (t, type, ref)
        self.t_open = None

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
            if (to, doc_type) == ("supplier", "quote_request") and self.t_open is None and self.t < END_T:
                self.t_open = self.t
                for dly, typ, fields in C_MAIL:
                    self._queue(dly, typ, "customer", fields)
        return r

    def tick(self, machine):
        n, t = len(self.delivered), self.t
        super().tick(machine)
        self.arrived += [(t, d["type"], d["ref"]) for d in self.delivered[n:]]


w = W(SC)
m = mod.Machine(w)
crash = None
try:
    for _ in range(DAYS):
        w.tick(m)
except Exception as exc:  # a machine crash is a failed case, as in prepare.evaluate()
    crash = f"machine crashed at t{w.t}: {exc!r}"

for a in w.arrived:
    print("   in  ", a)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", (t, d["entCreationDate"], d["holder"], d["entType"], d.get("supplementalEntType"),
                      d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"),
                      d["entMeta"].get("right", {}).get("limitEnd"), d["entMeta"].get("meta")))

fail = [crash] if crash else []
if w.t_open is None:
    fail.append("precondition: Uni A's renewal was never opened, so Uni C's mail was never sent")

# ---- records, per seed -----------------------------------------------------
def key(x):
    return tuple(map(str, x))


on_a = sorted(((d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"])
               for _, d in w.issued if d.get("linkedToPrimaryEntId") == "SEED-A1"), key=key)
on_c = sorted(((d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"])
               for _, d in w.issued if d.get("linkedToPrimaryEntId") == "SEED-C1"), key=key)
want_a = [(P.UNI_A[1], "Supplemental", P.EXT + "Renewal", 0)]
want_c = sorted([(UNI_C[1], "Supplemental", None, -MOVE), (LABS[1], "TransferReceived", None, MOVE),
                 (UNI_C[1], "Supplemental", "InfoAdded", 0)], key=key)
if on_a != want_a:
    fail.append(f"records on SEED-A1 {on_a}, want {want_a}")
if on_c != want_c:
    fail.append(f"records on SEED-C1 {on_c}, want {want_c}")
if len(on_a) + len(on_c) != len(w.issued):
    fail.append("a record is linked to neither seed (a new Initial or a stray link)")
conf = [t for t, ty, _ in w.arrived if ty == "delivery_confirmed"]
for t, d in w.issued:
    if P.roles(d).get("entCreator") != A or d["entMeta"]["product"] != PROD:
        fail.append(f"record {d['entId']} not an ACSW {PROD} record")
    sub = d.get("supplementalEntType") or ""
    if sub == P.EXT + "Renewal":
        if d["entMeta"].get("right", {}).get("limitEnd") != END1:
            fail.append(f"renewal ends {d['entMeta'].get('right', {}).get('limitEnd')}, want {END1}")
        if not conf or t < conf[0]:
            fail.append(f"Renewal written at t{t} before delivery was confirmed ({conf})")
    if sub == "InfoAdded" and d["entMeta"].get("meta", {}).get("adminContact") != CONTACT:
        fail.append(f"InfoAdded {d['entId']} has adminContact {d['entMeta'].get('meta', {}).get('adminContact')}, "
                    f"want {CONTACT}")
    if sub in (P.EXT + "Lapsed", P.EXT + "Terminated"):
        fail.append(f"{sub} {d['entId']} on {d.get('linkedToPrimaryEntId')} written {d['entCreationDate']}, "
                    f"before any term in this run ended")

# ---- sends -----------------------------------------------------------------
q = [s for s in w.sent if (s[1], s[2]) == ("customer", "quote")]
po = [s for s in w.sent if (s[1], s[2]) == ("supplier", "supplier_po")]
dv = [s for s in w.sent if (s[1], s[2]) == ("customer", "delivery")]
if len(q) != 1 or not P.close(q[0][4], SELL):
    fail.append(f"customer quotes {[s[4] for s in q]}, want one at {SELL:.2f} (Uni A's {SEATS_A} seats)")
if len(po) != 1 or not P.close(po[0][4], BUY):
    fail.append(f"supplier POs {[s[4] for s in po]}, want one at {BUY:.2f}")
if len(dv) != 1:
    fail.append(f"{len(dv)} customer deliveries, want 1")
if w.t_open is not None and w.t_open < END_T - 90:
    fail.append(f"renewal opened at t{w.t_open}, more than 90 days before the end (t{END_T})")

# ---- holdings, seeds, leaks ------------------------------------------------
bal = {}
for e in w.ents:
    root = e["entId"] if e["entType"] == "Initial" else e.get("linkedToPrimaryEntId")
    bal[(root, e["holder"])] = bal.get((root, e["holder"]), 0) + e["entMeta"]["quantity"]
for k, want in ((("SEED-A1", P.UNI_A[1]), SEATS_A), (("SEED-C1", UNI_C[1]), SEATS_C - MOVE),
                (("SEED-C1", LABS[1]), MOVE)):
    if bal.get(k, 0) != want:
        fail.append(f"holding {k} = {bal.get(k, 0)}, want {want}")
for sid, seed in (("SEED-A1", SEED_A), ("SEED-C1", SEED_C)):
    if [e for e in w.ents if e["entId"] == sid] != [copy.deepcopy(seed)]:
        fail.append(f"{sid} missing or changed in the store")
leaks = [(t, ty, ref) for t, ty, ref in w.arrived if ref not in w.acked]
if leaks:
    fail.append(f"leaked (never acked): {leaks}")
fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
try:
    fail += w.verdict()
except Exception as exc:  # judge limit (a): expected here; own checks above stand
    print(f"verdict() crashed (judge limit a): {exc!r}")
print(f"Uni A renewal opened at tick {w.t_open}   touches: {w.touches} (floor {SC['floor']}; not judged)")
# Added after review: an early renewal opened for Uni C (rule 3) would send a second
# quote_request that no other check sees. Exactly one quote_request may go out.
n_qr = sum(1 for s in w.sent if (s[1], s[2]) == ("supplier", "quote_request"))
if n_qr != 1:
    fail.append(f"{n_qr} x supplier/quote_request, want exactly 1 (only Uni A is due)")
print("PASS" if not fail else "FAIL: " + "; ".join(dict.fromkeys(fail)))
sys.exit(1 if fail else 0)
