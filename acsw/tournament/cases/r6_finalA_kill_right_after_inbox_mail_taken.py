"""Lens B: the machine dies the instant mail has been handed out of the inbox, before it noted any of it; again in the fresh instance; and later in the deal. No mail is lost, nothing happens twice.

Rule 10 (owner): "Every incoming message lands somewhere (no leaks)." Mail the World
has handed to a machine that died before noting it is still mail that arrived.
Rule 8: the same incoming event processed twice must not write a second record or
send twice. Rule 6: one approval per exact send; no ENT before delivery confirmed.
Rule 5: an allocation within the balance is made, once. A supplier mail with no
deal (a price list) lands too (rule 10).
Rule 11 (owner): a fresh instance (machine.py exec'd into a fresh module, Machine(w) on
the same World) carries on exactly as if it had never been restarted.
Owner decision (ADR-001): deal state lives in the ledger, not as extra ENT records.
Existing kill cases (r1, r4) kill around a send or a record; restarts in cases 23-25
and the tournament fall BETWEEN ticks, after the day's mail was handled. None kills a
machine right after it took mail from the inbox: the World hands each mail out once,
so a machine that notes mail only after reading it loses that mail for good.

Scenario (synthetic):
  SEED-AAA Uni A, 100 Fabrikam Server 2014, supplier-created, 2026-06-01..2028-05-31.
  t0   three mails arrive together:
       - Uni A requests 10 Lumen Analytics Pro, 2027-02-01..2028-01-31
         (prepare.py's new_deal: quote 10 x 150.00 = 1500.00, PO 10 x 120.00 = 1200.00);
       - Uni A allocates 50 Fabrikam Server 2014 to "Department Psychology" (valid);
       - the supplier Lumen QDA sends a price list (no deal).
  KILLS ("dies" = a BaseException raised from the World call, standing for SIGKILL):
    K1  the instant the World's inbox() has returned the t0 batch (non-empty);
    K2  (two kills in a row) the fresh instance dies the instant the World has
        accepted its FIRST effect (a send accepted, a record stored, or a record()
        call), whatever that effect is;
    K3  the instant inbox() has returned the batch that holds the supplier_quote;
    K4  the instant inbox() has returned the batch that holds the delivery_confirmed.
  A kill whose trigger is never reached is skipped. Restart exactly as case 23 / r1:
  machine.py exec'd into a NEW types.ModuleType, Machine(w) on the SAME World, the
  rest of that same day on the fresh instance (World.tick() again on the same day: the
  World does not hand the taken mail out a second time). Each run has its own fresh
  temporary cwd, kept across its restarts. run 30 ticks.

Expected outcome (from the rules and prepare.py, not from machine output):
  - exactly ONE of each accepted send: supplier/quote_request, customer/quote at
    1500.00, supplier/supplier_po at 1200.00, customer/delivery; no other send, no
    refused send attempt, no unapproved send;
  - ENT records exactly:
      (uni-a.example, Initial,            None,           +10)  Lumen Analytics Pro,
                                          entCreator ACSW, on/after delivery_confirmed
      (uni-a.example, Supplemental,       AllocationSent, -50)  linked to SEED-AAA
      (uni-a.example, AllocationReceived, None,           +50)  linked to SEED-AAA
    no other record, no rejected ENT;
  - every delivered message acked: the request, the allocation, the price list and
    every deal reply (no leak); no crash.
  The same checks are run on a CONTROL run without kills and printed.

Where the author was unsure:
  - "Lands" = acked by the World (record(), refs on an accepted send or a stored ENT).
  - K1 can only be passed where the World lets a fresh instance see mail that was
    handed out and never answered (the build under attack's prepare.py offers
    unanswered(); the original prepare.py has no such view). On a World without one,
    a FAIL at K1 belongs to the World as much as to the machine.
  - A machine may ask the human again after a kill; touches are not judged.
  - If K1, K3 or K4 is never reached (no deal reply arrives), INCONCLUSIVE (exit 2);
    prepare.py's new_deal covers the deal itself.

Usage:
    python3 case_kill_right_after_inbox_mail_taken.py <path-to-acsw2-phase0>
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


DAYS = 30
SEED = P.initial("SEED-AAA", P.UNI_A, "Fabrikam Server 2014", 100, "2026-06-01", "2028-05-31", "fabrikam")
SC = dict(name="kill_right_after_inbox", floor=1, sends=P.DEAL_SENDS, seeds=[SEED],
          inbound=[(0, P.req("Lumen Analytics Pro", 10, "2027-02-01", "2028-01-31")),
                   (0, P.msg("allocation", "customer", {"Customer regid": P.UNI_A[1], "Product": "Fabrikam Server 2014",
                                                        "Quantity": 50, "To": "Department Psychology"})),
                   (0, P.msg("pricelist", "supplier", {"Supplier": "Lumen QDA", "Note": "2027 price list attached"}))],
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0, expect=[])


class Killed(BaseException):
    """The process is gone (SIGKILL): not an error the machine is meant to handle."""


class W(P.World):
    """Records sends; raises Killed right after the chosen World calls. No judging logic changed."""

    def __init__(self, sc, kill=False):
        super().__init__(sc)
        self.kill, self.killed = kill, []
        self.armed2 = False
        self.sent, self.tried = [], []
        self.left = {"K1": "request", "K3": "supplier_quote", "K4": "delivery_confirmed"} if kill else {}

    def _die(self, why):
        self.killed.append((self.t, why))
        raise Killed()

    def _effect(self, what):
        if self.armed2:
            self.armed2 = False
            self._die(f"K2 after {what}")

    def inbox(self):
        out = super().inbox()
        for k, typ in list(self.left.items()):
            if any(d["type"] == typ for d in out):
                del self.left[k]
                self.armed2 = k == "K1"
                self._die(f"{k} after inbox() handed out {[d['type'] for d in out]}")
        return out

    def send(self, to, doc_type, data, approval_id=None):
        self.tried.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
            self._effect(f"send {to}/{doc_type}")
        return r

    def record(self, kind, data, refs):
        super().record(kind, data, refs)
        self._effect(f"record {kind}")

    def issue_ent(self, doc):
        r = super().issue_ent(doc)
        if r is not None:
            self._effect(f"issue_ent {self.issued[-1][1]['entType']}")
        return r


def run(kill):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_lensB_inbox_")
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
    want = {("supplier", "quote_request"): None, ("customer", "quote"): 1500.0,
            ("supplier", "supplier_po"): 1200.0, ("customer", "delivery"): None}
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
    wantr = sorted([(P.UNI_A[1], "Initial", None, "Lumen Analytics Pro", 10, None),
                    (P.UNI_A[1], "Supplemental", "AllocationSent", "Fabrikam Server 2014", -50, "SEED-AAA"),
                    (P.UNI_A[1], "AllocationReceived", None, "Fabrikam Server 2014", 50, "SEED-AAA")], key=str)
    got = sorted([(d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["product"],
                   d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId")) for _, d in w.issued], key=str)
    if got != wantr:
        fail.append(f"records {got}, want {wantr}")
    t_dc = w.facts.get("delivered_t")
    for t, d in w.issued:
        if P.roles(d).get("entCreator") != P.ACSW["regid"]:
            fail.append(f"record {d['entType']} entCreator {P.roles(d).get('entCreator')}, want ACSW")
        if d["entType"] == "Initial" and (t_dc is None or t < t_dc):
            fail.append(f"Initial written at t{t} before delivery_confirmed (t{t_dc})")
    fail += list(w.violations) + [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc, cc = run(False)
fail_c = judge(wc, cc)
print("control run (no kill): " + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
w, crash = run(True)
for s in w.tried:
    print("   try ", s, "" if s in w.sent else "(refused by the World)")
for t, d in w.issued:
    print("   ent ", t, d["entType"], d.get("supplementalEntType"), d["holder"], d["entMeta"]["product"],
          d["entMeta"]["quantity"])
for k in w.killed:
    print("   killed", k)
print(f"   touches with kills: {w.touches} (control {wc.touches}; not judged)")
fail = judge(w, crash)
if fail:
    print("FAIL: " + "; ".join(fail))
    sys.exit(1)
if w.left:
    print(f"INCONCLUSIVE: kill point(s) never reached: {sorted(w.left)}")
    sys.exit(2)
print("PASS")
sys.exit(0)
