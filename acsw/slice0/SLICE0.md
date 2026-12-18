# SLICE 0 — Prove one claim, properly (orchestrator prompt)

Write in ~80% ASD-STE100. Report facts, not hopes. Lead with what did not work.

## Why this exists

Nothing in this project has been measured properly yet. All numbers since the quiz A/B are models. This slice measures ONE claim with an external grader, blind agents and an independent judge. If it works, the same protocol copies to the full system by changing only the task source.

## The claim (H1)

After a context reset in the middle of a task, an agent restarted with ONLY the state page finishes at least as many tasks (hidden tests) as an agent restarted with a compaction summary or with the full transcript, and uses fewer billed tokens after the reset.

H1 can fail. A null or negative result is a valid result.

## Roles (each is a subagent in .claude/agents/)

- `auditor` — read-only. Checks every claim, the harness and the logs. Finds leaks and mistakes. Runs before and after the experiment.
- `blind-runner` — knows nothing about this project. Gets only a task, a workspace and the context of one arm, labelled X, Y or Z. Does the work.
- `judge` — scores the runs. Sees arm labels X/Y/Z only, never the arm names. Uses hidden tests first, an LLM rubric only for what tests cannot check.

You (the orchestrator) are the only one who knows the label-to-arm mapping. Store it in `sealed/mapping.json`. Never pass it to a subagent.

## Arms

- Full transcript: the full pre-reset transcript is given to the restarted agent.
- Compaction summary: one fixed summary prompt, written in `protocol.md` before any run.
- State page: A (intended), B (current, each fact points to a file in evidence/), Gap, next step, "do not redo". Written only from verified facts.

Same model, tools, system prompt, task and reset point in every arm.

## Task source (choose in step 2)

Requirements: hidden tests the agent cannot see; tasks long enough that a reset in the middle loses real state; licence allows the use; runs on the machine Henri provides. Candidates: multi-step SciCode problems (later steps use earlier functions), SWE-rebench tasks. Reset point: a fixed turn or step, the same for all arms, written in `protocol.md`.

## Steps

1. Check the machine: Docker, API key present (yes/no only, never print it), cores, RAM. If something is missing, stop and say what.
2. Write `protocol.md`: claim, task source, task IDs (3 pilot + 20 main, chosen by a fixed seed), reset point, arms, metrics, primary metric, stopping rules, analysis plan. Commit it to git and record the commit hash. After this commit, the protocol never changes without Henri's written approval.
3. Build the logging proxy: every model request logs tokens by class (uncached input, cache write, cache read, output) from the API's own usage fields, plus the model ID and time. No token estimates anywhere.
4. Run `auditor` on the protocol and harness. Fix every BLOCKER. Re-run until none is left.
5. Run `judge` calibration (see judge.md). If the judge fails calibration, fix the judge, not the items.
6. Pilot: 3 tasks × 3 arms through `blind-runner` and `judge`. Check that the proxy totals equal the provider's billed totals for the pilot. Any mismatch is a BLOCKER.
7. Run `auditor` on the pilot logs and transcripts.
8. Write `report.html` (one self-contained page): failures first, what was set up, pilot numbers labelled as pilot, cost of the pilot, cost estimate for the 20-task run with arithmetic, decisions for Henri.
9. STOP. Wait for Henri's approval before the 20-task run.

## Phase 0 is done when

- The pilot ran end to end on 3 tasks in all 3 arms.
- Logged tokens match billed tokens exactly.
- The judge passed calibration.
- The auditor reports no open BLOCKER.
- A fresh agent can rerun the pilot from `protocol.md` alone.

## Rules

- Ask Henri first: spending above the cap he sets, accepting terms, anything that cannot be undone.
- Never let a subagent read graders, hidden tests, answer keys or `sealed/`.
- Never edit tests or graders. Never remove a failed run.
- Track the tokens and Henri-minutes spent building this slice itself.
