# Dummy deal on the helix — short design (2026-12-18)

Status: draft for Henri's approval. Nothing built yet.

## Intent
The first piece of Supply Wall 3.0 that actually exists: one made-up deal
walks the helix (Initial → Append → Append) as rows in an append-only ledger,
and the four laws are checked by machine. It proves the laws can be checked,
and that each check fails when its law is broken.

## Goals
- One synthetic deal, three turns (passes) on one ENT spine.
- Every turn written as event rows; the ENT layer issued only after the client confirms delivery.
- Four laws plus R = 0 as automatic checks, all passing on the clean deal.
- Four broken copies, one per law; each must fail on its own law.

## Non-goals
- No real vendors, clients, prices, VAT numbers, IBANs or e-mail addresses. All values are fake and labelled synthetic.
- No ENT XSD or standard text (paid; not invented). Field names say "reconcile with phase 0".
- No SharePoint, Copilot, Zendesk, Exact or CRM. Nothing sent or published.
- No knowledge loop, no swarm, no model training.

## Approaches
- **A. DuckDB + SQL checks (pick).** The handoff already uses a DuckDB log. Each law is a SQL query that returns the rows breaking it; empty = pass. Small, readable, no licence issues.
- B. Plain Python objects in memory. Quicker to start, but the laws would live in code, not in the ledger's own language.
- C. pm4py / OCEL tooling. Heavier and AGPL; not needed for one deal.

## Design
**Tables (OCEL-shaped, per ADR-001 Option G):** `event`, `object`, `event_object`,
`object_object`, keyed on `ent_id` (the spine, = ADR Deal ID) and `pass_id`
(one turn). `event_id` = hash of the event, its wall row and both regids, so
writing the same event twice changes nothing.

**The three turns:**
1. Pass 1, Initial: request in → PO-in (ENT draft written) → PO-out (draft 100% complete) → delivery confirmed → ENT0 issued. X1·X2 stamped at the client.
2. Pass 2, Append (change/allocation): same steps, new layer.
3. Pass 3, Append (renewal at Z(t)): opened at the renewal lead time (parameter; default 90 days, 60 noted as open).

**The checks:**
- L1 client clock: steps in order per pass, and every pass on the client's X1/X2/Z(t) clock.
- L2 append-only and idempotent: no update or delete; a duplicate insert adds nothing.
- L3 conservation: PO-in units = PO-out units = layer units; margin = euro difference.
- L4 closure: every pass ends in a confirmed delivery and an issued layer.
- R = rows missing + passes stalled + orphan rows = 0.

**Run:** one command prints a pass/fail table for the clean deal and the four broken copies.

**Where:** a new `acsw/dummy/` folder, kept apart from the CDM code. Not committed or pushed until Henri says so.

## Left to the builder
File layout, how the fixtures are written, and the exact wording of the output table.
