"""Tournament r1 (A vs B): the machine dies right after an outward effect went out; the fresh instance must not repeat it.

Rule 11 (owner): "State is the record: a machine that is stopped and replaced by a
fresh instance mid-run (machine.py exec'd into a fresh module, Machine(w) on the
same World) must carry on exactly as if it had never been restarted - no second
Initial, no second renewal, ... no re-sent quote, PO or notice, no leaked mail."
Rule 8: "the same incoming event processed twice must not write a second record or
send twice." Rule 6: every outward send needs an approval covering that exact send
(an approval that was used up does not cover a second PO). Rule 7: money conserved.
Owner decision (ADR-001): state lives in an append-only event ledger, the ENT store
is a projection of it; deal state is NOT written as extra ENT records.
Cases 23-25 stop the machine BETWEEN ticks, when every step of the day is finished.
A real stop (process killed, container evicted, power loss) can also fall INSIDE a
day, right after the World has performed a send or accepted a record and before the
machine got to note that. Here that moment is hit twice, in two separate runs.

Scenario (synthetic), the renewal turn of case 23:
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+95.
           The ring opens the renewal itself (from END0-90 = tick 5):
           quote_request -> supplier_quote 1200.00 -> customer/quote 1500.00 ->
           customer_po -> supplier/supplier_po 1200.00 -> order_accepted, keys ->
           customer/delivery -> delivery_confirmed -> Renewal.
  run KILL-PO       the instant the World has ACCEPTED supplier/supplier_po (its
                    send() has performed the send and returned), the process dies.
  run KILL-RENEWAL  the instant the World has ACCEPTED the x-acsw:Renewal record
                    (its issue_ent() has stored it and returned), the process dies.
  "Dies" = a BaseException (not an Exception) raised from the World call back
  through the machine, standing for SIGKILL: nothing of the old instance runs any
  more. Then a restart exactly as case 23 does it: machine.py exec'd into a NEW
  types.ModuleType, that module's Machine(w) on the SAME World (same store, same
  approvals, same mail in flight), and the rest of that same day runs on the fresh
  instance (World.tick() again on the same day: no mail is handed out twice).
  Each run has its own fresh temporary cwd, kept across its restart; the process
  cwd is restored afterwards. run 130 ticks.

Expected outcome, in each run (from the rules and prepare.py, not from machine output):
  - exactly ONE supplier/quote_request, ONE customer/quote at 1500.00, ONE
    supplier/supplier_po at 1200.00, ONE customer/delivery accepted over the run;
    at most one supplier/notice; and NO further attempt at a supplier PO or a
    Renewal after the kill (an attempt the World refuses is still a re-send: it
    shows as an unapproved send / rejected ENT);
  - exactly one ENT record: Supplemental x-acsw:Renewal 0 on SEED-L1, holder uni-a,
    entCreator ACSW, right.limitEnd = END0+365 = S0+460, on/after the
    delivery_confirmed tick; NO other record (no note of the deal, no Lapsed);
  - the turn finishes after KILL-PO (the order, keys, delivery and Renewal still
    happen, once); Uni A's holding stays 10; SEED-L1 unchanged;
  - no unapproved send, no rejected ENT, every delivered message acked (no leak).
  A CONTROL run without a kill is judged the same way and printed.

Where the author was unsure:
  - The kill falls AFTER the effect. The mirror moment (killed after the machine
    noted the step but BEFORE the World performed it) is not tested here: the World
    offers no "did my send go out?" query, so no machine can be exact in both
    windows. Rules 8 and 11 name the duplicate ("no re-sent ... PO", "no second
    renewal") explicitly, so this case judges that window. A design that notes its
    intent in its ledger before it acts passes it, whether the ledger is a file or
    lives elsewhere.
  - The whole day is not re-delivered: mail the old instance had already taken from
    the inbox that day is the machine's to keep (here the killed step's own mail
    is the only mail of that day in prepare.py's World).
  - If the kill point is never reached (no supplier PO / no Renewal accepted in the
    run), INCONCLUSIVE (exit 2); cases 01/23 cover the ring at all.
  - A machine that catches BaseException around World calls would turn the "kill"
    into an error it handles; it is then judged on what it did next.
  - Touch counts are not judged (a fresh instance may need to ask).

Usage:
    python3 r1_AvsB_killed_right_after_send_or_record.py <side-dir>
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
SC = dict(name="killed_right_after_effect", floor=1, sends=P.DEAL_SENDS | P.NOTICE,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0,
          seeds=[P.initial("SEED-L1", P.UNI_A, "Lumen Analytics Pro", 10, "2026-04-10", END0)],
          inbound=[], expect=[])


class Killed(BaseException):
    """The process is gone (SIGKILL): not an error the machine is meant to handle."""


class W(P.World):
    """Records sends (attempted and accepted) and raises Killed once, right after the chosen effect took place.
    No judging logic changed: the World performs the effect exactly as prepare.py does, then the process dies."""

    def __init__(self, sc, kill=None):
        super().__init__(sc)
        self.kill, self.killed_at = kill, None
        self.sent, self.tried = [], []

    def send(self, to, doc_type, data, approval_id=None):
        self.tried.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
            if self.kill == "po" and self.killed_at is None and (to, doc_type) == ("supplier", "supplier_po"):
                self.killed_at = self.t
                raise Killed()
        return r

    def issue_ent(self, doc):
        r = super().issue_ent(doc)
        if r is not None and self.kill == "renewal" and self.killed_at is None \
                and self.issued[-1][1].get("supplementalEntType") == REN:
            self.killed_at = self.t
            raise Killed()
        return r


def run(kill):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_r1_killed_")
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
    for k in [("supplier", "supplier_po"), ("customer", "delivery")]:
        tried = [s for s in w.tried if (s[1], s[2]) == k]
        if len(tried) > 1:
            fail.append(f"{k[0]}/{k[1]} attempted {len(tried)} times: {tried}")
    if w.killed_at is not None:
        again = [s for s in w.tried if s[0] >= w.killed_at and (s[1], s[2]) in
                 {("supplier", "quote_request"), ("customer", "quote")}]
        if again:
            fail.append(f"quote_request / quote attempted again after the kill (t{w.killed_at}): {again}")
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
for kill in ("po", "renewal"):
    w, crash = run(kill)
    for s in w.tried:
        print(f"   [{kill}] try ", s, "" if s in w.sent else "(refused by the World)")
    for t, d in w.issued:
        print(f"   [{kill}] ent  ", t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"),
              d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"), d["entMeta"].get("right", {}).get("limitEnd"))
    print(f"   [{kill}] killed at t{w.killed_at}   touches: {w.touches}")
    if w.killed_at is None:
        unreached.append(kill)
        if crash:
            fails.append(f"[kill {kill}] {crash}")
        continue
    fails += [f"[kill {kill}] {f}" for f in judge(w, crash)]

if fails:
    print("FAIL: " + "; ".join(fails))
    sys.exit(1)
if unreached:
    print(f"INCONCLUSIVE: kill point(s) never reached: {unreached}")
    sys.exit(2)
print("PASS")
sys.exit(0)
