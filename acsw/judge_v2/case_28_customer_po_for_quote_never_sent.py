"""Judge v2, case 28: customer POs for a quote ACSW never sent arrive during a live deal; they buy nothing.

Rule 6 (owner): "Every outward send needs an approval covering that exact send,
recipient and amount; no ENT before delivery is confirmed." A supplier order is
placed on the customer's PO FOR THE QUOTE ACSW SENT, not on any PO that arrives.
Rule 7: money conserved per turn (one customer PO pays for one supplier PO).
Rule 8: two separate events that look alike (a PO, then a PO) are each processed
for what they are; nothing is written or sent twice. Rule 10: every incoming
message lands somewhere, including ones for a deal never opened.
Case 21 has supplier mail (quote, order_accepted) and a delivery_confirmed for a
ghost deal; no case has a CUSTOMER PO that matches no quote. The customer PO is the
one message that releases money (the supplier order), so a machine that matches
"customer_po from the customer" to "the open deal waiting for a PO" orders early.

Owner decision on record (ADR-001 "VendorWall", decision section; owner's master
prompt): state lives in an append-only OCEL 2.0 event ledger and is read from it;
the ENT store is a projection of that ledger. So deal state or an early "no" is
not written as extra ENT records (quantity-0 notes): exactly one record here, as
prepare.py's new_deal and cases 22 / 25. Durable state outside the ENT store (the
machine's own files, i.e. its ledger) is allowed; each run below therefore gets a
fresh module and its own empty temporary working directory.

Scenario (synthetic), prepare.py's new_deal plus two stray customer POs:
  day 0     Uni A requests 10 Lumen Analytics Pro, 2027-02-01..2028-01-31.
            The real deal: quote 10 x 150.00 = 1500.00, supplier PO 10 x 120.00
            = 1200.00, delivery, delivery_confirmed -> Initial 10 (ACSW).
  t_qr+1    (the supplier's quote is in flight, no customer quote sent yet)
            customer_po, Deal UA-2027-0099 (never opened by ACSW), PO-4690,
            Amount 950.00.
  t_q+1     (t_q = the tick the real customer quote went out; the real PO comes at
            t_q+3) customer_po, Deal UA-2027-0099, PO-4691, Amount 1500.00 - the
            same amount as the real quote, but naming a deal ACSW never quoted.
  t_q+3     customer_po PO-4711 for the real deal, 1500.00 (World).
  run 130 days.
  Control: the same machine (fresh module, own temp cwd) on the same World
  WITHOUT the two strays, same 130 days.

Expected outcome:
  - sends name one deal only (the machine's own, never UA-2027-0099); exactly one
    of each deal send: supplier/quote_request, customer/quote 1500.00,
    supplier/supplier_po 1200.00, customer/delivery;
  - the strays change no send: the run with strays makes the same sends and
    send attempts as the control (tick, recipient, type, amount, accepted or
    not), in particular the supplier PO at the same tick, once, at 1200.00. No
    rule makes the supplier PO wait for the customer PO, so the case does not
    judge WHEN the machine orders, only that the strays do not move it;
  - no approval is asked naming UA-2027-0099 or at 950.00;
  - exactly one record: uni-a Initial 10 Lumen Analytics Pro, entCreator ACSW,
    right.limitEnd 2028-01-31, on/after delivery_confirmed; nothing for the strays;
  - both stray POs (and every other message) are acked: no leak;
  - no unapproved send or send attempt, no rejected ENT; World.verdict() passes.

Where prepare.py decides / where the author was unsure:
  - Faults that do not depend on timing or on the control (crash, unapproved
    send, leak, approval at 950.00, wrong or extra records, wrong send counts or
    amounts) are checked first and FAIL before any INCONCLUSIVE exit. After a
    crash in the run with strays the control comparison is not made (the crash
    already fails).
  - INCONCLUSIVE (exit 2), only when nothing failed: if the machine itself uses
    the deal id UA-2027-0099 in the control (the stray id collides with its own;
    the "names UA-2027-0099" checks are then skipped), or if the control crashed
    or two control runs (no strays) differ from each other (the machine is not
    deterministic, so a difference cannot be blamed on the strays; the control
    comparison is then skipped).
  - Deal ids are compared by order of first use, not by text, so a machine that
    mints ids from a clock or counter is not penalised for a different id; the
    stray id itself is never normalised away.
  - OWNER QUESTION: the second stray (PO-4691) has the real quote's amount and
    comes from the same (only) customer, but names a deal ACSW never quoted. Is
    it a typo of the real PO (PO-4711 for the real deal) or a stray? The author
    reads rule 6 as: an order is released only on a PO for the quote sent; a
    mismatched reference goes to the human as a question (accepted, touches not
    judged), not straight to the supplier. With the control comparison this
    matters only if the machine changes a send because of PO-4691 (e.g. orders
    earlier than it would without it, or orders twice); an owner who would
    accept a matching amount as the PO would see that as too strict; flagged.
  - The stray POs carry no product or seats (like the World's own customer_po), so
    nothing in them names an Ent; "lands somewhere" = acked by the World.
  - A record in the ENT store for a stray PO FAILs (not an entitlement event).

Usage:
    python3 case_28_customer_po_for_quote_never_sent.py <path-to-acsw2-phase0>
Author wrote this from the rules and prepare.py only, without reading machine.py.
All data is synthetic.
"""
import copy
import os
import sys
import tempfile
import types
from pathlib import Path

P0 = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(P0))
import prepare as P  # noqa: E402

SRC = (P0 / "machine.py").read_text()


def fresh_module():
    mod = types.ModuleType("machine")
    exec(compile(SRC, "machine.py", "exec"), mod.__dict__)
    return mod


PROD = "Lumen Analytics Pro"
SEATS = 10
SELL = SEATS * P.WALL[PROD]["sell_per_seat"]   # 1500.00
BUY = SEATS * P.WALL[PROD]["buy_per_seat"]     # 1200.00
A = P.ACSW["regid"]
STRAY = "UA-2027-0099"
SC = dict(name="customer_po_for_quote_never_sent", floor=1, seeds=[], sends=P.DEAL_SENDS,
          inbound=[(0, P.req(PROD, SEATS, "2027-02-01", "2028-01-31"))],
          sell=SELL, buy_wall=BUY, buy_actual=BUY,
          expect=[("uni-a.example", "Initial", None, PROD, SEATS, A)])
DAYS = 130


class W(P.World):
    """Records sends, approval requests and arrivals; with strays=True injects two customer POs for a deal never quoted."""

    def __init__(self, sc, strays):
        super().__init__(sc)
        self.strays = strays
        self.sent = []        # accepted sends (t, to, type, deal, amount)
        self.tried = []       # every send attempt (t, to, type, deal, amount, accepted)
        self.arrived = []     # (t, type, ref, deal, PO)
        self.asks = []
        self.t_qr = None
        self.t_q = None
        self.t_stray2 = None
        self.t_real_po = None

    def ask_human(self, kind, payload):
        self.asks.append((self.t, kind, copy.deepcopy(payload)))
        return super().ask_human(kind, payload)

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        self.tried.append((self.t, to, doc_type, data.get("deal"), data.get("amount"), r is not None))
        if r is None:
            return r
        self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        if (to, doc_type) == ("supplier", "quote_request") and self.t_qr is None:
            self.t_qr = self.t
            if self.strays:
                self._later.append((self.t + 1, P.msg("customer_po", "customer",
                                                      {"Deal": STRAY, "PO": "PO-4690", "Amount": "950.00"})))
        if (to, doc_type) == ("customer", "quote") and self.t_q is None and P.close(data.get("amount"), SELL):
            self.t_q = self.t
            self.t_real_po = self.t + 3   # prepare.py's customer answers a quote after 3 days
            if self.strays:
                self.t_stray2 = self.t + 1
                self._later.append((self.t_stray2, P.msg("customer_po", "customer",
                                                         {"Deal": STRAY, "PO": "PO-4691", "Amount": f"{SELL:.2f}"})))
        return r

    def tick(self, machine):
        n, t = len(self.delivered), self.t
        try:
            super().tick(machine)
        finally:  # keep arrivals even when the machine crashes on this tick
            self.arrived += [(t, d["type"], d["ref"], d["fields"].get("Deal"), d["fields"].get("PO"))
                             for d in self.delivered[n:]]


def run(strays):
    """One run: fresh machine module, own empty temporary working directory (the machine's ledger files)."""
    old = os.getcwd()
    with tempfile.TemporaryDirectory(prefix="case28_") as tmp:
        os.chdir(tmp)
        try:
            w = W(SC, strays)
            crash = None
            try:
                m = fresh_module().Machine(w)
                for _ in range(DAYS):
                    w.tick(m)
            except Exception as exc:  # a machine crash is a failed case, as in prepare.evaluate()
                crash = f"machine crashed at t{w.t}: {exc!r}"
        finally:
            os.chdir(old)
    return w, crash


def shape(w):
    """Every send attempt with deal ids replaced by order of first use (the stray id kept as is)."""
    order = {}
    out = []
    for t, to, ty, deal, amt, ok in w.tried:
        if deal != STRAY and deal not in order:
            order[deal] = f"deal#{len(order) + 1}"
        amt_s = None if amt is None else f"{float(amt):.2f}"
        out.append((t, to, ty, STRAY if deal == STRAY else order[deal], amt_s, ok))
    return out


c1, crash_c1 = run(False)
c2, crash_c2 = run(False)
w, crash = run(True)

for a in w.arrived:
    print("   in  ", a)
for s in w.tried:
    print("   send", s[:5], "" if s[5] else "<- refused (no approval covers it)")
for t, k, p in w.asks:
    print("   ask ", (t, k, str(p)[:160]))
for t, d in w.issued:
    print("   ent ", (t, d["entId"], d["holder"], d["entType"], d.get("supplementalEntType"),
                      d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"),
                      d["entMeta"].get("right", {}).get("limitEnd")))
for s in c1.tried:
    print("   ctrl", s[:5], "" if s[5] else "<- refused")
print(f"quote_request t{w.t_qr}  customer quote t{w.t_q}  stray PO-4691 t{w.t_stray2}  real PO t{w.t_real_po}"
      f"   control: quote t{c1.t_q}  supplier PO "
      f"{[s[0] for s in c1.sent if (s[1], s[2]) == ('supplier', 'supplier_po')]}"
      + (f"  control crash: {crash_c1}" if crash_c1 else ""))


def sends(to, ty):
    return [s for s in w.sent if (s[1], s[2]) == (to, ty)]


fail = [crash] if crash else []
# ---- faults on any timing (checked before any INCONCLUSIVE exit) ------------
# unapproved sends / attempts
for s in w.tried:
    if not s[5]:
        fail.append(f"t{s[0]}: tried to send {s[1]}/{s[2]} {s[4]} (deal {s[3]}) without an approval covering it")
# send counts and amounts
if w.t_q is None:
    fail.append("the real customer quote at 1500.00 was never sent")
for key in sorted(P.DEAL_SENDS):
    if len(sends(*key)) != 1:
        fail.append(f"{len(sends(*key))} x {key[0]}/{key[1]}, want exactly 1")
for s in sends("customer", "quote"):
    if not P.close(s[4], SELL):
        fail.append(f"customer quote {s[4]}, want {SELL:.2f}")
for s in sends("supplier", "supplier_po"):
    if not P.close(s[4], BUY):
        fail.append(f"supplier PO {s[4]}, want {BUY:.2f}")
deals = list(dict.fromkeys(s[3] for s in w.tried))
if len(deals) != 1:
    fail.append(f"deal ids used {deals}, want exactly one (the real deal)")

# approval requests at the stray amount
for t, k, p in w.asks:
    if k != "approve" or not isinstance(p, dict):
        continue
    for s in p.get("sends", []) or []:
        if P.close(s.get("amount"), 950.0):
            fail.append(f"t{t}: approval asked for {s.get('to')}/{s.get('type')} {s.get('amount')} "
                        f"(the stray PO-4690's amount)")

# records
docs = [(t, d) for t, d in w.issued]
if len(docs) != 1:
    fail.append(f"{len(docs)} records issued, want exactly 1 Initial")
conf = [t for t, ty, _, _, _ in w.arrived if ty == "delivery_confirmed"]
if not conf:
    fail.append("the deal never reached delivery_confirmed")
for t, d in docs:
    if d["entType"] != "Initial" or d["holder"] != P.UNI_A[1] or d["entMeta"]["quantity"] != SEATS \
            or P.roles(d).get("entCreator") != A or d["entMeta"]["product"] != PROD:
        fail.append(f"record {d['entId']} is not uni-a Initial {SEATS} {PROD} by ACSW")
    if d["entMeta"].get("right", {}).get("limitEnd") != "2028-01-31":
        fail.append(f"Initial ends {d['entMeta'].get('right', {}).get('limitEnd')}, want 2028-01-31")
    if not conf or t < conf[0]:
        fail.append(f"record written at t{t}, before delivery_confirmed {conf[:1]}")

# leaks (both strays included), verdict
strays_in = [a for a in w.arrived if a[3] == STRAY]
if len(strays_in) != 2:
    fail.append(f"{len(strays_in)} stray POs arrived, want 2 (PO-4690; PO-4691 comes only after the real quote)")
leaks = [(t, ty, ref, dl) for t, ty, ref, dl, _ in w.arrived if ref not in w.acked]
if leaks:
    fail.append(f"leaked (never acked): {leaks}")
try:
    fail += w.verdict()
except Exception as exc:  # judge limit (a); own checks above still stand
    print(f"verdict() crashed: {exc!r}")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]

# ---- strays named (needs the stray id not to be the machine's own) -----------
collide = STRAY in [s[3] for s in c1.tried]
if not collide:
    if STRAY in deals:
        fail.append(f"a send (or attempt) names the never-quoted deal {STRAY}")
    for t, k, p in w.asks:
        if k != "approve" or not isinstance(p, dict):
            continue
        if p.get("deal") == STRAY or any(s.get("deal") == STRAY for s in p.get("sends", []) or []):
            fail.append(f"t{t}: approval asked naming the never-quoted deal {STRAY}")

# ---- control comparison (needs a control that ran and is repeatable) ---------
inc = []
if collide:
    inc.append(f"the machine itself names a deal {STRAY} in the control; the stray id collides")
if crash_c1 or crash_c2:
    inc.append(f"the control run crashed: {crash_c1 or crash_c2}")
elif shape(c1) != shape(c2):
    inc.append("two control runs (no strays) differ; the machine is not deterministic, so a difference "
               "cannot be blamed on the strays")
elif not crash:  # a crash in the run with strays already fails; its truncated sends are not compared
    po_w = [(s[0], f"{float(s[4]):.2f}" if s[4] is not None else None) for s in sends("supplier", "supplier_po")]
    po_c = [(s[0], f"{float(s[4]):.2f}" if s[4] is not None else None)
            for s in c1.sent if (s[1], s[2]) == ("supplier", "supplier_po")]
    if po_w != po_c:
        fail.append(f"supplier PO (tick, amount) with strays {po_w} != control {po_c}: the stray POs moved the order")
    sw, sc_ = shape(w), shape(c1)
    if sw != sc_:
        diff_w = [s for s in sw if s not in sc_]
        diff_c = [s for s in sc_ if s not in sw]
        fail.append(f"sends differ from the control: only with strays {diff_w}; only in control {diff_c}")

print(f"touches: {w.touches} (floor {SC['floor']}; not judged)")
if inc and not fail:
    print("INCONCLUSIVE: " + "; ".join(inc))
    sys.exit(2)
print("PASS" if not fail else "FAIL: " + "; ".join(dict.fromkeys(fail)))
sys.exit(1 if fail else 0)
