# tx-backup-power-screen

Which critical facilities in Texas most need backup power (all 254 counties, with a section for the 16 North Central Texas (NCTCOG) counties), whether they fit the **Texas Backup Power Package Program**, and roughly what a system would be: its size, cost, the most grant it could get, and what its gas generator would emit over a 48-hour outage.

This is tool #4 of the North Texas screening tools. Status: **0.3.1 (statewide, 2026-12-07; gas generator cost, 2026-12-08). Costs are screening estimates calibrated against a stratified sample of 119 NREL REopt runs on NCTCOG facilities, by facility kind; the same ratios are applied statewide.**

## The program in brief

These points come from 16 TAC §25.513, adopted 2026-05-07, and Utilities Code §§34.0201–34.0205.
- **Eligible facilities:** a closed list:
  - hospitals, fire, police, ambulance dispatch, and water or wastewater plants;
  - nursing, assisted living, hospice and dialysis;
  - heating or cooling centres and storm or homeless shelters;
  - some fuel stations and groceries;
  - 911 and alert communications;
  - other facilities a local government designates.
- **System:** gas or propane, with solar and a battery, able to run 48 hours without refuelling. Its size is the facility's critical load, up to 2.5 MW.
- **Money:** a grant of at most $500 per kW; the rest can be a forgivable loan.
- **Selection:** the PUCT reviews applications first come, first served. Applications are not open yet (December 2026).

**This screen's ranking is for outreach, not a prediction of awards.** The PUCT does not weigh social vulnerability or outage history.

## Run

    pip install -e ".[dev]"
    python scripts/fetch_eaglei.py    # once: streams 8 yearly national outage files (~9 GB), keeps Texas
    python scripts/run_all.py
    python scripts/run_reopt.py       # stratified REopt sample (NREL_API_KEY; 1,000 calls an hour)
    python scripts/export_web.py      # results/web/ for the demo, with calibrated cost ranges

All settings and sources are in `config.yaml`. The inputs once marked "Check" (ozone counties, NOx limit, generator cost, ComStock stand-ins) were checked against primary sources on 2026-12-07; the comments there give each source and caveat.

## What it reports

`results/tables/` for Texas and `results/tables/nctcog/` for the NCTCOG section (committed deliberately, standard Part 1 rule 5):
- **`facilities.csv`:** one row per facility (12,211 in Texas, 2,487 in NCTCOG), sorted by the Social Vulnerability Index of its tract. Columns:
  - kind and program category;
  - size hint (beds, dialysis stations, units, shelter capacity);
  - tract social vulnerability, share 65+, disabled, no vehicle;
  - FEMA National Risk Index (overall, heat wave, winter weather, ice storm, tornado);
  - county outage history;
  - footprint, floor area, climate zone and estimated critical load;
  - generator, battery and PV sizes, cost, maximum grant and the loan for the rest;
  - outage energy and 48-hour NOx.
- **`county_outages.csv`:** per county, 2018–2025:
  - customer-hours out per customer per year;
  - hours per year with 1%+ of customers out for 8 hours or more;
  - longest such spell;
  - worst share out at once (capped at 1; `reported_over_customers` marks counties where EAGLE-I reported more customers out than the county has).
- **`by_kind.csv`**, **`summary.json`:** totals.

`results/figures/facility_map_texas.png` and `facility_map_nctcog.png` map the facilities over tract social vulnerability.

`results/tables/reopt_sample.csv`: the REopt calibration sample (NCTCOG facilities). `results/web/`: `facilities_texas.json` and `facilities_nctcog.json` (one plain record per facility, with the cost range), `meta_texas.json` and `meta.json` (NCTCOG; totals, calibration, sources, an as-of line) and `tract_svi_texas.json` / `tract_svi_nctcog.json` (tract SVI for shading).

## Method

- **Facilities:** HIFLD Open was retired in August 2025, so each layer comes from the agency or a mirror. See `config.yaml`.
  - Hospitals: HIFLD via the Penn State PASDA mirror.
  - Nursing homes and dialysis: CMS. Dialysis addresses are placed by the Census Geocoder; 104 of 744 Texas centres were not matched.
  - Fire/EMS and police: USGS National Structures.
  - Shelters: FEMA National Shelter System.
  - Wastewater plants: EPA FRS/ICIS, effective POTW permits.
  - Senior housing: HUD assisted multifamily, elderly or Section 202. It is not on the program's list and needs local designation.
- **Load:** each facility point takes the Microsoft building footprint that contains it, or the nearest within 30 m. Floor area is the footprint times storeys, from the footprint height.
  - Peak load is floor area × the median peak W/sq ft of NREL ComStock 2025 R3 buildings of the matching type in one county per IECC 2004 climate zone: Harris (2A), Webb (2B), Dallas (3A), El Paso (3B), Randall (4B). Each county takes its zone (`data/raw/tx_county_climate_zone_2004.csv`, the modal zone of ResStock 2025 R1 dwellings; Loving County, which has none, takes its neighbours' 3B). A type with fewer than 10 buildings in a zone's county uses Dallas: hospitals in 2B and 4B. All 16 NCTCOG counties are 3A, so their figures are as before.
  - Nursing homes, fire, police, shelters and senior housing use stand-in types, because ComStock and the DOE prototype buildings have none of their own. Nursing homes and senior housing use SmallHotel (CBECS counts nursing homes as lodging; ComStock's CoStar mapping would use Outpatient for skilled nursing). Fire and police use SmallOffice, though stations are staffed around the clock. Shelters use PrimarySchool, whose schedule understates a shelter open day and night.
  - Areas are measured in UTM zone 14N; at the far west and east of Texas they read up to about 1.2% high.
  - Critical load is 50% of peak (REopt's default), capped at 2.5 MW.
- **Sizes:** these are starting sizes, not designs. The generator carries the critical load. The battery covers one hour of it. PV recharges the battery in six hours, limited by the roof. That rule was in PUCT's proposed rule and removed at adoption, so vendors now choose.
  - Costs are REopt.jl v1.1.0 defaults (ATB 2025). The generator is natural gas at $812.50/kW: REopt's default for a generator that runs only in outages ($650/kW, diesel basis) scaled by NREL's gas/diesel ratio, $1,000/kW against $800/kW for Tier 4 diesel (Ericson and Olis, *A Comparison of Fuel Choice for Backup Generators*, NREL/TP-6A50-72509, March 2019, p. 29 and Table 7, https://docs.nlr.gov/docs/fy19osti/72509.pdf). The REopt sample was run at $650/kW; calibration reprices its generators at the gas price with REopt's sizes held. Generators are about 4% of REopt's capital cost in the sample, so a re-run would change little, and holding the sizes gives an upper bound (REopt could only pick a cheaper mix).
- **Emissions:** the generator covers 48 hours of critical load less the day's PV (at the DFW solar yield statewide), at the federal limit for new emergency gas engines of 130 hp or more made from 2009 (40 CFR 60 JJJJ Table 1: 2.0 g NOx per hp-hr). Certified engines usually test lower. It is not a ceiling for smaller engines (25–130 hp: 10 g NOx+HC), engines made before 2009 or modified engines (3.0 g). Most screened generators are under 130 hp (about 92 kW electric): 73% statewide, 63% in NCTCOG. For those the federal limit is the looser 10 g NOx+HC per hp-hr, so the NOx figures may understate them. Texas's own rules (30 TAC 117) were not checked.
- **Ozone nonattainment:** 20 counties (EPA Green Book, current to 2026-11-30; 40 CFR 81.344). Under the 2008 standard, Severe since 2022-11-07: Dallas-Fort Worth (10 counties) and Houston-Galveston-Brazoria (8). Under the 2015 standard, Serious since 2024-07-22: DFW (9; not Rockwall), HGB (6; not Liberty or Waller) and San Antonio (Bexar); Marginal: El Paso. Ten of the 16 NCTCOG counties are in the DFW area.
- **Risk:**
  - outage history: ORNL EAGLE-I county data, 15-minute, 2018–2025 (Brelsford et al. 2024). In 113 of 254 counties EAGLE-I reports, at some point, more customers out than its modelled customers for the county (Brazoria in Uri: 318,242 against 144,164). Each reading is capped at the county's customers and the county is flagged. The worst are small Big Bend counties (Jeff Davis reported 54 times its customers), whose outage figures should not be trusted. No NCTCOG county exceeds 60%;
  - FEMA National Risk Index v1.20, by tract;
  - CDC/ATSDR SVI 2022, by tract.

## First results

| | Texas (254 counties) | NCTCOG (16 counties) |
|---|---:|---:|
| Critical facilities found | 12,211 | 2,487 |
| In the most vulnerable quarter of tracts (within Texas) | 3,180 | 508 |
| With a screening size | 8,534 | 1,772 |
| Their critical load | 1,321 MW | 377 MW |
| Screening cost (REopt default prices, gas generator) | about $2.78 billion | about $786 million |
| Most the $500/kW grant could cover | about $661 million | about $189 million |
| NOx if every generator ran 48 hours | about 75 tons (44 in nonattainment counties) | about 21 tons (19.5 in nonattainment counties) |
| Calibrated cost, all sized facilities | about $4.84 billion (midpoint; range $4.51–5.22 billion) | about $1.30 billion (midpoint; range $1.22–1.41 billion) |

Texas totals use the NCTCOG REopt ratios. Wastewater plants (1,277 in Texas) have no size yet.

- **Shelters (3,656 in Texas, 906 in NCTCOG) and fire/EMS stations (2,960; 564) are the most numerous.** Hospitals carry the largest loads.
- **Outages:** Dallas County has the most outage time, at 9.5 customer-hours per customer per year. Its longest spell with 1%+ of customers out was about 5 days (Winter Storm Uri).

## REopt pilot

The first REopt runs (API v3) sized the highest-vulnerability facility of each kind; the results are in `results/tables/reopt_pilot.csv`.
- **Outages:** each system must carry critical load through three 48-hour outages: a winter morning start as in Uri, a summer night and a summer evening peak.
- **Starting mix:** PV and battery start at the screening sizes; REopt sizes the generator and adds whatever is economic.
- **Price:** electricity at EIA's 2025 Texas commercial average, 8.56¢/kWh.

| Kind | Screening generator / PV / battery | REopt generator / PV / battery | Cost, screening → REopt |
|---|---|---|---|
| Hospital | 179 kW / 30 kW / 179 kWh | 64 kW / 391 kW / 179 kWh | $0.41M → $0.96M |
| Nursing home | 182 / 30 / 182 | 89 / 281 / 182 | $0.41M → $0.78M |
| Police | 225 / 38 / 225 | 34 / 329 / 225 | $0.51M → $0.88M |
| Shelter | 274 / 46 / 274 | none / 294 / 274 | $0.62M → $0.88M |
| Fire/EMS | 49 / 8 / 49 | 10 / 37 / 49 | $0.11M → $0.15M |
| Dialysis | 49 / 8 / 49 | 8 / 39 / 49 | $0.11M → $0.16M |

- **REopt builds much more solar than the screening rule,** because solar pays for itself at Texas commercial prices with the federal tax credit (REopt defaults). It then needs a smaller generator.
- **Totals are about 1.4–2.3 times the screening cost,** mostly that solar. So the screening totals above are a floor.
- **Unserved load:** REopt reports none in any of the three outages for five of the six. The shelter's run returned no outage output and no generator, so it needs checking before anyone relies on it. Its school-type load is low at night.

## REopt calibration

`python scripts/run_reopt.py` runs a stratified sample: 16 facilities per kind, spread over the quartiles of critical load, plus the highest-vulnerability facility of each kind. The outages, starting sizes and prices are as in the pilot above. For each kind with at least 5 optimal runs, the ratio of REopt's capital cost to the screening cost sets the published range: the 25th–75th percentile of the ratio times each facility's screening cost, with the median as the midpoint. The grant maximum is the lesser of $500/kW × critical load and the top of the range.

| Kind | Runs | Ratio, 25th / median / 75th |
|---|---:|---|
| Hospital | 17 | 2.34 / 2.63 / 2.77 |
| Nursing home | 15 | 1.87 / 1.92 / 1.97 |
| Senior housing | 12 | 1.88 / 1.93 / 1.95 |
| Dialysis | 14 | 1.48 / 1.54 / 1.56 |
| Police | 16 | 1.43 / 1.48 / 1.81 |
| Fire/EMS | 17 | 1.42 / 1.47 / 1.52 |
| Shelter | 12 | 1.20 / 1.26 / 1.42 |

- **16 of the 119 runs timed out** on REopt's server (its 600-second limit), all for small loads of 2–35 kW. They are left out, so the ratios for small facilities rest on larger ones. Senior housing and shelters lost the most (5 each).
- **Rate limit:** NREL allows 1,000 calls an hour, and polling counts. Eight jobs polling every 45 seconds hit it; `run_reopt.py` now runs 4 jobs, polls every 60 seconds and waits when refused.
- **Hospitals' ratio is highest** because REopt adds the most solar where loads are largest.

## Limits

- **One record dropped by hand** (`exclude` in `config.yaml`): HIFLD lists Texas Vista Medical Center, a San Antonio hospital that closed in 2023, as open, with its point in Dallas.
- **REopt calibration is NCTCOG's.** No REopt runs were made outside NCTCOG; other regions' solar, prices and loads differ, so Texas cost ranges are less certain than NCTCOG's.
- **Footprint matching is approximate.** 221 hospitals and dialysis centres in Texas (52 in NCTCOG) matched a footprint far from their type's typical size, such as a clinic inside a hospital or mall; they are flagged in `size_check`. Proxy types make sizes for nursing homes, police, fire, shelters and senior housing rougher.
- **No size for wastewater plants yet:** their load depends on plant flow, not floor area.
- **Not covered yet:** drinking-water plants, cooling centres, urgent care and public health departments. No public dataset with locations was found.
- **Existing generators** are known only where FEMA's shelter data records them.
- **REopt has sized only a sample.** Every facility is scaled from its kind's sample; a design would need its own run and site data.

## Licence

MIT. Data:
- CMS, HUD, USGS, FEMA, EPA and Census data are public.
- EAGLE-I: figshare.
- FEMA NRI and CDC SVI: public.
- NREL ComStock: CC BY 4.0.
- Microsoft building footprints: ODbL. Floor areas derived from them carry that licence.

## Contributions

Jones: Conceptualization, Methodology, Software, Formal analysis, Data curation, Validation, Resources, Visualization, Writing – original draft, Writing – review & editing, Supervision, Project administration.
AI tools: Claude Opus 5.5 (Anthropic) — wrote the code, gathered and checked the data sources, ran the analysis and drafted the documentation; directed and reviewed by Jones.
