"""Web export for the demo: python scripts/export_web.py (after run_all.py,
and after run_reopt.py for cost ranges).

Writes, for Texas and for the NCTCOG section:
results/web/facilities_{texas,nctcog}.json (one record per facility, plain
fields), tract_svi_{texas,nctcog}.json, and meta_texas.json / meta.json
(NCTCOG; the name the demo already reads): headline numbers, calibration,
sources and an as-of line.

Costs: the screening cost is scaled by the REopt/screening cost ratio of the
REopt sample for that facility kind and climate zone. The range is the
ratio's 25th-75th percentile; the midpoint is the median. Zone 3A (all of
NCTCOG) uses the NCTCOG sample, the other zones the statewide sample. A kind
with fewer than 5 REopt results in a zone takes the statewide sample's
results for that kind pooled over its zones (calibration "basis": "pooled").
"""
from __future__ import annotations

import json
from pathlib import Path

import sys

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
T = ROOT / "results" / "tables"
OUT = ROOT / "results" / "web"
sys.path.insert(0, str(ROOT / "src"))
from tx_backup_power_screen import calibrate, sources  # noqa: E402


def _s(x):
    """A text field, or None (never NaN, which browsers' JSON parsers reject)."""
    return x if isinstance(x, str) and x.strip() else None

LABEL = {"hospital": "Hospital", "nursing_home": "Nursing home", "dialysis": "Dialysis center",
         "fire_ems": "Fire or EMS station", "police": "Police station", "shelter": "Emergency shelter",
         "wastewater": "Wastewater plant", "senior_housing": "Senior housing (HUD)"}
QUALIFIES = {"(vi) local designation needed": "Only if the city or county designates it"}


def calibration(cfg: dict) -> pd.DataFrame:
    """Cost ratios by kind and climate zone: 3A from the NCTCOG sample, the other zones from the statewide one."""
    price, zones = cfg["costs"]["generator_per_kw"], ["2A", "2B", "3A", "3B", "4B"]
    # the NCTCOG sample ran before the gas generator price, which its table does not record
    nctcog = pd.read_csv(T / "reopt_sample.csv").assign(
        climate_zone="3A", generator_per_kw_run=cfg["reopt"]["generator_per_kw_in_sample"])
    rest = pd.read_csv(T / "reopt_sample_statewide.csv")
    runs = pd.concat([calibrate.ratios(nctcog, price), calibrate.ratios(rest, price)])
    return calibrate.by_zone(runs, zones, pool=[z for z in zones if z != "3A"])


AS_OF = ("Facility lists retrieved 7 December 2026 (hospitals: HIFLD, data to April 2024); outages 2018-2025 "
         "(ORNL EAGLE-I); social vulnerability CDC/ATSDR SVI 2022; costs NREL REopt (ATB 2025 dollars).")

GENERATOR_COST = ("Natural gas generator at $812.50/kW: REopt's $650/kW diesel default scaled by NREL's gas/diesel "
                  "ratio ($1,000 vs $800/kW; Ericson & Olis, NREL/TP-6A50-72509, March 2019, "
                  "https://docs.nlr.gov/docs/fy19osti/72509.pdf). NOx at the federal limit for new emergency gas "
                  "engines of 130 hp or more (2.0 g/hp-hr, 40 CFR 60 Subpart JJJJ); most screened units are smaller, where "
                  "the limit is looser (10 g/hp-hr NOx+HC), so NOx may be understated for them.")


def export(folder: Path, suffix: str, meta_name: str, area: str, county_fips: set | None, cal: pd.DataFrame,
           cfg: dict) -> None:
    t = pd.read_csv(folder / "facilities.csv", dtype={"tract": str})
    t = t.merge(cal, on=["kind", "climate_zone"], how="left", validate="m:1")
    for q, col in (("ratio_p25", "cost_low_usd"), ("ratio_median", "cost_mid_usd"), ("ratio_p75", "cost_high_usd")):
        t[col] = (t.cost_usd * t[q]).round(-3)
    t["grant_max_usd"] = np.fmin(500 * t.critical_kw, t.cost_high_usd).round(-3)   # $500/kW cap, 16 TAC 25.513(g)(2)

    def rec(r):
        size = None if pd.isna(r.size_hint) else f"{int(r.size_hint):,} {r.size_unit}"
        return {
            "id": r.facility_id, "kind": LABEL[r.kind], "name": _s(r["name"]), "city": _s(r.city), "county": r.county,
            "lat": round(r.lat, 5), "lon": round(r.lon, 5), "size": size,
            "qualifies": QUALIFIES.get(r.category, "Yes, by facility type"),
            "generator_on_record": r.generator_onsite if isinstance(r.generator_onsite, str) else None,
            "vulnerability_pct": None if pd.isna(r.svi_percentile) else round(100 * r.svi_percentile),
            "most_vulnerable_quarter": bool(r.svi_percentile >= 0.75),   # unrounded test, as in summary.json
            "hazard_rating": r.nri_risk_rating if isinstance(r.nri_risk_rating, str) else None,
            "county_outage_hours_per_year": round(r.customer_hours_out_per_customer_yr, 1),
            "county_longest_outage_hours": round(r.longest_spell_hours),
            # EAGLE-I reported more customers out than the county has at some point; readings capped
            "county_outage_data_capped": bool(r.reported_over_customers),
            "critical_load_kw": None if pd.isna(r.critical_kw) else int(round(r.critical_kw)),
            # the matched building is far from this kind's typical size (hospitals and dialysis only)
            "size_note": None if not isinstance(r.size_check, str) else f"Building {r.size_check}; size uncertain",
            "cost_low_usd": None if pd.isna(r.cost_low_usd) else int(r.cost_low_usd),
            "cost_mid_usd": None if pd.isna(r.cost_mid_usd) else int(r.cost_mid_usd),   # median ratio; meta's total sums this
            "cost_high_usd": None if pd.isna(r.cost_high_usd) else int(r.cost_high_usd),
            "grant_max_usd": None if pd.isna(r.grant_max_usd) else int(r.grant_max_usd),
            "nox_kg_48h": None if pd.isna(r.nox_kg_48h) else round(r.nox_kg_48h, 1),
            "ozone_nonattainment": bool(r.ozone_nonattainment),
        }

    OUT.mkdir(parents=True, exist_ok=True)
    recs = [rec(r) for _, r in t.iterrows()]
    fac = OUT / f"facilities_{suffix}.json"
    fac.write_text(json.dumps(recs, separators=(",", ":"), allow_nan=False))
    svi = sources.svi_tracts(cfg["svi"])
    svi = svi[(svi.RPL_THEMES >= 0) & (svi.FIPS.str[2:5].isin(county_fips) if county_fips else True)]
    (OUT / f"tract_svi_{suffix}.json").write_text(json.dumps(
        {f: round(100 * v, 1) for f, v in zip(svi.FIPS, svi.RPL_THEMES)}, separators=(",", ":"), allow_nan=False))
    s = json.loads((folder / "summary.json").read_text())
    priced = t[t.cost_mid_usd.notna()]
    if county_fips:     # NCTCOG is all zone 3A: one row per kind
        table = cal[cal.climate_zone.eq("3A")].drop(columns=["climate_zone", "basis"])
        scope = "REopt runs on a sample of NCTCOG facilities"
    else:
        table = cal
        scope = ("REopt runs on samples of facilities in each Texas climate zone; each facility takes the cost ratios "
                 "of its own kind and zone")
    meta = {
        "area": area,
        "as_of": AS_OF,
        "facilities": s["facilities"], "by_kind": {LABEL[k]: v for k, v in s["by_kind"].items()},
        "in_most_vulnerable_quarter": s["in_high_svi_tracts"],
        "priced": int(len(priced)),
        "cost_mid_total_musd": round(float(priced.cost_mid_usd.sum() / 1e6), 0) if len(priced) else None,
        "grant_max_total_musd_priced": round(float(priced.grant_max_usd.sum() / 1e6), 0) if len(priced) else None,
        # the $500/kW cap needs only a critical load, so it is shown wherever a load is estimated
        "sized": int(t.critical_kw.notna().sum()),
        "grant_max_total_musd_sized": round(float(t.grant_max_usd.sum() / 1e6), 0),
        "tract_svi_file": f"tract_svi_{suffix}.json (CDC/ATSDR SVI 2022 within-Texas percentile x 100, by 2020 tract "
                          "GEOID)",
        "calibration": table.round(2).to_dict("records"),
        "calibration_scope": scope,
        "generator_cost": GENERATOR_COST,
        "building_loads": "NREL ComStock, one county per IECC climate zone (Harris, Webb, Dallas, El Paso, Randall)",
        "outage_years": "2018-2025",
        "sources": ["HIFLD hospitals (Penn State PASDA mirror)", "CMS nursing homes and dialysis", "USGS National Structures",
                    "FEMA National Shelter System", "EPA FRS wastewater", "HUD assisted multifamily",
                    "ORNL EAGLE-I outages", "FEMA National Risk Index", "CDC/ATSDR SVI 2022",
                    "Microsoft building footprints (ODbL)", "NREL ComStock and REopt"],
    }
    (OUT / meta_name).write_text(json.dumps(meta, indent=2, allow_nan=False))
    print(area, json.dumps({k: meta[k] for k in ("facilities", "in_most_vulnerable_quarter", "sized", "priced",
                                                 "cost_mid_total_musd", "grant_max_total_musd_priced",
                                                 "grant_max_total_musd_sized")}), fac.stat().st_size // 1024, "KB")


def main() -> None:
    cfg = yaml.safe_load(open(ROOT / "config.yaml"))
    cal = calibration(cfg)
    export(T, "texas", "meta_texas.json", "Texas (254 counties)", None, cal, cfg)
    export(T / "nctcog", "nctcog", "meta.json", f"NCTCOG ({len(cfg['counties'])} counties)",
           set(cfg["counties"].values()), cal, cfg)


if __name__ == "__main__":
    main()
