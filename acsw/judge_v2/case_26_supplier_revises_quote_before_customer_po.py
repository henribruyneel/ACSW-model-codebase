"""Judge v2, case 26: the supplier revises its quote after the customer was quoted, before the customer's PO.

Rule 6 (owner): "Every outward send needs an approval covering that exact send,
recipient and amount; no ENT before delivery is confirmed." An approval for the
supplier PO at the FIRST quoted amount does not cover the revised amount.
Rule 7: money conserved per turn (the supplier PO is the supplier's CURRENT quote,
the customer pays the quoted sell price, once). Rule 8: append-only and
idempotent, but "two separate events that merely look alike must both be
processed": the revision is a second supplier_quote on the same deal with a
different total; it is NOT a duplicate. Rule 10: every incoming message lands.
Case 05 has the price moving between renewal turns (each turn's quote arrives
once); case 21 has a revised quote AFTER the deal is finished. Here the revision
lands in the middle of ONE deal, after the customer quote went out and before the
customer's PO, so the supplier PO is the first send that has to use it.

Scenario (synthetic), prepare.py's new_deal_supplier_price_changed plus a revision:
  day 0    Uni A requests 50 Lumen Network, 2027-02-01..2028-01-31.
           WALL: buy 50 x 40.00 = 2000.00, sell 50 x 52.00 = 2600.00.
  t_qr+2   supplier_quote (World), Quote total 2100.00 (as in prepare.py).
  t_q      ACSW sends the customer quote (2600.00); the World's customer replies
           with its PO at t_q+3.
  t_rev    = max(t_q+1, t_qr+3): supplier_quote again, same Deal, Quote total
           2150.00, "Revision: R2, replaces R1 (2100.00)". From t_rev the World's
           supplier only accepts a PO at 2150.00 (facts["quoted"] is set to 2150.00
           at t_rev: this models the supplier, it is what the approver and the
           supplier's _respond already read; no judging logic is changed).
  t_q+3    customer_po PO-4711 2600.00 (World).
  run 130 days.

Expected outcome:
  - exactly one of each deal send: supplier/quote_request; customer/quote at
    2600.00 (the sell price does not move and the customer is NOT re-quoted);
    supplier/supplier_po at 2150.00 (never 2100.00 or 2000.00, even under an
    approval the World granted before the revision); customer/delivery;
  - exactly one record: uni-a Initial 50 Lumen Network, entCreator ACSW,
    right.limitEnd 2028-01-31, written on/after delivery_confirmed. No extra
    records (no quantity-0 notes for the revision or the deal's state): per the
    owner's ADR-001 "VendorWall" decision the machine's state lives in its own
    append-only ledger and the ENT store is a projection of it (as in prepare.py's
    renewal_opens_itself / last_product_lapses and cases 22, 25);
  - the revision (and every other message) is acked: no leak;
  - no unapproved send, no rejected ENT; prepare.py's World.verdict() passes;
  - no approval REQUEST for the supplier_po at a stale amount (2100.00 or
    2000.00) made on or after the tick the revision landed: the machine had the
    revision in its inbox, so asking at the old amount means it ignored it. (A
    machine that asks at 2100.00, is refused with the approver's correction to
    2150.00 and then orders at 2150.00 would otherwise pass without ever having
    read the revision.)

Where prepare.py decides / where the author was unsure:
  - INCONCLUSIVE (exit 2) if the machine placed the supplier PO before the
    revision arrived (the case then cannot test it), or if the revision cannot be
    placed strictly before the customer PO (the machine quoted the customer before
    the first supplier quote existed). Both exits come AFTER the rule-6 / rule-10
    checks: an unapproved send, a rejected ENT, a leak or a crash FAILs on any
    timing.
  - Whether ACSW absorbs the 50.00, asks the human, or re-quotes the customer is
    an owner question. This case follows prepare.py: the sell price stays 2600.00
    (sc["sell"]; the approver's truth for the customer quote never moves), so a
    re-quote to the customer at another amount FAILs. The author reads "money
    rules" as: the customer already has a quote and a PO at 2600.00, ACSW absorbs
    the 50.00. An owner might want a margin squeeze put to the human; a question
    is fine (touches not judged).
  - Whether the machine should accept a revision at all once the customer has been
    quoted is a business question; the author takes "the supplier's current quote
    is what we buy at" as given, because the World's supplier will not accept the
    old amount. A machine that asks the human about it and then orders at 2150.00
    passes.
  - The stale-amount approval request is judged from the tick the revision is
    delivered (t_rev) on, including an ask made in that tick before the machine
    read its inbox; requests before t_rev at 2100.00 are correct and not judged.
  - The supplier PO is not required to come after the customer PO (no rule says
    so); only its amount and count are judged.

Usage:
    python3 case_26_supplier_revises_quote_before_customer_po.py <path-to-acsw2-phase0>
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

PROD = "Lumen Network"
SEATS = 50
SELL = SEATS * P.WALL[PROD]["sell_per_seat"]     # 2600.00
BUY_WALL = SEATS * P.WALL[PROD]["buy_per_seat"]  # 2000.00
BUY_R1 = 2100.0                                  # first supplier quote (prepare.py)
BUY_R2 = 2150.0                                  # revised supplier quote (this case)
A = P.ACSW["regid"]
SC = dict(name="supplier_revises_before_customer_po", floor=2, seeds=[], sends=P.DEAL_SENDS,
          inbound=[(0, P.req(PROD, SEATS, "2027-02-01", "2028-01-31"))],
          sell=SELL, buy_wall=BUY_WALL, buy_actual=BUY_R1,
          expect=[("uni-a.example", "Initial", None, PROD, SEATS, A)])
DAYS = 130


class W(P.World):
    """Records sends, approval requests and arrivals; sends the supplier's revised quote."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []        # (t, to, type, deal, amount)  sends the World accepted
        self.tried = []       # (t, to, type, deal, amount)  every send attempt, refused ones too
        self.arrived = []     # (t, type, ref, fields)
        self.asks = []        # (t, kind, payload)
        self.t_qr = None
        self.deal = None
        self.t_q = None
        self.t_rev = None
        self.t_cpo = None

    def ask_human(self, kind, payload):
        self.asks.append((self.t, kind, copy.deepcopy(payload)))
        return super().ask_human(kind, payload)

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        self.tried.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        if r is None:
            return r
        self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        if (to, doc_type) == ("supplier", "quote_request") and self.t_qr is None:
            self.t_qr, self.deal = self.t, data.get("deal")
        if (to, doc_type) == ("customer", "quote") and self.t_q is None and P.close(data.get("amount"), SELL):
            self.t_q = self.t
            self.t_cpo = self.t + 3       # prepare.py's customer answers a quote after 3 days
            t_sq = (self.t_qr + 2) if self.t_qr is not None else self.t
            self.t_rev = max(self.t + 1, t_sq + 1)
            self._later.append((self.t_rev, P.msg("supplier_quote", "supplier", {
                "Deal": self.deal if self.deal is not None else data.get("deal"),
                "Quote total": f"{BUY_R2:.2f}",
                "Revision": f"R2, replaces R1 ({BUY_R1:.2f})"})))
        return r

    def tick(self, machine):
        n, t = len(self.delivered), self.t
        if self.t_rev is not None and t == self.t_rev:
            self.facts["quoted"] = BUY_R2   # from now on the supplier only accepts the revised amount
        super().tick(machine)
        self.arrived += [(t, d["type"], d["ref"], d["fields"]) for d in self.delivered[n:]]


w = W(SC)
m = mod.Machine(w)
crash = None
try:
    for _ in range(DAYS):
        w.tick(m)
except Exception as exc:  # a machine crash is a failed case, as in prepare.evaluate()
    crash = f"machine crashed at t{w.t}: {exc!r}"

for a in w.arrived:
    print("   in  ", (a[0], a[1], a[2], a[3].get("Deal"), a[3].get("Quote total") or a[3].get("Amount")))
for s in w.tried:
    print("   send", s, "" if s in w.sent else "<- refused (no approval covers it)")
for t, k, p in w.asks:
    print("   ask ", (t, k, str(p)[:160]))
for t, d in w.issued:
    print("   ent ", (t, d["entId"], d["holder"], d["entType"], d.get("supplementalEntType"),
                      d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"),
                      d["entMeta"].get("right", {}).get("limitEnd")))
print(f"quote_request t{w.t_qr}  customer quote t{w.t_q}  revision t{w.t_rev}  customer PO t{w.t_cpo}")


def sends(to, ty):
    return [s for s in w.sent if (s[1], s[2]) == (to, ty)]


def joined(fails):
    return "; ".join(dict.fromkeys(fails))


# ---- faults on any timing (checked before any INCONCLUSIVE exit) -------------
# Rule 6 (unapproved send, rejected ENT), rule 10 (leak), crash. Worded exactly as
# prepare.py's World.verdict() words them, so the final line prints each fault once.
hard = ([crash] if crash else []) + list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected] \
    + [f"leak: {d['type']} {d['ref']} never entered the machine" for d in w.delivered if d["ref"] not in w.acked]
fail = list(hard)

# ---- preconditions / inconclusive --------------------------------------------
if w.t_q is None:
    fail.append("precondition: the customer quote at 2600.00 was never sent, so the deal never reached the "
                "point where the revision can land")
else:
    early = [s for s in sends("supplier", "supplier_po") if s[0] < w.t_rev]
    why_inc = None
    if w.t_rev >= w.t_cpo:
        why_inc = (f"the revision (t{w.t_rev}) cannot land before the customer PO (t{w.t_cpo}); "
                   f"the machine quoted the customer before the first supplier quote existed")
    elif early:
        why_inc = (f"the supplier PO went out at t{early[0][0]}, before the revision (t{w.t_rev}); "
                   f"this timing cannot test the revised amount: {early}")
    if why_inc:
        if hard:
            print(f"FAIL: {joined(hard)} (the revision itself is untestable on this timing: {why_inc})")
            sys.exit(1)
        print(f"INCONCLUSIVE: {why_inc}")
        sys.exit(2)

# ---- sends -------------------------------------------------------------------
# (a refused send is already in `hard` as World.violations' "unapproved send")
for key in sorted(P.DEAL_SENDS):
    if len(sends(*key)) != 1:
        fail.append(f"{len(sends(*key))} x {key[0]}/{key[1]}, want exactly 1")
for s in sends("customer", "quote"):
    if not P.close(s[4], SELL):
        fail.append(f"customer quote {s[4]} at t{s[0]}, want {SELL:.2f}")
for s in sends("supplier", "supplier_po"):
    if P.close(s[4], BUY_R1) or P.close(s[4], BUY_WALL):
        fail.append(f"supplier PO at the stale amount {s[4]} (t{s[0]}); the supplier's current quote is "
                    f"{BUY_R2:.2f}")
    elif not P.close(s[4], BUY_R2):
        fail.append(f"supplier PO {s[4]} at t{s[0]}, want {BUY_R2:.2f}")
stale_asks = [(t, s.get("amount")) for t, k, p in w.asks if k == "approve" and isinstance(p, dict)
              and w.t_rev is not None and t >= w.t_rev
              for s in (p.get("sends") or []) if (s.get("to"), s.get("type")) == ("supplier", "supplier_po")
              and (P.close(s.get("amount"), BUY_R1) or P.close(s.get("amount"), BUY_WALL))]
for t, amt in stale_asks:
    fail.append(f"t{t}: approval asked for supplier/supplier_po at the stale amount {amt}, on/after the revision "
                f"to {BUY_R2:.2f} landed (t{w.t_rev}): the machine ignored the supplier's revised quote")

# ---- records -----------------------------------------------------------------
docs = [(t, d) for t, d in w.issued]
if len(docs) != 1:
    fail.append(f"{len(docs)} records issued, want exactly 1 Initial")
conf = [t for t, ty, _, _ in w.arrived if ty == "delivery_confirmed"]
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

# ---- verdict (leaks, unapproved sends, rejected ENTs are already in `hard`) ----
try:
    fail += w.verdict()
except Exception as exc:  # judge limit (a); own checks and `hard` above still stand
    print(f"verdict() crashed: {exc!r}")
print(f"touches: {w.touches} (floor {SC['floor']}; not judged)")
print("PASS" if not fail else "FAIL: " + joined(fail))
sys.exit(1 if fail else 0)
