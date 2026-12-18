"""Lens CP: a fresh instance every day for 400 days, 14 turns (12 new deals and two renewal turns); nothing lost, nothing twice.

Rule 11 (owner): "State is the record: a machine that is stopped and replaced by a
fresh instance mid-run (machine.py exec'd into a fresh module, Machine(w) on the
same World) must carry on exactly as if it had never been restarted - no second
Initial, no second renewal, ... no re-sent quote, PO or notice, no leaked mail."
Rule 1: one EntId per deal, born once. Rule 3: the ring opens each renewal itself,
at the end minus notice (<= 90 days before the end). Rule 6: one approval per exact
send, no ENT before delivery is confirmed. Rule 8: nothing processed or sent twice.
Rule 10: every incoming message lands.
Build A folds its state into a checkpoint event every N ledger events and a
restart reads only the last checkpoint plus the tail. Existing cases restart a
handful of times in runs of <= 130 days with one or two deals; none restarts every
day over a long run with more than ten deals open at once (deal ids past 9, so any
fold that reorders or drops part of the state, or a tail that misses an event,
shows here) and across two renewal turns.

Scenario (synthetic):
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+95.
           Turn 1 opens itself from END0-90 (tick 5); END1 = END0+365. Turn 2 opens
           itself from END1-90 (tick 370); END2 = END1+365.
  t0..t5   12 new requests from Uni A, two per day, each for 10 Lumen Analytics Pro
           (a second purchase of the same product is its own Ent, case 16), with
           its own two-year term: request i starts 2027-02-01 + 7*i days and ends
           729 days later (so none of these opens its own renewal inside the run).
  Money (prepare.py's wall): every quote 10 x 150.00 = 1500.00, every supplier PO
  10 x 120.00 = 1200.00; the supplier quotes the wall price.
  Runs (each in its own fresh temporary cwd, kept across that run's restarts):
    CONTROL  no restart.
    DAILY    at the end of EVERY day the instance is dropped (no shutdown hook)
             and a fresh one is built exactly as case 23 does it (machine.py exec'd
             into a NEW types.ModuleType, its Machine(w) on the SAME World): 400
             instances in all.
  run 400 ticks.

Expected outcome, in each run (from the rules and prepare.py, not from machine output):
  - 14 turns, each with exactly ONE supplier/quote_request, ONE customer/quote at
    1500.00, ONE supplier/supplier_po at 1200.00, ONE customer/delivery accepted
    (56 sends); no send attempt refused by the World or repeated;
  - exactly 12 Initials: holder uni-a, 10 Lumen Analytics Pro, entCreator ACSW,
    whose (limitStart, limitEnd) are exactly the 12 requested terms, one each;
  - exactly 2 Supplemental x-acsw:Renewal 0 on SEED-L1, holder uni-a, ending END1
    and END2, one each;
  - no other record (no Lapsed / Terminated: no term ends without a renewal and
    nobody said no; no deal-state notes, ADR-001);
  - at every tick, records written so far <= delivery_confirmed mails delivered so
    far (no ENT before its delivery is confirmed);
  - Uni A's holding on SEED-L1 stays 10; SEED-L1 unchanged; no rejected ENT; every
    delivered message acked (no leak); no crash.

Where the author was unsure:
  - Touch counts are not judged (a fresh instance may need to ask).
  - Build A's checkpoint interval is a deployment setting (ACSW_CHECKPOINT_EVERY);
    this case does not set it: the runner runs it with the default and with 1 and 3.
  - "Two-year term" requests are an ordinary multi-year licence; the renewal of
    those terms falls outside the run on purpose, so the expected record set is exact.

Usage:
    python3 case_restart_every_day_fourteen_turns_400_days.py <path-to-acsw2-phase0>
Uses only the World API of prepare.py. All data is synthetic.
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
END0 = P.day(P.S0, 95)
END1 = P.day(END0, 365)
END2 = P.day(END1, 365)
DAYS = 400
REN = P.EXT + "Renewal"
TERMS = [(P.day("2027-02-01", 7 * i), P.day(P.day("2027-02-01", 7 * i), 729)) for i in range(12)]
SC = dict(name="restart_every_day_fourteen_turns", floor=0, sends=P.DEAL_SENDS,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0,
          seeds=[P.initial("SEED-L1", P.UNI_A, PROD, 10, "2026-04-10", END0)],
          inbound=[(i // 2, P.req(PROD, 10, s, e)) for i, (s, e) in enumerate(TERMS)], expect=[])
KINDS = [("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"), ("customer", "delivery")]


class W(P.World):
    """Records sends (attempted, accepted) and per-tick counts of records and delivery confirmations."""

    def __init__(self, sc):
        super().__init__(sc)
        self.sent, self.tried, self.early = [], [], []

    def send(self, to, doc_type, data, approval_id=None):
        self.tried.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        r = super().send(to, doc_type, data, approval_id)
        if r is not None:
            self.sent.append((self.t, to, doc_type, data.get("deal"), data.get("amount")))
        return r

    def tick(self, machine):
        super().tick(machine)
        confirmed = sum(1 for d in self.delivered if d["type"] == "delivery_confirmed")
        if len(self.issued) > confirmed:
            self.early.append((self.t - 1, len(self.issued), confirmed))


def run(daily):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_cp_daily_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restarts
    crash = None
    try:
        w = W(SC)
        m = fresh_machine(w)
        try:
            for _ in range(DAYS):
                w.tick(m)
                if daily:
                    m = fresh_machine(w)      # same World, fresh module, fresh instance
        except Exception as exc:              # a crash is a failed job, as in prepare.evaluate()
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
    if len(deals) != 14:
        fail.append(f"{len(deals)} turns with accepted sends, want 14")
    for deal, ss in deals.items():
        kinds = [(s[1], s[2]) for s in ss]
        for k in KINDS:
            if kinds.count(k) != 1:
                fail.append(f"deal {deal}: {k[0]}/{k[1]} accepted {kinds.count(k)} times, want 1")
        for s in ss:
            if (s[1], s[2]) == ("customer", "quote") and not P.close(s[4], 1500.0):
                fail.append(f"deal {deal}: customer quote {s[4]}, want 1500.00")
            if (s[1], s[2]) == ("supplier", "supplier_po") and not P.close(s[4], 1200.0):
                fail.append(f"deal {deal}: supplier PO {s[4]}, want 1200.00")
    if len(w.tried) != len(w.sent):
        fail.append(f"{len(w.tried) - len(w.sent)} send attempt(s) refused by the World: "
                    f"{[s for s in w.tried if s not in w.sent][:4]}")
    fail += list(w.violations)[:4]
    ini = [d for _, d in w.issued if d["entType"] == "Initial"]
    terms = sorted((d["entMeta"].get("right", {}).get("limitStart"), d["entMeta"].get("right", {}).get("limitEnd"))
                   for d in ini)
    if terms != sorted(TERMS):
        fail.append(f"Initial terms {terms}, want exactly {sorted(TERMS)}")
    for d in ini:
        m = d["entMeta"]
        if (d["holder"], m["product"], m["quantity"], P.roles(d).get("entCreator")) != \
                (P.UNI_A[1], PROD, 10, P.ACSW["regid"]):
            fail.append(f"Initial shape wrong: {d['holder']} {m['product']} {m['quantity']} {P.roles(d)}")
    ren = [d for _, d in w.issued if d.get("supplementalEntType") == REN]
    ends = sorted(d["entMeta"].get("right", {}).get("limitEnd") for d in ren)
    if ends != [END1, END2]:
        fail.append(f"Renewal ends {ends}, want [{END1}, {END2}]")
    for d in ren:
        if d["entMeta"]["quantity"] != 0 or d["holder"] != P.UNI_A[1] or d.get("linkedToPrimaryEntId") != "SEED-L1":
            fail.append(f"Renewal shape wrong: {d['entMeta']['quantity']} {d['holder']} {d.get('linkedToPrimaryEntId')}")
    for t, d in w.issued:
        if d["entType"] != "Initial" and d.get("supplementalEntType") != REN:
            fail.append(f"unexpected record at t{t}: {d['entType']} {d.get('supplementalEntType')} "
                        f"{d['entMeta']['quantity']} link {d.get('linkedToPrimaryEntId')}")
    if w.early:
        fail.append(f"records ahead of delivery confirmations (tick, records, confirmed): {w.early[:3]}")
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


wc, cc = run(False)
fail_c = judge(wc, cc)
print(f"control run (no restart): sends {len(wc.sent)}, records {len(wc.issued)}, touches {wc.touches}: "
      + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c[:6])))
w, crash = run(True)
print(f"daily restarts: {DAYS} instances, sends {len(w.sent)}/{len(w.tried)}, records {len(w.issued)}, "
      f"touches {w.touches}")
for t, d in w.issued:
    if d["entType"] != "Initial":
        print("   ent", t, d["entCreationDate"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["quantity"],
              d["entMeta"].get("right", {}).get("limitEnd"))
fail = judge(w, crash)
print("PASS" if not fail else "FAIL: " + "; ".join(fail[:10]))
sys.exit(1 if fail else 0)
