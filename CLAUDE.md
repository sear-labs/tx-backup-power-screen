# tx-backup-power-screen conventions

The portable standard governs this repo. Read it before working here:
https://github.com/sear-labs/code-standard    canonical - same from any machine

# Part 11 - This project specifically

**Archetype A** (batch pipeline). Tool #4 of the North Texas screening tools
(Jones, via the TES chat, 2026-12-07; "Yes to 4", 2026-12-07): which critical
facilities in Texas (NCTCOG as a section) most need backup power, whether they
would qualify for the Texas Backup Power Package Program, what size and cost,
and what their generators would emit in ozone season. Website demo to be
planned with the "Website erickjonesphd.com" chat once results exist.

**The program, from primary sources (read 2026-12-07):**

- Created by SB 2627 (88th Leg., 2023): Utilities Code (PURA) ss. 34.0201-
  34.0205; $1.8B cap for Subchapter B grants and loans (s. 34.0106(e)(3)).
  Rule 16 TAC s. 25.513, adopted 2026-05-07, effective 2026-05-27 (Texas
  Register 2026-05-22, TRD-202601961; PUCT Project 59024). Applications not
  open as of 2026-12-07: approved vendors must be procured first.
- **Eligible types are a closed list**, s. 25.513(b)(1)(C)(i)-(vi): hospital,
  ambulance dispatch, healthcare treatment, police, fire, critical water or
  wastewater; medical, hospice, nursing, assisted living, dialysis; heating or
  cooling centre, storm or homeless shelter; evacuation-route fuel station, or
  a gas station or grocery in a low-access area (USDA Food Access Research
  Atlas); 911 / emergency-alert communications; anything else a local
  governing body designates by letter (schools, libraries, food banks,
  churches...). Excluded: private schools, for-profits not directly serving
  public safety and health, residences, industrial load.
- **Size:** the lesser of 100% of critical load or 2.5 MW of critical load.
  No minimum. **Grant:** at most $500 per kW of deliverable backup capacity;
  the rest may be a loan (1-5 years, up to 100% forgivable). No cost share.
- **Technology:** natural gas or propane **with** PV **and** battery, behind
  one meter, 48 continuous hours islanded without refuelling, natural gas
  first where on site. No diesel. No sizing formula for PV or battery
  (removed at adoption; vendors choose). **No emissions requirement**, so the
  ozone-season NOx here is information for nonattainment counties, not an
  eligibility test.
- **PUCT ranks first come, first served**, with evaluation factors (cost,
  timeline, criticality and people served, regional need, applicant
  resources, existing backup, credit). Outage history and social
  vulnerability are **not** PUCT factors. This screen's need ranking is
  ours, for outreach; say so wherever it is shown.

**Decisions:**

- Rank by stated need columns, not a weighted composite score (the retired
  DFW v1 priority score is the cautionary example; same rule as tool #5).
- Size with NREL REopt (do not write a new optimiser). Until NREL_API_KEY is
  set, sizes are screening estimates and labelled so.
- **Statewide, with an NCTCOG section** (Jones, relayed by the TES chat,
  2026-12-07; same pattern as tool #5). results/tables/ is Texas,
  results/tables/nctcog/ the section; meta.json stays NCTCOG because the
  demo reads it, meta_texas.json is Texas. REopt ratios are by kind and climate
  zone: 3A from the NCTCOG sample, the other zones from the statewide sample
  (`calibrate.py`; Jones, 2026-12-29). Building loads use one
  ComStock county per climate zone. Any change must leave the NCTCOG
  facility table identical unless the change is meant to move it.
- EAGLE-I over-reports customers out in about half of Texas counties: readings
  are capped at the county's modelled customers and flagged
  (`reported_over_customers`). Do not treat Big Bend county outage figures as
  real.
- **Generators are priced as natural gas** (Jones, relayed by the TES chat,
  2026-12-08): $812.50/kW, REopt's $650/kW diesel default x NREL's
  gas/diesel ratio (1,000/800, NREL/TP-6A50-72509). The NCTCOG REopt sample ran at
  $650/kW (`reopt.generator_per_kw_in_sample`); calibration reprices it with
  REopt's sizes held rather than re-running REopt. Re-run REopt only if the
  generator share of its capital cost (about 4%) stops being small.

**Four-axes answers (standard Part 2c):** actively developed, one writer
for now, not in a syncing folder, published to `sear-labs` (public since 2026-12-07, Jones: "push the tools public"; full history checked first).
