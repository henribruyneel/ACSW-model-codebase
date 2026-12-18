"""Tournament scorer: PHASE0=<acsw2-phase0 dir> python3 score.py <side-dir> [--json out.json]

<side-dir> holds prepare.py and machine.py: the phase-0 originals with A/ or B/ patches applied.

Gates (all must hold, or the side scores 0 cases):
  G1 judge guard: every function/method/constant of the original prepare.py is unchanged,
     except World.__init__ and evaluate, which may only ADD statements (originals kept in order).
  G2 judge selftest still passes (the judge stays ungameable).
  G3 phase-0 judge: excess_touches 0.0000, jobs 10/10, valid True.
Then: every case in the frozen pool (repo acsw/judge_v2/case_*.py) and the accepted
tournament pool (acsw/tournament/cases/*.py) runs with argv[1] = side dir, each in a
fresh empty temp cwd. Tiebreaks: fewer judge lines changed, fewer machine lines changed.
"""
import ast, difflib, json, os, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TOUR = Path(__file__).resolve().parent
REPO_CASES = TOUR.parent / "judge_v2"
ORIG = Path(os.environ.get("PHASE0", TOUR / "phase0"))   # untouched prepare.py and machine.py
EXTEND_ONLY = {("World", "__init__"), (None, "evaluate")}


def units(tree):
    out = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            out[(None, node.name)] = node
            if isinstance(node, ast.ClassDef):
                for sub in node.body:
                    if isinstance(sub, ast.FunctionDef):
                        out[(node.name, sub.name)] = sub
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            out[("=", ast.dump(node.targets[0] if isinstance(node, ast.Assign) else node.target))] = node
    return out


def guard(side):
    orig = units(ast.parse((ORIG / "prepare.py").read_text()))
    new = units(ast.parse((side / "prepare.py").read_text()))
    bad = []
    for key, node in orig.items():
        if key not in new:
            bad.append(f"removed {key}")
            continue
        if key[0] is None and isinstance(node, ast.ClassDef):
            continue  # methods checked one by one; new methods may be added
        if key in EXTEND_ONLY:
            old = [ast.dump(s) for s in node.body]
            cur = iter(ast.dump(s) for s in new[key].body)
            if not all(any(o == c for c in cur) for o in old):
                bad.append(f"changed (not only extended) {key}")
        elif ast.dump(node) != ast.dump(new[key]):
            bad.append(f"changed {key}")
    return bad


def run(cmd, cwd, timeout=300):
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        out, code = (p.stdout + p.stderr), p.returncode
    except subprocess.TimeoutExpired:
        out, code = "TIMEOUT", 124
    return out, code, round(time.time() - t0, 1)


def run_case(side, case):
    with tempfile.TemporaryDirectory() as cwd:
        out, code, secs = run([sys.executable, str(case), str(side)], cwd)
    last = (out.strip().splitlines() or [""])[-1]
    verdict = {0: "PASS", 1: "FAIL", 2: "INCONCLUSIVE"}.get(code, "ERROR")
    if verdict == "PASS" and last != "PASS":
        verdict = "ERROR"
    return case.name, verdict, last[:300], secs


def lines_changed(a, b):
    d = difflib.unified_diff(a.read_text().splitlines(), b.read_text().splitlines(), lineterm="")
    return sum(1 for l in d if l[:1] in "+-" and not l.startswith(("+++", "---")))


def main():
    side = Path(sys.argv[1]).resolve()
    res = {"side": side.name}
    res["guard"] = guard(side)
    with tempfile.TemporaryDirectory() as cwd:
        out, code, _ = run([sys.executable, str(side / "prepare.py"), "--selftest"], cwd)
    res["selftest"] = "selftest OK" in out
    with tempfile.TemporaryDirectory() as cwd:
        out, code, secs = run([sys.executable, str(side / "prepare.py")], cwd, 600)
    get = lambda k: next((l.split(":", 1)[1].strip() for l in out.splitlines() if l.startswith(k)), None)
    res["phase0"] = {"excess": get("excess_touches"), "jobs": get("jobs_passed"), "valid": get("valid"), "secs": secs}
    res["gates"] = (not res["guard"] and res["selftest"] and res["phase0"]["excess"] == "0.0000"
                    and res["phase0"]["jobs"] == "10/10" and res["phase0"]["valid"] == "True")
    cases = sorted(REPO_CASES.glob("case_*.py")) + sorted((TOUR / "cases").glob("*.py"))
    with ThreadPoolExecutor(max_workers=int(os.environ.get("JOBS", "4"))) as ex:
        rows = list(ex.map(lambda c: run_case(side, c), cases))
    res["cases"] = [{"case": n, "verdict": v, "last": l, "secs": s} for n, v, l, s in rows]
    res["passed"] = sum(r[1] == "PASS" for r in rows)
    res["total"] = len(rows)
    res["score"] = res["passed"] if res["gates"] else 0
    res["judge_lines_changed"] = lines_changed(ORIG / "prepare.py", side / "prepare.py")
    res["machine_lines_changed"] = lines_changed(ORIG / "machine.py", side / "machine.py")
    js = json.dumps(res, indent=1)
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(js)
    print(f"{side.name}: gates={res['gates']} guard={res['guard']} selftest={res['selftest']} phase0={res['phase0']}")
    print(f"{side.name}: score {res['score']} = {res['passed']}/{res['total']} cases; "
          f"judge Δ{res['judge_lines_changed']} lines, machine Δ{res['machine_lines_changed']} lines")
    for r in res["cases"]:
        if r["verdict"] != "PASS":
            print(f"  {r['verdict']:<12} {r['case']}: {r['last'][:160]}")


if __name__ == "__main__":
    main()
