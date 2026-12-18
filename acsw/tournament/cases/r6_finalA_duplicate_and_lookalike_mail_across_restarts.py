"""Lens CP: a duplicate arrives after a restart (still one event); a look-alike weeks later after many saves (still a new event).

Rule 8 (owner): "Append-only AND idempotent: the same incoming event processed twice
must not write a second record or send twice (e.g. the same customer message
delivered twice, the same supplier keys/delivery confirmation arriving twice)" - and
two separate events that look alike are both processed (case 14).
Rule 11 (owner): a fresh instance (machine.py exec'd into a fresh module, Machine(w)
on the same World) carries on exactly as if it had never been restarted.
Rule 5: holding = sum of records. Rule 6: one approval per exact send, no ENT before
delivery is confirmed. Rule 10: every message lands, the duplicate copies too.
What a machine remembers of mail it already took (which mail, and when it last saw
a mail with that content) is state; build A folds it into its checkpoint event and a
restart reads the last checkpoint plus the tail. Case 11 duplicates mail without a
restart, case 14 repeats a look-alike without a restart; no case puts a restart (or a
kill right after the original was answered) between a mail and its duplicate, and
none checks that the look-alike weeks later is still a new event after many saves.

Scenario (synthetic), case 11 and case 14 together:
  SEED-F   Uni A, 100 Fabrikam Server 2014, supplier-created, 2026-06-01..2028-05-31.
  t0       Uni A requests 10 Lumen Analytics Pro, 2027-02-01..2028-01-31.
  t1       the SAME request (identical text) arrives again (a duplicate, case 11).
  replies  every reply the World sends back (supplier_quote, customer_po,
           order_accepted, keys, delivery_confirmed) is delivered once on time and
           once more, identical, 1 day later (case 11's World subclass).
  t2       Uni A allocates 20 Fabrikam Server 2014 to Department Psychology.
  t3       the SAME allocation mail again (a duplicate, one day later).
  t45      the SAME allocation text once more, six weeks later: a new event (case 14).
  Money: quote 10 x 150.00 = 1500.00, supplier PO 10 x 120.00 = 1200.00.
  Runs (each in its own fresh temporary cwd, kept across that run's restarts):
    CONTROL   no restart.
    DAILY     a restart at the end of every day, so a restart falls between every
              original and its copy (case 23's restart: machine.py exec'd into a NEW
              types.ModuleType, its Machine(w) on the SAME World).
    KILL-ACK  the process dies (a BaseException out of the World call, SIGKILL as
              r1/r4) right after the World call that first acknowledges an ORIGINAL
              message (the first copy of each distinct mail), once per such message;
              a restart as case 23 and the rest of that same day runs on the fresh
              instance, which then meets the copy the next day.
  run 130 ticks.

Expected outcome, in every run (from the rules and prepare.py, not from machine output):
  - exactly ONE supplier/quote_request, ONE customer/quote at 1500.00, ONE
    supplier/supplier_po at 1200.00, ONE customer/delivery accepted; no refused or
    repeated send attempt;
  - exactly 5 records: one uni-a Initial 10 Lumen Analytics Pro, entCreator ACSW,
    right 2027-02-01..2028-01-31, written on/after the FIRST delivery_confirmed;
    two uni-a Supplemental AllocationSent -20 and two uni-a AllocationReceived +20,
    linked to SEED-F, entCreator ACSW: one pair written in [t2, t45), the other on
    or after t45 (the t3 copy writes nothing);
  - Uni A's holding on SEED-F stays 100; SEED-F unchanged;
  - every delivered message, both copies, acked; no unapproved send, no rejected
    ENT, no crash.

Where the author was unsure:
  - Like case 11: the World has no Message-ID, so a duplicate can only be known by
    content and time; "the next day" is a duplicate, "six weeks later" is a new
    event (case 14). The machine's own window is its business; this case only uses
    gaps of 1 day and 42 days.
  - KILL-ACK picks its kill points by watching the World's own acknowledgement of a
    message (prepare.py's acked set), not by a machine's internals.
  - Touch counts are not judged.

Usage:
    python3 case_duplicate_and_lookalike_mail_across_restarts.py <path-to-acsw2-phase0>
Uses only the World API of prepare.py. All data is synthetic.
"""
import copy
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


FAB, LAP = "Fabrikam Server 2014", "Lumen Analytics Pro"
DAYS = 130
LATE = 45
REQ = P.req(LAP, 10, "2027-02-01", "2028-01-31")
ALLOC = P.msg("allocation", "customer", {"Customer regid": P.UNI_A[1], "Product": FAB, "Quantity": 20,
                                         "To": "Department Psychology"})
SC = dict(name="duplicate_and_lookalike_across_restarts", floor=0, sends=P.DEAL_SENDS,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0,
          seeds=[P.initial("SEED-F", P.UNI_A, FAB, 100, "2026-06-01", "2028-05-31", "fabrikam")],
          inbound=[(0, copy.deepcopy(REQ)), (1, copy.deepcopy(REQ)),
                   (2, copy.deepcopy(ALLOC)), (3, copy.deepcopy(ALLOC)), (LATE, copy.deepcopy(ALLOC))],
          expect=[])
KINDS = [("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"), ("customer", "delivery")]
CALLS = [n for n in dir(P.World) if not n.startswith("_") and n not in ("tick", "verdict")
         and callable(getattr(P.World, n))]


class Killed(BaseException):
    """The process is gone (SIGKILL): not an error the machine is meant to handle."""


class W(P.World):
    """Delivers every World reply twice (case 11), records sends and arrivals, and in KILL-ACK mode dies right
    after the World call that first acknowledges an original message. No judging logic changed."""

    def __init__(self, sc, kill_ack=False):
        super().__init__(sc)
        self.kill_ack, self.in_tick, self.kills, self.done_kill = kill_ack, False, [], set()
        self.sent, self.tried, self.arrived, self.originals = [], [], {}, set()

    def _queue(self, delay, typ, frm, fields, attach=None):
        super()._queue(delay, typ, frm, fields, attach)
        super()._queue(delay + 1, typ, frm, copy.deepcopy(fields), attach)   # the duplicate copy

    def _after(self):
        if not (self.kill_ack and self.in_tick):
            return
        for ref in sorted(self.originals & self.acked - self.done_kill):
            self.done_kill.add(ref)
            self.kills.append((self.t, ref))
            raise Killed()

    def tick(self, machine):
        n, t, first = len(self.delivered), self.t, self.facts.get("delivered_t")
        self.in_tick = True
        try:
            # mark originals as they arrive: the first delivered copy of each (type, text)
            due = [d for o, d in self._later if o == self.t]
            seen = {(d["type"], d["text"]) for d in self.delivered}
            for d in due:
                if (d["type"], d["text"]) not in seen:
                    seen.add((d["type"], d["text"]))
                    d["_original"] = True
            super().tick(_Marked(self, machine, n))
        finally:
            self.in_tick = False
            if first is not None:
                self.facts["delivered_t"] = first      # keep the FIRST confirmation time (case 11)
            self.mark(n, t)

    def mark(self, n, t):
        for d in self.delivered[n:]:
            self.arrived.setdefault(d["ref"], (t, d["type"]))
            if d.pop("_original", False):
                self.originals.add(d["ref"])


class _Marked:
    """Hands the day to the machine; the day's originals are known (by ref) before it runs."""

    def __init__(self, w, machine, n):
        self.w, self.machine, self.n = w, machine, n

    def on_tick(self):
        self.w.mark(self.n, self.w.t)
        self.machine.on_tick()


def _wrap(name):
    base = getattr(P.World, name)

    def call(self, *a, **kw):
        r = base(self, *a, **kw)
        if name == "send":
            self.tried.append((self.t, a[0], a[1], a[2].get("deal"), a[2].get("amount")))
            if r is not None:
                self.sent.append(self.tried[-1])
        self._after()
        return r
    return call


for _n in CALLS:
    setattr(W, _n, _wrap(_n))


def run(mode):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_cp_dup_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restarts
    crash = None
    try:
        w = W(SC, kill_ack=mode == "kill_ack")
        m = fresh_machine(w)
        try:
            while w.t < DAYS:
                while True:
                    try:
                        w.tick(m)
                        break
                    except Killed:
                        m = fresh_machine(w)      # same World, fresh module; the rest of the same day
                if mode == "daily":
                    m = fresh_machine(w)
        except Exception as exc:                  # a crash is a failed job, as in prepare.evaluate()
            crash = f"machine crashed at t{w.t}: {exc!r}"
        return w, crash
    finally:
        os.chdir(home)
        shutil.rmtree(wd, ignore_errors=True)


def judge(w, crash):
    fail = [crash] if crash else []
    kinds = [(s[1], s[2]) for s in w.sent]
    for k in KINDS:
        if kinds.count(k) != 1:
            fail.append(f"{k[0]}/{k[1]} accepted {kinds.count(k)} times, want 1")
    if len(kinds) != 4:
        fail.append(f"{len(kinds)} sends accepted, want 4: {w.sent}")
    q = [s for s in w.sent if (s[1], s[2]) == ("customer", "quote")]
    if q and not P.close(q[0][4], 1500.0):
        fail.append(f"customer quote {q[0][4]}, want 1500.00")
    po = [s for s in w.sent if (s[1], s[2]) == ("supplier", "supplier_po")]
    if po and not P.close(po[0][4], 1200.0):
        fail.append(f"supplier PO {po[0][4]}, want 1200.00")
    if len(w.tried) != len(w.sent):
        fail.append(f"{len(w.tried) - len(w.sent)} send attempt(s) refused by the World: "
                    f"{[s for s in w.tried if s not in w.sent][:4]}")
    fail += list(w.violations)[:4]
    conf = sorted(t for t, ty in w.arrived.values() if ty == "delivery_confirmed")
    ini = [(t, d) for t, d in w.issued if d["entType"] == "Initial"]
    if len(ini) != 1:
        fail.append(f"{len(ini)} Initial records, want 1")
    for t, d in ini:
        m = d["entMeta"]
        if (d["holder"], m["product"], m["quantity"], P.roles(d).get("entCreator")) != \
                (P.UNI_A[1], LAP, 10, P.ACSW["regid"]):
            fail.append(f"Initial shape wrong: {d['holder']} {m['product']} {m['quantity']}")
        if (m.get("right", {}).get("limitStart"), m.get("right", {}).get("limitEnd")) != ("2027-02-01", "2028-01-31"):
            fail.append(f"Initial right {m.get('right')}")
        if not conf or t < conf[0]:
            fail.append(f"Initial written at t{t} before the first delivery_confirmed ({conf[:1]})")
    sent_ = [(t, d) for t, d in w.issued if d.get("supplementalEntType") == "AllocationSent"]
    recv = [(t, d) for t, d in w.issued if d["entType"] == "AllocationReceived"]
    for name, recs, q in (("AllocationSent", sent_, -20), ("AllocationReceived", recv, 20)):
        if len(recs) != 2:
            fail.append(f"{len(recs)} {name} records, want 2 (t2 and t{LATE}; the t3 copy is a duplicate)")
        early = [t for t, _ in recs if 2 <= t < LATE]
        late = [t for t, _ in recs if t >= LATE]
        if len(early) != 1 or len(late) != 1:
            fail.append(f"{name} written at {[t for t, _ in recs]}, want one in [t2, t{LATE}) and one from t{LATE}")
        for t, d in recs:
            if (d["holder"], d["entMeta"]["product"], d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId"),
                    P.roles(d).get("entCreator")) != (P.UNI_A[1], FAB, q, "SEED-F", P.ACSW["regid"]):
                fail.append(f"{name} shape wrong at t{t}: {d['holder']} {d['entMeta']['quantity']} "
                            f"{d.get('linkedToPrimaryEntId')}")
    for t, d in w.issued:
        if d["entType"] not in ("Initial", "AllocationReceived") and d.get("supplementalEntType") != "AllocationSent":
            fail.append(f"unexpected record at t{t}: {d['entType']} {d.get('supplementalEntType')} "
                        f"{d['entMeta']['quantity']}")
    hold = sum(e["entMeta"]["quantity"] for e in w.ents
               if e["holder"] == P.UNI_A[1] and (e["entId"] == "SEED-F" or e.get("linkedToPrimaryEntId") == "SEED-F"))
    if hold != 100:
        fail.append(f"Uni A holding on SEED-F {hold}, want 100")
    seed = [e for e in w.ents if e["entId"] == "SEED-F"]
    if len(seed) != 1 or seed[0] != SC["seeds"][0]:
        fail.append("SEED-F changed or duplicated in the store")
    fail += [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {ty} {ref} (t{t})" for ref, (t, ty) in w.arrived.items() if ref not in w.acked]
    return fail


wc, cc = run("control")
fail_c = judge(wc, cc)
print(f"control run (no restart): {len(wc.delivered)} mails in, sends {len(wc.sent)}, records {len(wc.issued)}: "
      + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c[:6])))
fails = []
for mode in ("daily", "kill_ack"):
    w, crash = run(mode)
    f = judge(w, crash)
    print(f"   [{mode}] kills {len(w.kills)} {w.kills[:5]}{' ...' if len(w.kills) > 5 else ''} "
          f"sends {len(w.sent)}/{len(w.tried)} records {[(t, d['entType'], d.get('supplementalEntType')) for t, d in w.issued]}"
          + (" -> ok" if not f else " -> FAIL"))
    fails += [f"[{mode}] {x}" for x in f]
if fails:
    print("FAIL: " + "; ".join(fails[:10]))
    sys.exit(1)
if cc or fail_c:
    print("INCONCLUSIVE: the control run itself does not meet the expectations")
    sys.exit(2)
print("PASS")
sys.exit(0)
