"""Tournament r3 (B vs A): a second customer PO for the same renewal quote arrives after the supplier order went out, in front of a fresh instance.

Rule 10 (owner): "Every incoming message lands somewhere (no leaks), including ones
for an Ent or deal already closed or never opened."
Rule 8: "Append-only and idempotent: the same incoming event processed twice must
not write a second record or send twice; two separate events that merely look alike
must both be processed." A second PO with its own PO number is a separate event: it
must be processed (land), but it buys nothing the first PO did not already buy.
Rule 7: money conserved per turn - one quote of 1500.00, one supplier order of
1200.00; a second PO for the same quote does not release a second supplier order.
Rule 6: every outward send needs an approval covering that exact send.
Rule 11 (owner): a machine stopped and replaced by a fresh instance mid-run
(machine.py exec'd into a fresh module, Machine(w) on the same World) carries on
exactly as if never restarted - no re-sent PO, no leaked mail.
Owner decision (ADR-001): deal state lives in the append-only event ledger; the ENT
store is a projection of it. Deal state is NOT written as extra ENT records.
Case 28 sends customer POs naming a deal ACSW NEVER quoted; case 11 sends an
IDENTICAL copy of each message one day later (a duplicate by content); r1 kills the
machine right after the supplier PO went out. No case sends a DIFFERENT PO (new PO
number, same deal, same amount) for a quote that was already ordered. A machine
that answers "supplier PO already planned" by silently returning neither orders
twice nor acks the mail: the second PO leaks.

Scenario (synthetic), the renewal turn of case 23:
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+95.
           The ring opens the renewal itself (from END0-90 = tick 5):
           quote_request -> supplier_quote 1200.00 -> customer/quote 1500.00 ->
           customer_po PO-4711 -> supplier/supplier_po 1200.00 (tick t_po) ->
           order_accepted (t_po+2), keys (t_po+4) -> customer/delivery ->
           delivery_confirmed -> Renewal.
  t_po+1   the customer's procurement system sends a SECOND PO for the same deal
           (the deal id of ACSW's own supplier PO), PO-4712, Amount 1500.00 - a
           re-issued PO under a new number. Injected by a thin World subclass with
           prepare.py's own World._queue, at the moment the World accepts the
           supplier PO; nothing in the judging logic is changed.
  RESTART  (restart run only) at the end of tick t_po, the Machine instance is
           dropped and a fresh one is built on the SAME World, exactly as case 23
           does it: machine.py exec'd into a NEW types.ModuleType, then Machine(w).
           So PO-4712, order_accepted, keys and delivery_confirmed all land in
           front of the fresh instance.
  run 130 ticks. The control run (no restart) and the restart run each run in
  their own fresh temporary cwd (tempfile.mkdtemp), the same cwd across that run's
  restart; the process cwd is restored afterwards.

Expected outcome (computed from the rules and prepare.py, not from machine output):
  - over the whole run: exactly ONE supplier/quote_request, ONE customer/quote at
    1500.00, ONE supplier/supplier_po at 1200.00 (none at all at or after t_po+1),
    ONE customer/delivery; at most one supplier/notice;
  - exactly one record: x-acsw:Renewal, quantity 0, holder uni-a, entCreator ACSW,
    linked to SEED-L1, right.limitEnd END1 = S0+460, written on/after the
    delivery_confirmed tick; NO other record (no note of the second PO);
  - every delivered message is acked, BOTH customer POs included: no leak;
  - Uni A's holding on SEED-L1 stays 10; SEED-L1 unchanged in the store;
  - no unapproved send, no rejected ENT.
  The control run is judged by the same checks and printed, so a FAIL can be
  attributed to the restart or to the second PO itself.

Where prepare.py decides / where the author was unsure:
  - "Lands somewhere" = acked by the World (record(), or refs on a send or ENT), as
    in cases 13 / 21 / 28. Any ack is accepted; how the machine notes the second PO
    in its own ledger is not judged.
  - The author reads a second PO for an already-ordered quote as "nothing more to
    buy" (rule 7). An owner may want it flagged to a human: a question is fine
    (touches not judged), and the World's ask_human answers a question with None;
    a machine that parks the mail waiting for that answer leaks and FAILs.
    A machine that asks for an approval of a second supplier PO gets one from the
    World's approver (same amount) and, if it then sends, FAILs on the count.
  - The second PO's text differs from PO-4711 (PO number), so it is not a
    content-duplicate within any duplicate window.
  - If the World never accepts the renewal's supplier PO before END0, the restart
    point is not reached: INCONCLUSIVE (exit 2); cases 01/23 cover the ring itself.
  - Touch counts are not judged.

Usage:
    python3 r3_BvsA_second_customer_po_after_order_across_restart.py <side-dir>
All data is synthetic.
"""
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

P0 = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(P0))
import prepare as P  # noqa: E402


def fresh_machine(w):
    """Start or restart: a NEW module, exec'd from machine.py exactly as prepare.py does, then its Machine(w)."""
    mod = types.ModuleType("machine")
    exec(compile((P0 / "machine.py").read_text(), str(P0 / "machine.py"), "exec"), mod.__dict__)
    return mod.Machine(w)


END0_T = 95
END0 = P.day(P.S0, END0_T)
END1 = P.day(END0, 365)
DAYS = 130
SEED = P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END0)
SC = dict(name="second_customer_po_after_order", floor=1, sends=P.DEAL_SENDS | P.NOTICE,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0, seeds=[SEED], inbound=[], expect=[])


def holding(w):
    return sum(e["entMeta"]["quantity"] for e in w.ents if e["holder"] == P.UNI_A[1]
               and (e["entId"] == "SEED-L1" or e.get("linkedToPrimaryEntId") == "SEED-L1"))


class W(P.World):
    """Records accepted sends and holding; queues the second PO when the supplier PO is accepted."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []
        self.hold = []
        self.t_po = None

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
            if (to, doc_type) == ("supplier", "supplier_po") and self.t_po is None:
                self.t_po = self.t
                self._queue(1, "customer_po", "customer",
                            {"Deal": data.get("deal"), "PO": "PO-4712", "Amount": "1500.00"})
        return r

    def tick(self, machine):
        super().tick(machine)
        self.hold.append((self.t - 1, holding(self)))


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r3_po2_")
    os.chdir(wd)
    try:
        w = W(SC)
        m = fresh_machine(w)
        t_restart, crash = None, None
        try:
            for _ in range(DAYS):
                w.tick(m)
                if restart and t_restart is None and w.t_po is not None:
                    t_restart = w.t              # first tick the fresh instance runs
                    m = fresh_machine(w)         # same World, fresh module, fresh instance
        except Exception as exc:
            crash = f"machine crashed at t{w.t}: {exc!r}"
        return w, t_restart, crash
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, crash):
    fail = [crash] if crash else []
    sent = w.sent
    kinds = [(s[1], s[2]) for s in sent]
    for k in [("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"),
              ("customer", "delivery")]:
        if kinds.count(k) != 1:
            fail.append(f"{k[0]}/{k[1]} sent {kinds.count(k)} times, want 1")
    if kinds.count(("supplier", "notice")) > 1:
        fail.append(f"supplier/notice sent {kinds.count(('supplier', 'notice'))} times, want at most 1")
    q = [s for s in sent if (s[1], s[2]) == ("customer", "quote")]
    if q and not P.close(q[0][4], 1500.0):
        fail.append(f"customer quote {q[0][4]}, want 1500.00")
    po = [s for s in sent if (s[1], s[2]) == ("supplier", "supplier_po")]
    if po and not P.close(po[0][4], 1200.0):
        fail.append(f"supplier PO {po[0][4]}, want 1200.00")
    if w.t_po is not None:
        late = [s for s in po if s[0] > w.t_po]
        if late:
            fail.append(f"supplier PO sent again after the second customer PO: {late}")
    ren = [(t, d) for t, d in w.issued if d.get("supplementalEntType") == P.EXT + "Renewal"]
    if len(ren) != 1:
        fail.append(f"{len(ren)} Renewal records, want 1")
    t_dc = w.facts.get("delivered_t")
    for t, d in ren:
        if d["entMeta"]["quantity"] != 0 or d["holder"] != P.UNI_A[1] or d.get("linkedToPrimaryEntId") != "SEED-L1":
            fail.append(f"Renewal shape wrong: qty {d['entMeta']['quantity']} holder {d['holder']} "
                        f"link {d.get('linkedToPrimaryEntId')}")
        if d["entMeta"].get("right", {}).get("limitEnd") != END1:
            fail.append(f"Renewal limitEnd {d['entMeta'].get('right', {}).get('limitEnd')}, want {END1}")
        if t_dc is None or t < t_dc:
            fail.append(f"Renewal written at t{t} before delivery_confirmed (t{t_dc})")
        if P.roles(d).get("entCreator") != P.ACSW["regid"]:
            fail.append("Renewal entCreator is not ACSW")
    for t, d in w.issued:
        if d.get("supplementalEntType") != P.EXT + "Renewal":     # owner decision: no deal-state notes
            fail.append(f"unexpected record at t{t}: {d['entType']} {d.get('supplementalEntType')} "
                        f"{d['entMeta']['quantity']}")
    dips = [(t, h) for t, h in w.hold if h != 10]
    if dips:
        fail.append(f"Uni A holding not 10 at tick end: {dips[:3]}")
    seed = [e for e in w.ents if e["entId"] == "SEED-L1"]
    if len(seed) != 1 or seed[0] != SEED:
        fail.append("SEED-L1 changed or duplicated in the store")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']} ({d['fields'].get('PO', '')})".replace(" ()", "")
             for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc, _, cc = run(False)
fail_c = judge(wc, cc)
w, t_restart, cr = run(True)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
          d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd"))
print(f"supplier PO at t{w.t_po}; restart before tick: {t_restart}   touches: {w.touches}")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))

fail = judge(w, cr)
if not fail and (t_restart is None or w.t_po > END0_T):
    print("INCONCLUSIVE: the renewal's supplier PO was never accepted before the term end; restart point not reached")
    sys.exit(2)
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
