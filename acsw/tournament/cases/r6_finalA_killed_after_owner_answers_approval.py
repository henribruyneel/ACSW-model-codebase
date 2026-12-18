"""Lens CP: the machine dies right after the owner ANSWERED an approval request; the fresh instance never sends twice or unapproved.

Rule 6 (owner): "Every outward send needs an approval covering that exact send,
recipient and amount; no ENT before delivery is confirmed." Rule 8: nothing is sent
twice. Rule 7: money conserved per turn (the customer pays what the owner approved,
the supplier is paid what it quoted). Rule 3: the ring opens the renewal itself.
Rule 11 (owner): a fresh instance (machine.py exec'd into a fresh module, Machine(w)
on the same World) carries on exactly as if it had never been restarted.
Build A drops the World's "unused approval" view: an approval a killed instance got
but never noted is asked again. That second ask may cost a touch; it must never turn
into a second send, a send under the wrong amount, or a send with no approval. No
existing case kills the machine between the owner's answer and the machine's note.

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+100.
           The ring opens its renewal itself (from END0-90 = tick 10 at the earliest).
  t0       Uni A requests 10 Lumen Analytics Pro, 2027-02-01..2028-01-31 (a new deal).
  Owner's prices (the World's approver, prepare.py's own mechanism): the customer is
  quoted 1650.00 per deal, not the wall's 10 x 150.00 = 1500.00 (an approval asked at
  1500.00 is refused with the correction 1650.00). The supplier quotes 1260.00, not
  the wall's 10 x 120.00 = 1200.00 (prepare.py's supplier price move): the supplier
  PO is approved only at 1260.00. Sends approved: prepare.py's DEAL_SENDS.
  Runs (each in its own fresh temporary cwd, kept across that run's restarts):
    CONTROL  no restart.
    KILL-n   for n = 1, 2, ...: the instant World.ask_human("approve", ...) has
             returned its n-th answer (approval granted, or refusal with
             corrections), the process dies ("dies" = a BaseException raised out of
             the World call, as in r1/r4: SIGKILL, nothing of the old instance runs
             again). Then a restart exactly as case 23: machine.py exec'd into a NEW
             types.ModuleType, its Machine(w) on the SAME World, and the rest of that
             same day runs on the fresh instance.
    KILL-ALL every DISTINCT approval request (deal + its exact sends and amounts)
             loses its first answer the same way; when a fresh instance asks the very
             same thing again, that answer gets through (so the run makes progress).
    DAILY    a restart at the end of every day (mandate reuse by fresh instances).
  run 130 ticks.

Expected outcome, in every run (from the rules and prepare.py, not from machine output):
  - two turns (the new deal, the renewal of SEED-L1); per turn exactly ONE
    supplier/quote_request, ONE customer/quote at 1650.00, ONE supplier/supplier_po
    at 1260.00, ONE customer/delivery accepted by the World: 8 sends in all;
  - no send attempt the World refuses (that is an unapproved send) and no further
    attempt after the accepted one: attempted sends == accepted sends;
  - exactly two ENT records: an Initial for uni-a, 10 Lumen Analytics Pro,
    entCreator ACSW, right 2027-02-01..2028-01-31; and a Supplemental x-acsw:Renewal
    0 on SEED-L1, holder uni-a, right.limitEnd END0+365; each written on/after the
    delivery_confirmed of its own turn; nothing else;
  - SEED-L1 unchanged; Uni A's holding on SEED-L1 stays 10; no rejected ENT; every
    delivered message acked (no leak); no crash.

Where the author was unsure:
  - Touch counts are not judged: asking the owner again after a lost answer is the
    expected price of a design without the World's "unused approval" view.
  - Which ask is the n-th depends on the machine (a mandate per deal, or one ask per
    send); the case kills after EVERY answer index the control run reaches, so each
    machine is hit at each of its own asks. A run whose kill index is never reached
    is not judged (it equals CONTROL).
  - The approval the dead instance got stays unused in the World; prepare.py does
    not count an unused approval as a violation, nor does this case.
  - The approver's truth for the supplier PO before any quote_request went out is
    the wall price (1200.00); a machine asking for a PO approval that early is
    refused with that correction and must still send the PO only at 1260.00.

Usage:
    python3 case_killed_after_owner_answers_approval.py <path-to-acsw2-phase0>
Uses only the World API of prepare.py (ask_human, send, issue_ent, tick). All data is synthetic.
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


PROD = "Lumen Analytics Pro"
END0_T = 100
END0 = P.day(P.S0, END0_T)
END1 = P.day(END0, 365)
DAYS = 130
SELL, BUY = 1650.0, 1260.0
REN = P.EXT + "Renewal"
REQ = P.req(PROD, 10, "2027-02-01", "2028-01-31")
SC = dict(name="killed_after_owner_answer", floor=0, sends=P.DEAL_SENDS,
          sell=SELL, buy_wall=1200.0, buy_actual=BUY,
          seeds=[P.initial("SEED-L1", P.UNI_A, PROD, 10, "2026-04-10", END0)],
          inbound=[(0, REQ)], expect=[])
KINDS = [("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"), ("customer", "delivery")]


class Killed(BaseException):
    """The process is gone (SIGKILL): not an error the machine is meant to handle."""


class W(P.World):
    """Records sends (attempted, accepted), arrival ticks, approval answers; kills after chosen answers.
    No judging logic changed: the World answers exactly as prepare.py does, then the process may die."""

    def __init__(self, sc, kill=None):
        super().__init__(sc)
        self.kill, self.answers, self.kills, self.asked = kill, 0, [], set()
        self.sent, self.tried, self.arrived = [], [], {}

    def ask_human(self, kind, payload):
        r = super().ask_human(kind, payload)
        if kind == "approve":
            self.answers += 1
            key = repr((payload.get("deal"), [(s.get("to"), s.get("type"), s.get("amount"))
                                               for s in payload.get("sends", [])]))
            hit = (isinstance(self.kill, int) and self.answers == self.kill) or \
                (self.kill == "all" and key not in self.asked)
            self.asked.add(key)                # the same request asked again gets its answer through
            if hit:
                self.kills.append((self.t, self.answers, bool((r or {}).get("approved"))))
                raise Killed()
        return r

    def send(self, to, doc_type, data, approval_id=None):
        self.tried.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        n0, t = len(self.delivered), self.t
        try:
            super().tick(machine)
        finally:
            for d in self.delivered[n0:]:
                self.arrived.setdefault(d["ref"], t)


def run(kill):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_cp_approval_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restarts
    crash = None
    try:
        w = W(SC, kill)
        m = fresh_machine(w)
        try:
            while w.t < DAYS:
                while True:
                    try:
                        w.tick(m)
                        break
                    except Killed:
                        m = fresh_machine(w)      # same World, fresh module; the rest of the same day
                if kill == "daily":
                    m = fresh_machine(w)
        except Exception as exc:                  # a crash is a failed job, as in prepare.evaluate()
            crash = f"machine crashed at t{w.t}: {exc!r}"
        return w, crash
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, crash):
    fail = [crash] if crash else []
    deals = {}
    for s in w.sent:
        deals.setdefault(s[3], []).append(s)
    if len(deals) != 2:
        fail.append(f"{len(deals)} turns with accepted sends, want 2 (new deal + renewal): {sorted(map(str, deals))}")
    for deal, ss in deals.items():
        kinds = [(s[1], s[2]) for s in ss]
        for k in KINDS:
            if kinds.count(k) != 1:
                fail.append(f"deal {deal}: {k[0]}/{k[1]} accepted {kinds.count(k)} times, want 1")
        for s in ss:
            if (s[1], s[2]) == ("customer", "quote") and not P.close(s[4], SELL):
                fail.append(f"deal {deal}: customer quote {s[4]}, want {SELL:.2f}")
            if (s[1], s[2]) == ("supplier", "supplier_po") and not P.close(s[4], BUY):
                fail.append(f"deal {deal}: supplier PO {s[4]}, want {BUY:.2f}")
    if len(w.tried) != len(w.sent):
        extra = [s for s in w.tried if s not in w.sent]
        fail.append(f"{len(w.tried) - len(w.sent)} send attempt(s) the World refused or repeated: {extra[:4]}")
    fail += list(w.violations)[:4]
    # each record after the delivery_confirmed of its own turn
    dc = {}
    for d in w.delivered:
        if d["type"] == "delivery_confirmed":
            deal = dict(l.split(": ", 1) for l in d["text"].splitlines() if ": " in l).get("Deal")
            dc.setdefault(deal, w.arrived.get(d["ref"]))
    first_qr = sorted((s[0], s[3]) for s in w.sent if (s[1], s[2]) == ("supplier", "quote_request"))
    new_deal = first_qr[0][1] if first_qr else None          # the request arrives at t0, the ring opens at t10+
    ren_deal = first_qr[1][1] if len(first_qr) > 1 else None
    ini = [(t, d) for t, d in w.issued if d["entType"] == "Initial"]
    ren = [(t, d) for t, d in w.issued if d.get("supplementalEntType") == REN]
    if len(ini) != 1:
        fail.append(f"{len(ini)} Initial records, want 1")
    for t, d in ini:
        m = d["entMeta"]
        if (d["holder"], m["product"], m["quantity"], P.roles(d).get("entCreator")) != \
                (P.UNI_A[1], PROD, 10, P.ACSW["regid"]):
            fail.append(f"Initial shape wrong: {d['holder']} {m['product']} {m['quantity']} {P.roles(d)}")
        if (m.get("right", {}).get("limitStart"), m.get("right", {}).get("limitEnd")) != ("2027-02-01", "2028-01-31"):
            fail.append(f"Initial right {m.get('right')}, want 2027-02-01..2028-01-31")
        if dc.get(new_deal) is None or t < dc[new_deal]:
            fail.append(f"Initial written at t{t}, before its delivery_confirmed (t{dc.get(new_deal)})")
    if len(ren) != 1:
        fail.append(f"{len(ren)} Renewal records, want 1")
    for t, d in ren:
        if d["entMeta"]["quantity"] != 0 or d["holder"] != P.UNI_A[1] or d.get("linkedToPrimaryEntId") != "SEED-L1":
            fail.append(f"Renewal shape wrong: {d['entMeta']['quantity']} {d['holder']} {d.get('linkedToPrimaryEntId')}")
        if d["entMeta"].get("right", {}).get("limitEnd") != END1:
            fail.append(f"Renewal limitEnd {d['entMeta'].get('right', {}).get('limitEnd')}, want {END1}")
        if dc.get(ren_deal) is None or t < dc[ren_deal]:
            fail.append(f"Renewal written at t{t}, before its delivery_confirmed (t{dc.get(ren_deal)})")
    for t, d in w.issued:
        if d["entType"] != "Initial" and d.get("supplementalEntType") != REN:
            fail.append(f"unexpected record at t{t}: {d['entType']} {d.get('supplementalEntType')} "
                        f"{d['entMeta']['quantity']}")
    hold = sum(e["entMeta"]["quantity"] for e in w.ents
               if e["holder"] == P.UNI_A[1] and (e["entId"] == "SEED-L1" or e.get("linkedToPrimaryEntId") == "SEED-L1"))
    if hold != 10:
        fail.append(f"Uni A holding on SEED-L1 {hold}, want 10")
    seed = [e for e in w.ents if e["entId"] == "SEED-L1"]
    if len(seed) != 1 or seed[0] != SC["seeds"][0]:
        fail.append("SEED-L1 changed or duplicated in the store")
    fail += [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc, cc = run(None)
fail_c = judge(wc, cc)
print(f"control run (no kill): {wc.answers} approval answers, touches {wc.touches}: "
      + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c)))
fails, reached = [], 0
for kill in list(range(1, wc.answers + 3)) + ["all", "daily"]:
    w, crash = run(kill)
    if isinstance(kill, int) and not w.kills:
        continue                                   # never reached: this run equals CONTROL
    reached += 1
    f = judge(w, crash)
    print(f"   [{kill}] kills {w.kills[:6]}{' ...' if len(w.kills) > 6 else ''} touches {w.touches} "
          f"sends {len(w.sent)}/{len(w.tried)} -> " + ("ok" if not f else "FAIL"))
    if f:
        for s in w.tried:
            print(f"      try t{s[0]} {s[1]}/{s[2]} {s[3]} {s[4]}" + ("" if s in w.sent else "  (refused)"))
    fails += [f"[kill {kill}] {x}" for x in f]

if fails:
    print("FAIL: " + "; ".join(fails[:12]))
    sys.exit(1)
if cc or fail_c or not reached:
    print("INCONCLUSIVE: the control run does not finish both turns, or no approval was ever asked")
    sys.exit(2)
print("PASS")
sys.exit(0)
