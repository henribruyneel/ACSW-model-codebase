"""Lens B: the machine dies the instant the owner has APPROVED, twice in a row, on the up-front mandate and on the re-priced supplier PO; each send still goes out once, at the approved amount.

Rule 6 (owner): "Every outward send needs an approval covering that exact send,
recipient and amount; no ENT before delivery is confirmed." An approval a dead
instance received but never used is not a send: the deal must still go out, once,
under an approval that covers it.
Rule 7: money conserved per turn (the customer pays the quoted sell price, the
supplier is paid what it quoted). Rule 8: nothing is sent twice. Rule 10: every
incoming message lands somewhere.
Rule 11 (owner): a fresh instance (machine.py exec'd into a fresh module, Machine(w) on
the same World) carries on exactly as if it had never been restarted.
Existing kill cases (r1, r4) kill around a send or a record. None kills right after the
human's answer, the one effect the machine cannot read back from the World. A fresh
instance may ask again (touches are not judged); it must not send without an
approval, send under the wrong amount, send twice, or drop the turn.

Scenario (synthetic), prepare.py's new_deal_supplier_price_changed:
  t0   Uni A requests 50 Lumen Network, 2027-02-01..2028-01-31.
       wall: sell 50 x 52.00 = 2600.00, buy 50 x 40.00 = 2000.00.
       supplier/quote_request -> supplier_quote 2100.00 (the supplier's price moved)
       -> customer/quote 2600.00 -> customer_po -> supplier/supplier_po 2100.00
       -> order_accepted, keys -> customer/delivery -> delivery_confirmed -> Initial.
  KILLS, each the instant the World's ask_human("approve", ...) has returned
  {"approved": True} (the owner said yes) and before anything else happens:
    K1  the first approval of the run;
    K2  the next approval after K1 (two kills in a row: the fresh instance's first one);
    K3  the first approval whose sends include supplier/supplier_po at 2100.00;
    K4  the next approval after K3 (two kills in a row again).
  A kill whose trigger is never reached is skipped (a machine that does not ask
  again never meets K2 / K4). "Dies" = a BaseException raised from the World call,
  standing for SIGKILL. Restart exactly as case 23 / r1: machine.py exec'd into a NEW
  types.ModuleType, Machine(w) on the SAME World (same approvals already given, same
  mail in flight), the rest of that same day on the fresh instance. Each run has its
  own fresh temporary cwd, kept across its restarts. run 40 ticks.

Expected outcome (from the rules and prepare.py, not from machine output):
  - exactly ONE of each accepted send: supplier/quote_request, customer/quote at
    2600.00, supplier/supplier_po at 2100.00, customer/delivery; no other send and no
    second attempt at any of them (a refused attempt shows as an unapproved send);
  - no unapproved send (World.violations empty);
  - exactly one ENT record: Initial, holder uni-a, 50 Lumen Network, entCreator ACSW,
    written on/after the delivery_confirmed tick; no rejected ENT;
  - every delivered message acked (no leak); no crash.
  The same checks are run on a CONTROL run without kills and printed.

Where the author was unsure:
  - Touch counts are not judged: without a World view of approvals already given, a
    fresh instance can only ask again. The touch count is printed for each run.
  - prepare.py's approver answers the same question the same way on the same day, so
    asking again is approved again; this case does not test an owner who changes
    their mind between the two answers.
  - If K1 or K3 is never reached (no approval at all, or none for the 2100.00 PO),
    INCONCLUSIVE (exit 2); prepare.py's new_deal_supplier_price_changed covers the
    re-approval itself.

Usage:
    python3 case_kill_right_after_approval_twice_repriced_po.py <path-to-acsw2-phase0>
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


DAYS = 40
SC = dict(name="kill_right_after_approval", floor=2, sends=P.DEAL_SENDS,
          inbound=[(0, P.req("Lumen Network", 50, "2027-02-01", "2028-01-31"))],
          seeds=[], sell=2600.0, buy_wall=2000.0, buy_actual=2100.0, expect=[])


class Killed(BaseException):
    """The process is gone (SIGKILL): not an error the machine is meant to handle."""


class W(P.World):
    """Records sends (attempted and accepted); raises Killed right after chosen approvals. No judging logic changed."""

    def __init__(self, sc, kill=False):
        super().__init__(sc)
        self.kill, self.killed = kill, []
        self.sent, self.tried = [], []
        self.n_ok = 0
        self.k1 = self.k3 = None      # index of the approval that triggered K1 / K3

    def send(self, to, doc_type, data, approval_id=None):
        self.tried.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def ask_human(self, kind, payload):
        r = super().ask_human(kind, payload)
        if kind != "approve" or not (r or {}).get("approved") or not self.kill:
            return r
        self.n_ok += 1
        po = any((s.get("to"), s.get("type")) == ("supplier", "supplier_po") and P.close(s.get("amount"), 2100.0)
                 for s in payload.get("sends", []))
        why = None
        if self.k1 is None:
            self.k1, why = self.n_ok, "K1"
        elif self.n_ok == self.k1 + 1:
            why = "K2"
        elif self.k3 is None and po:
            self.k3, why = self.n_ok, "K3"
        elif self.k3 is not None and self.n_ok == self.k3 + 1:
            why = "K4"
        if why:
            self.killed.append((self.t, why, [(s.get("to"), s.get("type"), s.get("amount"))
                                              for s in payload.get("sends", [])]))
            raise Killed()
        return r


def run(kill):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_lensB_approval_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restarts
    crash = None
    try:
        w = W(SC, kill)
        m = None
        try:
            while m is None:
                try:
                    m = fresh_machine(w)
                except Killed:
                    m = None
            while w.t < DAYS:
                try:
                    w.tick(m)
                except Killed:
                    m = None
                    while m is None:
                        try:
                            m = fresh_machine(w)      # same World, fresh module, fresh instance
                        except Killed:
                            m = None
        except Exception as exc:                      # a crash is a failed job, as in prepare.evaluate()
            crash = f"machine crashed at t{w.t}: {exc!r}"
        return w, crash
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, crash):
    fail = [crash] if crash else []
    want = {("supplier", "quote_request"): None, ("customer", "quote"): 2600.0,
            ("supplier", "supplier_po"): 2100.0, ("customer", "delivery"): None}
    kinds = [(s[1], s[2]) for s in w.sent]
    for k, amt in want.items():
        if kinds.count(k) != 1:
            fail.append(f"{k[0]}/{k[1]} sent {kinds.count(k)} times, want 1")
        got = [s for s in w.sent if (s[1], s[2]) == k]
        if amt is not None and got and not P.close(got[0][4], amt):
            fail.append(f"{k[0]}/{k[1]} at {got[0][4]}, want {amt:.2f}")
    extra = [s for s in w.sent if (s[1], s[2]) not in want]
    if extra:
        fail.append(f"other sends: {extra}")
    if len(w.tried) != len(w.sent):
        fail.append(f"refused send attempts: {[s for s in w.tried if s not in w.sent]}")
    t_dc = w.facts.get("delivered_t")
    if len(w.issued) != 1:
        fail.append(f"{len(w.issued)} ENT records, want 1: "
                    f"{[(d['entType'], d.get('supplementalEntType'), d['entMeta']['quantity']) for _, d in w.issued]}")
    for t, d in w.issued:
        if (d["entType"], d["holder"], d["entMeta"]["product"], d["entMeta"]["quantity"],
                P.roles(d).get("entCreator")) != ("Initial", P.UNI_A[1], "Lumen Network", 50, P.ACSW["regid"]):
            fail.append(f"record wrong: {d['entType']} {d['holder']} {d['entMeta']['product']} "
                        f"{d['entMeta']['quantity']} {P.roles(d).get('entCreator')}")
        if t_dc is None or t < t_dc:
            fail.append(f"Initial written at t{t} before delivery_confirmed (t{t_dc})")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc, cc = run(False)
fail_c = judge(wc, cc)
print(f"control run (no kill): touches {wc.touches}: " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
w, crash = run(True)
for s in w.tried:
    print("   try ", s, "" if s in w.sent else "(refused by the World)")
for t, d in w.issued:
    print("   ent ", t, d["entType"], d["holder"], d["entMeta"]["product"], d["entMeta"]["quantity"])
for k in w.killed:
    print("   killed", k)
print(f"   touches with kills: {w.touches} (control {wc.touches}; not judged)")
fail = judge(w, crash)
if fail:
    print("FAIL: " + "; ".join(fail))
    sys.exit(1)
if w.k1 is None or w.k3 is None:
    print("INCONCLUSIVE: K1 or K3 (approval of the 2100.00 PO) never reached")
    sys.exit(2)
print("PASS")
sys.exit(0)
