# Decisions

Lines dated before 2026-12-12 were carried over from `CLAUDE.md` and the commit history when this
log was started; each date is the one the record gives for the decision, or else when it was recorded there. "Not recorded" means the record does not say who
decided.

2026-12-07 — Build tool #4: which Texas critical facilities most need backup power, whether they would qualify for the Texas Backup Power Package Program, at what size and cost, and their ozone-season generator emissions — one of the North Texas screening tools — Jones
2026-12-07 — Statewide, with an NCTCOG section: results/tables/ is Texas and results/tables/nctcog/ the section; meta.json stays NCTCOG because the demo reads it — same pattern as tool #5 — Jones
2026-12-07 — Rank by stated need columns, not a weighted composite score — the retired DFW v1 priority score is the cautionary example — not recorded
2026-12-07 — Size with NREL REopt rather than a new optimiser; sizes are labelled screening estimates until REopt runs — reason not recorded — not recorded
2026-12-07 — REopt cost ratios from the NCTCOG sample are applied statewide, labelled so — reason not recorded — Jones
2026-12-07 — Cap EAGLE-I customers out at each county's modelled customers and flag the reading — EAGLE-I over-reports in about half of Texas counties — not recorded
2026-12-07 — Repository made public — reason not recorded — Jones
2026-12-08 — Generators priced as natural gas at $812.50/kW: REopt's $650/kW diesel default × NREL's gas/diesel ratio 1,000/800 (NREL/TP-6A50-72509); the $650 REopt sample is repriced with REopt's sizes held — the program bars diesel — Jones
2026-12-08 — Run a statewide REopt sample for the climate zones outside NCTCOG (407 facilities; commit f23ee43); the NCTCOG ratios stay in use until its results are folded in — reason not recorded — Jones
2026-12-13 — Project type: PI-led; Jones is first author — the tools are the PI's idea, carried through by the PI with AI tools — Jones
2026-12-29 — Texas costs use the statewide REopt runs; zone 3A keeps the NCTCOG ratios — Jones. By kind and climate zone rather than pooled by kind, because each zone got about 16 runs per kind whatever its size, so pooling under-counts Houston's zone — Claude, reported to Jones
