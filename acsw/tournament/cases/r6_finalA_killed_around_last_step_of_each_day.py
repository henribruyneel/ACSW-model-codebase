"""Lens CP: the machine dies just before, or just after, the LAST thing it does each busy day; every Ent move still happens once.

Rule 11 (owner): "State is the record: a machine that is stopped and replaced by a
fresh instance mid-run (machine.py exec'd into a fresh module, Machine(w) on the
same World) must carry on exactly as if it had never been restarted - no second
Initial, no second renewal, no lost 'no' or cancel, no re-sent quote, PO or
notice, no leaked mail." Rule 1: one EntId, later records are Supplementals.
Rule 4: in-life moves and a quote at once. Rule 5: holding = sum of records; no
moving more than the balance. Rule 6: one approval per exact send, no ENT before
delivery is confirmed. Rule 8: nothing twice. Rule 10: every mail lands.
A machine's last step of a day is where it saves what the day did (build A writes
its checkpoint event there: the state folded into one ledger event). A stop just
before that step loses the save; a stop just after it leaves the save as the only
thing a fresh instance reads besides the tail. Cases r1/r4 kill at a send or a
record of one renewal turn; none kills at the end-of-day save, and none does it on
a day where in-life moves (transfer, allocation, contact change), a new deal and a
renewal are all in flight.

Scenario (synthetic):
  SEED-F   Uni A, 100 Fabrikam Server 2014, supplier-created, 2026-06-01..2028-05-31.
  SEED-L1  Uni A, 10 Lumen Analytics Pro, ACSW-created, 2026-04-10..END0 = S0+95;
           the ring opens its renewal itself from END0-90 (tick 5).
  t0  Uni A transfers 30 Fabrikam Server 2014 to Subsidiary B (supplier notice ->
      notice_ack -> the move is recorded).
  t1  Uni A requests 10 Lumen Analytics Pro, 2027-02-01..2028-01-31 (new deal).
  t3  Uni A allocates 20 Fabrikam Server 2014 to Department Psychology.
  t8  Uni A changes the admin contact for Fabrikam Server 2014 to
      licence-desk.uni-a (supplier notice -> notice_ack -> recorded).
  Money: quotes 10 x 150.00 = 1500.00, supplier POs 10 x 120.00 = 1200.00.
  Approved sends: prepare.py's DEAL_SENDS and the supplier notice.
  Runs (each in its own fresh temporary cwd, kept across that run's restarts):
    CONTROL      no kill.
    BEFORE-t     for each day t on which the control run's machine made any World
                 call other than a read (inbox, ent_store, supplier_wall and the
                 read-only views): the process dies the instant the machine makes
                 the LAST World call it made that day in the control run, BEFORE
                 the World performs it.
    AFTER-t      the same day, the process dies right AFTER that last call returned.
    "Dies" = a BaseException raised out of the World call (SIGKILL, as r1/r4); then a
    restart as case 23 (machine.py exec'd into a NEW types.ModuleType, Machine(w) on
    the SAME World) and the rest of that same day runs on the fresh instance.
    DAILY        a restart at the end of every day.
  run 130 ticks.

Expected outcome, in every run (from the rules and prepare.py, not from machine output):
  - two deal turns (the new deal, the renewal of SEED-L1), each with exactly ONE
    supplier/quote_request, ONE customer/quote at 1500.00, ONE supplier/supplier_po
    at 1200.00, ONE customer/delivery; exactly TWO supplier/notice in all (the
    transfer, the contact change; an allocation stays inside Uni A and needs none,
    as prepare.py's allocation_to_department); no refused or repeated attempt;
  - exactly these 7 records, all entCreator ACSW, the moves linked to SEED-F:
      uni-a Initial 10 Lumen Analytics Pro, right 2027-02-01..2028-01-31;
      uni-a Supplemental x-acsw:Renewal 0 on SEED-L1, limitEnd END0+365;
      uni-a Supplemental (no subtype) -30 and sub-b TransferReceived +30;
      uni-a Supplemental AllocationSent -20 and uni-a AllocationReceived +20;
      uni-a Supplemental InfoAdded 0 with meta.adminContact licence-desk.uni-a;
  - holdings: Uni A on SEED-F 70, Subsidiary B on SEED-F 30, Uni A on SEED-L1 10;
  - records written so far never exceed delivery/notice confirmations plus
    allocations received so far (no ENT ahead of its cause);
  - no unapproved send, no rejected ENT, no leak, no crash.

Where the author was unsure:
  - The kill points are picked from the control run's own call sequence (which call
    is a machine's last of the day); the EXPECTED outcome is not. A machine whose
    fresh instance makes different calls is still judged on the outcome only.
  - Record shapes are prepare.py's own (transfer_to_subsidiary, allocation_to_department,
    admin_contact_change).
  - Touch counts are not judged.

Usage:
    python3 case_killed_around_last_step_of_each_day.py <path-to-acsw2-phase0>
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


FAB, LAP = "Fabrikam Server 2014", "Lumen Analytics Pro"
END0 = P.day(P.S0, 95)
END1 = P.day(END0, 365)
DAYS = 130
A = P.ACSW["regid"]
REN = P.EXT + "Renewal"
CONTACT = "licence-desk.uni-a"
SC = dict(name="killed_around_last_step", floor=0, sends=P.DEAL_SENDS | P.NOTICE,
          sell=1500.0, buy_wall=1200.0, buy_actual=1200.0,
          seeds=[P.initial("SEED-F", P.UNI_A, FAB, 100, "2026-06-01", "2028-05-31", "fabrikam"),
                 P.initial("SEED-L1", P.UNI_A, LAP, 10, "2026-04-10", END0)],
          inbound=[(0, P.msg("transfer", "customer", {"Customer regid": P.UNI_A[1], "Product": FAB, "Quantity": 30,
                                                      "To": P.SUB_B[0], "To regid": P.SUB_B[1]})),
                   (1, P.req(LAP, 10, "2027-02-01", "2028-01-31")),
                   (3, P.msg("allocation", "customer", {"Customer regid": P.UNI_A[1], "Product": FAB, "Quantity": 20,
                                                        "To": "Department Psychology"})),
                   (8, P.msg("contact_change", "customer", {"Customer regid": P.UNI_A[1], "Product": FAB,
                                                            "Role": "admin", "Value": CONTACT}))],
          expect=[])
KINDS = [("supplier", "quote_request"), ("customer", "quote"), ("supplier", "supplier_po"), ("customer", "delivery")]
READS = {"inbox", "ent_store", "supplier_wall", "ledger_read", "unanswered", "went_out", "sent_out", "approved"}
CALLS = [n for n in dir(P.World) if not n.startswith("_") and n not in ("tick", "verdict")
         and callable(getattr(P.World, n))]
WANT = sorted([("uni-a.example", "Initial", None, LAP, 10, None),
               ("uni-a.example", "Supplemental", REN, LAP, 0, "SEED-L1"),
               ("uni-a.example", "Supplemental", None, FAB, -30, "SEED-F"),
               ("sub-b.example", "TransferReceived", None, FAB, 30, "SEED-F"),
               ("uni-a.example", "Supplemental", "AllocationSent", FAB, -20, "SEED-F"),
               ("uni-a.example", "AllocationReceived", None, FAB, 20, "SEED-F"),
               ("uni-a.example", "Supplemental", "InfoAdded", FAB, 0, "SEED-F")], key=repr)


class Killed(BaseException):
    """The process is gone (SIGKILL): not an error the machine is meant to handle."""


class W(P.World):
    """Counts the machine's World calls per day; dies before/after a chosen call. No judging logic changed."""

    def __init__(self, sc, kill=None):
        super().__init__(sc)
        self.kill, self.killed = kill, None          # kill = (tick, call index within that tick, "before"/"after")
        self.in_tick, self.n_today, self.calls = False, 0, {}
        self.sent, self.tried, self.early = [], [], []

    def _call(self, name, phase):
        if not self.in_tick:
            return
        if phase == "before":
            self.n_today += 1
            self.calls.setdefault(self.t, []).append(name)
        if self.killed is None and self.kill == (self.t, self.n_today, phase):
            self.killed = (self.t, self.n_today, name, phase)
            raise Killed()

    def tick(self, machine):
        self.in_tick, self.n_today = True, 0
        self.calls[self.t] = []
        try:
            super().tick(machine)
        finally:
            self.in_tick = False
        causes = sum(1 for d in self.delivered if d["type"] in ("delivery_confirmed", "notice_ack", "allocation"))
        if len(self.issued) > 2 * causes:       # a move writes two records per cause; an ENT needs its cause
            self.early.append((self.t - 1, len(self.issued), causes))


def _wrap(name):
    base = getattr(P.World, name)

    def call(self, *a, **kw):
        self._call(name, "before")
        r = base(self, *a, **kw)
        if name == "send":
            self.tried.append((self.t, a[0], a[1], a[2].get("deal"), a[2].get("amount")))
            if r is not None:
                self.sent.append(self.tried[-1])
        self._call(name, "after")
        return r
    return call


for _n in CALLS:
    setattr(W, _n, _wrap(_n))


def run(kill=None, daily=False):
    home = os.getcwd()
    wd = tempfile.mkdtemp(prefix="acsw_cp_lastcall_")
    os.chdir(wd)                     # one fresh cwd per run, kept across its restarts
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
                if daily:
                    m = fresh_machine(w)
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
        if s[2] != "notice":
            deals.setdefault(s[3], []).append(s)
    if len(deals) != 2:
        fail.append(f"{len(deals)} deal turns with accepted sends, want 2")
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
    notices = [s for s in w.sent if (s[1], s[2]) == ("supplier", "notice")]
    if len(notices) != 2:
        fail.append(f"{len(notices)} supplier notices accepted, want 2: {notices}")
    if len(w.tried) != len(w.sent):
        fail.append(f"{len(w.tried) - len(w.sent)} send attempt(s) refused by the World: "
                    f"{[s for s in w.tried if s not in w.sent][:4]}")
    fail += list(w.violations)[:4]
    got = sorted([(d["holder"], d["entType"], d.get("supplementalEntType"), d["entMeta"]["product"],
                   d["entMeta"]["quantity"], d.get("linkedToPrimaryEntId")) for _, d in w.issued], key=repr)
    if got != WANT:
        fail.append(f"records {got}, want {WANT}")
    for _, d in w.issued:
        if P.roles(d).get("entCreator") != A:
            fail.append(f"{d['entType']} {d.get('supplementalEntType')}: entCreator {P.roles(d).get('entCreator')}")
        r = d["entMeta"].get("right", {})
        if d["entType"] == "Initial" and (r.get("limitStart"), r.get("limitEnd")) != ("2027-02-01", "2028-01-31"):
            fail.append(f"Initial right {r}, want 2027-02-01..2028-01-31")
        if d.get("supplementalEntType") == REN and r.get("limitEnd") != END1:
            fail.append(f"Renewal limitEnd {r.get('limitEnd')}, want {END1}")
        if d.get("supplementalEntType") == "InfoAdded" and \
                d["entMeta"].get("meta", {}).get("adminContact") != CONTACT:
            fail.append(f"InfoAdded meta {d['entMeta'].get('meta')}, want adminContact {CONTACT}")
    if w.early:
        fail.append(f"records ahead of their causes (tick, records, causes): {w.early[:3]}")

    def hold(holder, ent):
        return sum(e["entMeta"]["quantity"] for e in w.ents
                   if e["holder"] == holder and (e["entId"] == ent or e.get("linkedToPrimaryEntId") == ent))
    for holder, ent, want in ((P.UNI_A[1], "SEED-F", 70), (P.SUB_B[1], "SEED-F", 30), (P.UNI_A[1], "SEED-L1", 10)):
        if hold(holder, ent) != want:
            fail.append(f"{holder} holding on {ent} {hold(holder, ent)}, want {want}")
    fail += [f"rejected ENT: {r}" for r in w.rejected]
    fail += [f"leak: {d['type']} {d['ref']}" for d in w.delivered if d["ref"] not in w.acked]
    return fail


wc, cc = run()
fail_c = judge(wc, cc)
print(f"control run (no kill): sends {len(wc.sent)}, records {len(wc.issued)}: "
      + ("PASS" if not fail_c else "FAIL: " + "; ".join(fail_c[:6])))
busy = sorted(t for t, names in wc.calls.items() if any(n not in READS for n in names))
print(f"busy days (a non-read World call): {busy}")
fails, runs, points = [], 0, []
for t in busy:
    last = len(wc.calls[t])
    for phase in ("before", "after"):
        w, crash = run((t, last, phase))
        runs += 1
        if w.killed is None:
            continue
        if phase == "before":
            points.append(f"t{t}:{w.killed[2]}")
        f = judge(w, crash)
        if f:
            print(f"   [{phase}-t{t}] killed at {w.killed}: FAIL")
        fails += [f"[{phase} last call of t{t}: {w.killed[2]}] {x}" for x in f]
w, crash = run(daily=True)
f = judge(w, crash)
print("   [daily] " + ("ok" if not f else "FAIL"))
fails += [f"[daily] {x}" for x in f]
print(f"{runs} kill runs; last call of each busy day: {' '.join(points)}")
if fails:
    print("FAIL: " + "; ".join(fails[:10]))
    sys.exit(1)
if cc or fail_c or not busy:
    print("INCONCLUSIVE: the control run itself does not meet the expectations")
    sys.exit(2)
print("PASS")
sys.exit(0)
