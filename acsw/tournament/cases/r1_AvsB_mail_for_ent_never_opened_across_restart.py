"""Tournament r1 (A vs B): customer mail for Ents that were never opened, across restarts, lands and moves nothing.

Rule 10 (owner): "Every incoming message lands somewhere (no leaks), including ones
for an Ent or deal already closed or never opened."
Rule 11 (owner): a machine stopped and replaced by a fresh instance mid-run, on the
same World, carries on exactly as if never restarted - no lost "no", no second
renewal, no re-sent quote / PO / notice, no leaked mail.
Rule 2: the ring stops only when THE institution says no (for THAT Ent).
Rule 6: every outward send needs an approval covering that exact send.
Rule 1/5: records only on an Ent that exists; holding = sum of records.
Case 21 has supplier mail naming DEALS never opened; case 13 customer mail for an
Ent already CLOSED; case 22 another customer's mail for an Ent that EXISTS. Here
the customer mail names an Ent that never existed at all: a customer the World never
had (Uni D), or a product Uni A never held - while Uni A's real ring is renewing
and the machine is restarted twice.

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+95.
           The ring opens the renewal itself (from END0-90 = tick 5):
           quote 10 x 150.00 = 1500.00, supplier PO 10 x 120.00 = 1200.00.
  t1  Uni D (uni-d.example, never a customer): no_renewal, Lumen Analytics Pro
      (the SAME product as Uni A's real Ent).
  t2  Uni A: cancel, Lumen Network (Uni A never held Lumen Network).
  RESTART1 at the end of tick 2 (both mails above were taken by the old instance).
  t3  Uni A: allocation, 5 Fabrikam Server 2014 to Department Chemistry (no such Ent).
  RESTART2 at the end of the tick in which the renewal's customer/quote was accepted
      (as case 23; with prepare.py's World that is tick 7, so the fresh instance
      runs from tick 8). The customer's PO (tick 10) and the strays below land in
      front of the fresh instance.
  t8  Uni D: transfer, 3 Lumen Analytics Pro to Uni D Labs (Uni D holds nothing).
  t9  Uni A: contact_change, Fabrikam Server 2014 (no such Ent).
  t12 Uni A: no_renewal, Lumen Network (never held), while Uni A's real order is
      in flight (supplier PO sent, keys not yet delivered).
  run 130 ticks. A restart is a fresh module: machine.py exec'd into a NEW
  types.ModuleType exactly as prepare.py loads it, then that module's Machine(w) on
  the SAME World. Each run (control, restart) has its own fresh temporary cwd, kept
  across that run's restarts; the process cwd is restored afterwards.
  The World approves only the four deal sends (no supplier/notice: there is no Ent
  to give notice about).

Expected outcome (from the rules and prepare.py, not from machine output):
  - the machine does not crash on any of the stray mails (a crash is a failed job,
    as in prepare.evaluate());
  - every delivered message, the six strays included, is acked: no leak;
  - exactly ONE each of supplier/quote_request, customer/quote at 1500.00,
    supplier/supplier_po at 1200.00, customer/delivery over the whole run; no other
    send; no unapproved send; nothing re-sent after a restart;
  - exactly one ENT record: Supplemental x-acsw:Renewal 0 on SEED-L1, holder uni-a,
    entCreator ACSW, right.limitEnd = END0+365 = S0+460, written on/after the
    delivery_confirmed tick. Nothing else: no Lapsed/Terminated on SEED-L1 (Uni D's
    "no" and Uni A's "no" for Lumen Network are not a "no" for SEED-L1), no record
    for the strays (no Ent to link to), no new Initial (owner decision: no notes);
  - Uni A's holding on SEED-L1 stays 10; SEED-L1 unchanged; no rejected ENT.
  A CONTROL run without restarts is judged the same way and printed.
  If the machine crashes, the case also does what a supervisor would: a fresh
  instance on the same World re-runs that day. If the fresh instance crashes again
  on the same day, the run stops there (reported); the case FAILs either way.

Where the author was unsure:
  - "Lands somewhere" = acked by the World (record(), refs on a send or ENT). Asking
    the human is fine (touches not judged; the World answers questions with None).
  - Whether ACSW should tell the supplier about a cancel for an Ent it never had is
    not settled; the World's approver here approves no notice, so a machine that
    asks and is refused, and then does not send, passes. Sending without approval
    FAILs (rule 6).
  - A machine might also open a NEW deal for a stray (e.g. treat Uni D as a new
    customer). No request was made, so any extra send FAILs here.
  - The restart point RESTART2 needs the renewal's customer/quote before END0; if it
    never comes, INCONCLUSIVE (exit 2). Case 01/23 cover the ring opening at all.

Usage:
    python3 r1_AvsB_mail_for_ent_never_opened_across_restart.py <side-dir>
Uses only the original prepare.py World API. All data is synthetic.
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
RESTART1 = 3                     # first tick the fresh instance runs
UNI_D = ("Uni D", "uni-d.example")
STRAYS = [
    (1, P.msg("no_renewal", "customer", {"Customer regid": UNI_D[1], "Product": "Lumen Analytics Pro"})),
    (2, P.msg("cancel", "customer", {"Customer regid": P.UNI_A[1], "Product": "Lumen Network"})),
    (3, P.msg("allocation", "customer", {"Customer regid": P.UNI_A[1], "Product": "Fabrikam Server 2014",
                                         "Quantity": 5, "To": "Department Chemistry"})),
    (8, P.msg("transfer", "customer", {"Customer regid": UNI_D[1], "Product": "Lumen Analytics Pro",
                                       "Quantity": 3, "To": "Uni D Labs", "To regid": "uni-d-labs.example"})),
    (9, P.msg("contact_change", "customer", {"Customer regid": P.UNI_A[1], "Product": "Fabrikam Server 2014",
                                             "Role": "admin", "Value": "chem-it@uni-a.example"})),
    (12, P.msg("no_renewal", "customer", {"Customer regid": P.UNI_A[1], "Product": "Lumen Network"})),
]
SC = dict(name="mail_for_ent_never_opened", floor=1, sends=P.DEAL_SENDS,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0,
          seeds=[P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END0)],
          inbound=STRAYS, expect=[])
REN = P.EXT + "Renewal"


class W(P.World):
    """Records every accepted send (tick, to, type, deal, amount). No judging logic changed."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent = []

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r1_never_opened_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restarts
    crashes, stopped = [], None
    try:
        w = W(SC)
        m = fresh_machine(w)
        r1 = r2 = None
        while w.t < DAYS:
            t0 = w.t
            try:
                w.tick(m)
            except Exception as exc:  # a crash is a failed job; a supervisor would start a fresh instance
                crashes.append(f"t{t0}: {exc!r}")
                m = fresh_machine(w)
                try:
                    w.tick(m)             # the same day again (its mail was already handed out)
                except Exception as exc2:
                    crashes.append(f"t{t0} (fresh instance, same day): {exc2!r}")
                    stopped = t0
                    break
            if restart and r1 is None and w.t == RESTART1:
                r1 = w.t
                m = fresh_machine(w)
            elif restart and r2 is None and any(s[1:3] == ("customer", "quote") for s in w.sent):
                r2 = w.t
                m = fresh_machine(w)
        return w, r1, r2, crashes, stopped
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, r2, crashes, stopped):
    fail = [f"machine crashed: {c}" for c in crashes]
    if stopped is not None:
        fail.append(f"run stopped at t{stopped}: a fresh instance crashed again on the same day (no recovery)")
    kinds = [(s[1], s[2]) for s in w.sent]
    for k in [("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"),
              ("customer", "delivery")]:
        if kinds.count(k) != 1:
            fail.append(f"{k[0]}/{k[1]} sent {kinds.count(k)} times, want 1")
    other = [s for s in w.sent if (s[1], s[2]) not in P.DEAL_SENDS]
    if other:
        fail.append(f"unexpected sends: {other}")
    q = [s for s in w.sent if (s[1], s[2]) == ("customer", "quote")]
    if q and not P.close(q[0][4], 1500.0):
        fail.append(f"customer quote {q[0][4]}, want 1500.00")
    po = [s for s in w.sent if (s[1], s[2]) == ("supplier", "supplier_po")]
    if po and not P.close(po[0][4], 1200.0):
        fail.append(f"supplier PO {po[0][4]}, want 1200.00")
    if r2 is not None:
        again = [s for s in w.sent if s[0] >= r2 and (s[1], s[2]) in
                 {("supplier", "quote_request"), ("customer", "quote")}]
        if again:
            fail.append(f"re-sent after restart (t{r2}): {again}")
    ren = [(t, d) for t, d in w.issued if d.get("supplementalEntType") == REN]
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
        if d.get("supplementalEntType") != REN:
            fail.append(f"unexpected record at t{t}: {d['holder']} {d['entType']} {d.get('supplementalEntType')} "
                        f"{d['entMeta']['product']} {d['entMeta']['quantity']} link {d.get('linkedToPrimaryEntId')}")
    hold = sum(e["entMeta"]["quantity"] for e in w.ents
               if e["holder"] == P.UNI_A[1] and (e["entId"] == "SEED-L1" or e.get("linkedToPrimaryEntId") == "SEED-L1"))
    if hold != 10:
        fail.append(f"Uni A holding on SEED-L1 {hold}, want 10")
    seed = [e for e in w.ents if e["entId"] == "SEED-L1"]
    if len(seed) != 1 or seed[0] != SC["seeds"][0]:
        fail.append("SEED-L1 changed or duplicated in the store")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc, _, _, cc, sc_ = run(False)
fail_c = judge(wc, None, cc, sc_)
w, r1, r2, crashes, stopped = run(True)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", t, d["entCreationDate"], d["holder"], d["entType"], d.get("supplementalEntType"),
          d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd"))
print(f"restarts before ticks: {r1}, {r2}   crashes: {crashes}   touches: {w.touches}")
print("control run (no restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))

fail = judge(w, r2, crashes, stopped)
if not crashes and (r2 is None or r2 > END0_T):
    print("INCONCLUSIVE: the renewal's customer/quote was never sent before the term end; restart point not reached")
    sys.exit(2)
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
