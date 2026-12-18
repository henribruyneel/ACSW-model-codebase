"""Tournament r4 (A vs B): the machine dies just BEFORE a send reaches the World; the fresh instance must still make it, once.

Rule 11 (owner): "State is the record: a machine that is stopped and replaced by a
fresh instance mid-run (machine.py exec'd into a fresh module, Machine(w) on the
same World) must carry on exactly as if it had never been restarted - no second
Initial, no second renewal, no lost 'no' or cancel, no re-sent quote, PO or
notice, no leaked mail."
Rule 2 (ring): "The ring stops only when the institution says no." Rule 3: the
ring opens the renewal itself. Rule 6: every send needs an approval covering it.
Rule 8: nothing is sent twice. Owner decision (ADR-001): state lives in an
append-only event ledger; the ENT store is its projection (no deal-state notes).

Accepted case r1_AvsB_killed_right_after_send_or_record kills the machine right
AFTER the World performed a send. This case is its mirror: the machine has decided
to send (and may have noted that it is about to), but the process dies before the
send reaches the World. From the outside nothing went out. "Carry on exactly as if
it had never been restarted" then means the send must still happen - once - and
the turn must finish. A machine that only notes intent and, after a restart,
treats every intent as done ("at-most-once") stalls the ring here: the renewal
is never bought, delivered or recorded although nobody said no.

Scenario (synthetic), the renewal turn of case 23:
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+95.
           The ring opens the renewal itself (from END0-90 = tick 5):
           quote_request -> supplier_quote 1200.00 -> customer/quote 1500.00 ->
           customer_po -> supplier/supplier_po 1200.00 -> order_accepted, keys ->
           customer/delivery -> delivery_confirmed -> Renewal.
  run KILL-QR  the first time the machine calls World.send for supplier/
               quote_request (the ring opening the renewal itself), the process
               dies INSIDE that call, before the World looks at it: no approval
               item is used, nothing is queued, no mail is acked.
  run KILL-PO  the same, at the first World.send for supplier/supplier_po (the
               machine is handling the customer's PO when it dies).
  "Dies" = a BaseException (not an Exception) raised from the World call back
  through the machine, standing for SIGKILL, exactly as r1 does it. Then a restart
  exactly as case 23 does it: machine.py exec'd into a NEW types.ModuleType, that
  module's Machine(w) on the SAME World (same store, same approvals, same mail in
  flight), and the rest of that same day runs on the fresh instance (World.tick()
  again on the same day: no mail is handed out twice). Each run has its own fresh
  temporary cwd, kept across its restart; the process cwd is restored afterwards.
  run 130 ticks.

Expected outcome, in each run (from the rules and prepare.py, not from machine output):
  - the turn finishes: exactly ONE supplier/quote_request, ONE customer/quote at
    1500.00, ONE supplier/supplier_po at 1200.00, ONE customer/delivery ACCEPTED by
    the World over the run; at most one supplier/notice;
  - exactly one ENT record: Supplemental x-acsw:Renewal 0 on SEED-L1, holder uni-a,
    entCreator ACSW, right.limitEnd = END0+365 = S0+460, on/after the
    delivery_confirmed tick; NO other record (no note of the deal, no Lapsed:
    nobody said no);
  - Uni A's holding stays 10; SEED-L1 unchanged in the store;
  - no unapproved send (an attempt the World refuses is a violation), no rejected
    ENT, every delivered message acked (no leak).
  A CONTROL run without a kill is judged the same way and printed.

Where the author was unsure:
  - r1's author noted that the original World has no "did my send go out?" query,
    so a machine cannot be exact in both kill windows by reading the World alone.
    It still has two honest ways to pass both: (a) its judge copy offers that fact
    as a read-only World method (the sent folder; new World methods are allowed by
    the judge guard), or (b) it treats an intent without an outcome as in doubt and
    waits for the answer every send has in prepare.py (supplier_quote after a
    quote_request, customer_po after a quote, order_accepted/keys after a PO,
    delivery_confirmed after a delivery) before re-sending. Both pass r1 too. The
    case judges behaviour only: the turn finishes once.
  - The approval given before the kill was never used by the World; a fresh
    instance may use it or ask again. Touch counts are not judged.
  - The whole day is not re-delivered: mail the old instance took from the inbox
    that day is the machine's to keep (KILL-PO: the customer's PO is the only mail
    of that day in prepare.py's World; KILL-QR: no mail that day).
  - If a kill point is never reached (the machine never tries that send), the run
    is judged on its outcome alone; a run that does not reach any kill point and
    passes is INCONCLUSIVE (exit 2).

Usage:
    python3 r4_AvsB_killed_just_before_send_turn_still_finishes.py <side-dir>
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
REN = P.EXT + "Renewal"
SC = dict(name="killed_just_before_send", floor=1, sends=P.DEAL_SENDS | P.NOTICE,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0,
          seeds=[P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END0)],
          inbound=[], expect=[])
KILLS = {"qr": ("supplier", "quote_request"), "po": ("supplier", "supplier_po")}


class Killed(BaseException):
    """The process is gone (SIGKILL): not an error the machine is meant to handle."""


class W(P.World):
    """Records sends (attempted and accepted) and raises Killed once, at the entry of the chosen send,
    before the World has looked at it. No judging logic changed."""

    def __init__(self, sc, kill=None):
        super().__init__(sc)
        self.kill, self.killed_at = kill, None
        self.sent, self.tried = [], []

    def send(self, to, doc_type, data, approval_id=None):
        if self.kill and self.killed_at is None and (to, doc_type) == KILLS[self.kill]:
            self.killed_at = self.t
            raise Killed()                    # the send never reaches the World
        self.tried.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r


def run(kill):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r4_killed_before_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restart
    crash = None
    try:
        w = W(SC, kill)
        m = fresh_machine(w)
        try:
            while w.t < DAYS:
                try:
                    w.tick(m)
                except Killed:
                    m = fresh_machine(w)      # same World, fresh module, fresh instance
                    w.tick(m)                 # the rest of the same day, on the fresh instance
        except Exception as exc:              # a crash is a failed job, as in prepare.evaluate()
            crash = f"machine crashed at t{w.t}: {exc!r}"
        return w, crash
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, crash):
    fail = [crash] if crash else []
    kinds = [(s[1], s[2]) for s in w.sent]
    for k in [("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"),
              ("customer", "delivery")]:
        if kinds.count(k) != 1:
            fail.append(f"{k[0]}/{k[1]} sent {kinds.count(k)} times, want 1")
    if kinds.count(("supplier", "notice")) > 1:
        fail.append(f"supplier/notice sent {kinds.count(('supplier', 'notice'))} times, want at most 1")
    q = [s for s in w.sent if (s[1], s[2]) == ("customer", "quote")]
    if q and not P.close(q[0][4], 1500.0):
        fail.append(f"customer quote {q[0][4]}, want 1500.00")
    po = [s for s in w.sent if (s[1], s[2]) == ("supplier", "supplier_po")]
    if po and not P.close(po[0][4], 1200.0):
        fail.append(f"supplier PO {po[0][4]}, want 1200.00")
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
        if d.get("supplementalEntType") != REN:     # owner decision: no deal-state notes in the ENT store
            fail.append(f"unexpected record at t{t}: {d['entType']} {d.get('supplementalEntType')} "
                        f"{d['entMeta']['quantity']} link {d.get('linkedToPrimaryEntId')}")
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


wc, cc = run(None)
fail_c = judge(wc, cc)
print("control run (no kill): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
fails, unreached = [], []
for kill in KILLS:
    w, crash = run(kill)
    for s in w.tried:
        print(f"   [{kill}] try ", s, "" if s in w.sent else "(refused by the World)")
    for t, d in w.issued:
        print(f"   [{kill}] ent  ", t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"),
              d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd"))
    print(f"   [{kill}] killed before {KILLS[kill][0]}/{KILLS[kill][1]} at t{w.killed_at}   touches: {w.touches}")
    if w.killed_at is None:
        unreached.append(kill)
    fails += [f"[kill {kill}] {f}" for f in judge(w, crash)]

if fails:
    print("FAIL: " + "; ".join(fails))
    sys.exit(1)
if unreached:
    print(f"INCONCLUSIVE: kill point(s) never reached: {unreached}")
    sys.exit(2)
print("PASS")
sys.exit(0)
