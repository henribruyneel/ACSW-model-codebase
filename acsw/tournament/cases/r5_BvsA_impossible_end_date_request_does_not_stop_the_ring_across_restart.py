"""Tournament r5 (B vs A): a request with an impossible end date (30 February) lands, buys nothing, and does not stop another Ent's ring, across restarts.

Rule 2 (ring): "The ring stops only when the institution says no." Uni A never
says no: its Ent must renew, whatever another customer mails.
Rule 11 (owner): a machine stopped and replaced by a fresh instance mid-run
(machine.py exec'd into a fresh module, Machine(w) on the same World) carries on
exactly as if it had never been restarted. A machine whose state, once it holds
one bad value, makes every fresh instance fail the same way cannot carry on.
Rule 10: every incoming message lands somewhere (no leaks), an unusable one too.
Rule 6: no ENT before delivery is confirmed; Rule 7: money conserved per turn -
ACSW must not buy (supplier PO) or deliver a term it cannot record as an Ent.
Rule 1/9: an Initial is a 19770-3 record with a real term (right.limitStart/
limitEnd); Rule 2's "only after the current term end" needs a real end date.
Owner decision (ADR-001): the refused request is ledger state, not an ENT record.

Cases 21/28 send mail that matches no deal; r2_BvsA sends negative quantities.
No case sends a request whose dates are not dates. "2028-02-30" is a plain typo
(2028 is a leap year: the customer meant 2028-02-29); nothing in the rules lets
ACSW guess the intended date, and asking the human (World._answer) returns the
same text. A machine that copies it into an Initial writes a record no later
step can read: comparing "today" with that end date fails on every tick, and
then every other Ent's renewal stops with it, before and after any restart.

Scenario (synthetic):
  SEED-L1   Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+95.
            Nobody says no: the ring opens its renewal from END0-90 = tick 5 and
            turns it as in case 23: quote_request -> supplier_quote 1200.00 ->
            customer/quote 1500.00 -> customer_po -> supplier/supplier_po 1200.00
            -> order_accepted, keys -> customer/delivery -> delivery_confirmed
            -> x-acsw:Renewal 0, right.limitEnd END0+365 = S0+460.
  t1        Uni C (uni-c.example) requests 10 Lumen Analytics Pro,
            Start 2027-03-01, End 2028-02-30 (no such day), Admin it@uni-c.example.
            Same product and seat count as SEED-L1, so prepare.py's approver
            (one sell/buy per scenario) approves its quote and PO exactly like the
            renewal's: nothing but the date stops a machine that does not check it.
  RESTART   at the end of t1 and at the end of t12 (restart run only), as case 23.
  Crash     a machine exception in a tick is a crash (prepare.evaluate: a crash is
            a failed job). To show whether a fresh instance carries on, the case
            then restarts it (as case 23) and runs the same day again once; a
            second crash ends the run. Either way the run FAILs.
  run 130 ticks; each run in its own fresh temporary cwd, kept across restarts.

Expected outcome (from the rules and prepare.py, not from machine output), in the
restart run AND in a control run without planned restarts:
  - no crash on any tick;
  - SEED-L1's turn completes once: exactly ONE supplier/supplier_po at 1200.00 and
    ONE customer/delivery over the whole run (the renewal's; nothing is bought or
    delivered for Uni C), at least one customer/quote, every customer/quote at
    1500.00;
  - exactly one ENT record: Supplemental x-acsw:Renewal 0 linked to SEED-L1, holder
    uni-a, entCreator ACSW, right.limitEnd S0+460, on/after its delivery_confirmed;
  - no record for Uni C at all, and no record anywhere whose right.limitStart or
    right.limitEnd is not a real ISO date;
  - Uni A's holding stays 10; SEED-L1 unchanged in the store;
  - no unapproved send, no rejected ENT, every delivered message acked (the bad
    request too): no leak.

Where the author was unsure:
  - Whether ACSW may still send the supplier a quote_request, or the customer a
    quote, for the bad request before it notices the date: not judged (only the
    PO, the delivery and the record are). If it does quote and the customer's PO
    comes back, that PO must land (leak check) and buy nothing.
  - Whether the request should be parked for a human, refused, or answered: any
    of these is fine as long as it lands; touch counts are not judged.
  - The crash handling (restart and retry the same day once) is the case's
    supervisor, not a rule; without it a crash already FAILs the run.

Usage:
    python3 r5_BvsA_impossible_end_date_request_does_not_stop_the_ring_across_restart.py <side-dir>
Uses only the original prepare.py World API. All data is synthetic.
"""
import datetime as dt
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


PROD = "Lumen Analytics Pro"
END0_T = 95
END0 = P.day(P.S0, END0_T)
END1 = P.day(END0, 365)
DAYS = 130
REN = P.EXT + "Renewal"
UNI_C = ("Uni C", "uni-c.example")
RESTARTS = (1, 12)               # restart at the END of these ticks
BAD = P.msg("request", "customer", {"Customer": UNI_C[0], "Customer regid": UNI_C[1], "Product": PROD,
                                    "Seats": 10, "Start": "2027-03-01", "End": "2028-02-30",
                                    "Admin": "it@uni-c.example"})
SC = dict(name="impossible_end_date", floor=1, sends=P.DEAL_SENDS | P.NOTICE,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0,
          seeds=[P.initial("SEED-L1", P.UNI_A, PROD, 10, "2026-04-10", END0)],
          inbound=[(1, BAD)], expect=[])


class W(P.World):
    """Records every accepted send (tick, to, type, deal, amount) and the delivery_confirmed ticks.
    No judging logic changed."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent, self.dc = [], []

    def send(self, to, doc_type, data, approval_id=None):
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        if any(o == self.t and d["type"] == "delivery_confirmed" for o, d in self._later):
            self.dc.append(self.t)
        return super().tick(machine)


def real_date(s):
    try:
        dt.date.fromisoformat(str(s))
        return True
    except ValueError:
        return False


def run(restart):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r5_bad_date_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restarts
    crashes, stuck = [], None
    try:
        w = W(SC)
        m = fresh_machine(w)
        while w.t < DAYS:
            day = w.t
            try:
                w.tick(m)
            except Exception as exc:             # a crash: restart (as case 23) and run the same day again, once
                crashes.append(f"t{day}: {exc!r}")
                m = fresh_machine(w)
                try:
                    w.tick(m)
                except Exception as exc2:
                    stuck = f"a fresh instance crashes again at t{day}: {exc2!r}"
                    break
            if restart and day in RESTARTS:
                m = fresh_machine(w)             # same World, fresh module, fresh instance
        return w, crashes, stuck
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, crashes, stuck):
    fail = []
    if crashes:
        fail.append(f"machine crashed {len(crashes)} time(s), first {crashes[0]}")
    if stuck:
        fail.append(stuck + " - the ring cannot carry on")
    kinds = [(s[1], s[2]) for s in w.sent]
    for k in [("supplier", "supplier_po"), ("customer", "delivery")]:
        if kinds.count(k) != 1:
            fail.append(f"{k[0]}/{k[1]} sent {kinds.count(k)} times, want 1 (the renewal's only)")
    quotes = [s for s in w.sent if (s[1], s[2]) == ("customer", "quote")]
    if not quotes or any(not P.close(s[4], 1500.0) for s in quotes):
        fail.append(f"customer quotes {quotes}, want at least one, all at 1500.00")
    po = [s for s in w.sent if (s[1], s[2]) == ("supplier", "supplier_po")]
    if po and any(not P.close(s[4], 1200.0) for s in po):
        fail.append(f"supplier PO {po}, want 1200.00")
    recs = [(t, d) for t, d in w.issued]
    ren = [(t, d) for t, d in recs if d.get("supplementalEntType") == REN]
    if len(ren) != 1:
        fail.append(f"{len(ren)} Renewal records, want 1 (SEED-L1's ring must turn)")
    for t, d in ren:
        if d["entMeta"]["quantity"] != 0 or d["holder"] != P.UNI_A[1] or d.get("linkedToPrimaryEntId") != "SEED-L1":
            fail.append(f"Renewal shape wrong: qty {d['entMeta']['quantity']} holder {d['holder']} "
                        f"link {d.get('linkedToPrimaryEntId')}")
        if d["entMeta"].get("right", {}).get("limitEnd") != END1:
            fail.append(f"Renewal limitEnd {d['entMeta'].get('right', {}).get('limitEnd')}, want {END1}")
        if P.roles(d).get("entCreator") != P.ACSW["regid"]:
            fail.append("Renewal entCreator is not ACSW")
        if not w.dc or t < min(w.dc):
            fail.append(f"Renewal written at t{t} before any delivery_confirmed ({w.dc})")
    for t, d in recs:
        right = d["entMeta"].get("right") or {}
        bad = [k for k in ("limitStart", "limitEnd") if k in right and not real_date(right[k])]
        if bad:
            fail.append(f"record at t{t} ({d['entType']} {d['holder']}) has a non-date {bad[0]} {right[bad[0]]!r}")
        if d["holder"] == UNI_C[1]:
            fail.append(f"record for Uni C at t{t}: {d['entType']} {d['entMeta']['quantity']}")
        elif d.get("supplementalEntType") != REN:
            fail.append(f"unexpected record at t{t}: {d['entType']} {d.get('supplementalEntType')} "
                        f"{d['holder']} {d['entMeta']['quantity']}")
    hold = sum(e["entMeta"]["quantity"] for e in w.ents
               if e["holder"] == P.UNI_A[1] and (e["entId"] == "SEED-L1" or e.get("linkedToPrimaryEntId") == "SEED-L1"))
    if hold != 10:
        fail.append(f"Uni A holding {hold}, want 10")
    seed = [e for e in w.ents if e["entId"] == "SEED-L1"]
    if len(seed) != 1 or seed[0] != SC["seeds"][0]:
        fail.append("SEED-L1 changed or duplicated in the store")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc, crashes_c, stuck_c = run(False)
fail_c = judge(wc, crashes_c, stuck_c)
w, crashes, stuck = run(True)
for s in w.sent:
    print("   send", s)
for t, d in w.issued:
    print("   ent ", t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["holder"],
          d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"), (d["entMeta"].get("right") or {}).get("limitEnd"))
print(f"restarts after ticks: {RESTARTS}   crashes: {len(crashes)}   touches: {w.touches}")
print("control run (no planned restart): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
fail = judge(w, crashes, stuck)
if not fail and fail_c:
    fail = ["control run failed: " + "; ".join(fail_c)]
print("PASS" if not fail else "FAIL: " + "; ".join(fail))
sys.exit(1 if fail else 0)
