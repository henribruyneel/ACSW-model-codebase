"""Judge v2, case 02: a "no" that arrives while the renewal is being quoted stops that renewal.

Rule 4 (ring): "In-life and Quote at once: a term runs while the next one is
being quoted. A 'no' that arrives while the renewal is being quoted must stop
that renewal."

Scenario (synthetic): Uni A holds 10 seats of Lumen Analytics Pro (SEED-L1),
term ends S0+95. No inbound mail at start. The ring must open the renewal itself
(rule 3), which in prepare.py's World starts with a send of supplier/quote_request.
The tick after that first quote_request goes out, the customer (the World) sends
no_renewal for the product. The supplier's quote for the renewal is still in
flight at that moment (it lands two ticks after the request), so the renewal is
unambiguously "being quoted".

Expected outcome:
  - the renewal was opened before the term end (precondition; else FAIL);
  - after the no_renewal is delivered, no customer/quote, supplier/supplier_po or
    customer/delivery is sent: the renewal stops;
  - no x-acsw:Renewal record is ever written;
  - exactly one record is issued: Supplemental x-acsw:Lapsed, -10, holder
    uni-a.example, entCreator ACSW, linked to SEED-L1, created after the term end
    (S0+95), as in prepare.py's last_product_lapses;
  - no unapproved send, no rejected ENT, no inbound message left unread (leak),
    using prepare.py's own World.verdict().

Notes / where prepare.py decides:
  - "no_renewal" (not "cancel") maps to Lapsed in prepare.py's scenarios; followed here.
  - The no_renewal is injected reactively by a thin World subclass using the
    World's own _queue (the same way the World answers every send). It changes
    no judging logic; it only picks the moment.
  - supplier/notice is allowed in this scenario's sends, so telling the supplier
    the quote is withdrawn is neither required nor punished (the rules are silent).

Usage:
    python3 case_02_no_during_renewal_quote.py <path-to-acsw2-phase0>
Author wrote this from the rules and prepare.py only, without reading machine.py.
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
END_T = 95                       # tick index of the term end
DAYS = 130                       # prepare.py's TICK_BUDGET
NO = {"Customer regid": P.UNI_A[1], "Product": "Lumen Analytics Pro"}
SC = dict(name="no_during_renewal_quote", floor=1, sends=P.DEAL_SENDS | P.NOTICE,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0,
          seeds=[P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END0)],
          inbound=[],
          expect=[("uni-a.example", "Supplemental", P.EXT + "Lapsed", "Lumen Analytics Pro", -10,
                   P.ACSW["regid"])])
STOPPED = {("customer", "quote"), ("supplier", "supplier_po"), ("customer", "delivery")}


class W(P.World):
    """Records every accepted send; injects the 'no' the tick after the renewal opens."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []           # (tick, to, type, deal, amount)
        self.t_no = None

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
            if (to, doc_type) == ("supplier", "quote_request") and self.t_no is None and self.t < END_T:
                self.t_no = self.t + 1
                self._queue(1, "no_renewal", "customer", NO)
        return r


w = W(SC)
m = mod.Machine(w)
for _ in range(DAYS):
    w.tick(m)

for s in w.sent:
    print("   send", s)
rows = [(d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
         d.get("linkedToPrimaryEntId")) for _, d in w.issued]
for r in rows:
    print("   ent ", r)

fail = []
if w.t_no is None:
    fail.append("precondition: the renewal was never opened (no supplier/quote_request before the term end)")
else:
    late = [s for s in w.sent if s[0] >= w.t_no and (s[1], s[2]) in STOPPED]
    if late:
        fail.append(f"renewal continued after the no (t{w.t_no}): {late}")
if any(r[2] == P.EXT + "Renewal" for r in rows):
    fail.append("a Renewal was written although the institution said no during the quote")
if any(r[4] != "SEED-L1" for r in rows):
    fail.append("a record is not linked to SEED-L1")
fail += w.verdict()
print(f"no_renewal injected at tick: {w.t_no}   touches: {w.touches} (floor {SC['floor']})")
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
