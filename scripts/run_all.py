"""One command: python scripts/run_all.py

Builds the Texas critical-facility screen, with an NCTCOG section. Writes
results/tables/{facilities.csv, county_outages.csv, by_kind.csv, summary.json}
for Texas, the same in results/tables/nctcog/, and
results/figures/facility_map_{texas,nctcog}.png.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import geopandas as gpd  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import yaml  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from tx_backup_power_screen import screen, sources  # noqa: E402

TABLES = ROOT / "results" / "tables"
FIGS = ROOT / "results" / "figures"


def inventory(cfg: dict) -> pd.DataFrame:
    parts = []
    for kind, spec in cfg["facilities"].items():
        d = sources.layer(kind, spec)
        if kind == "dialysis":
            path = sources.CACHE / "facilities" / "dialysis_geocoded.parquet"
            if path.exists():
                d = pd.read_parquet(path)
            else:
                d = sources.census_geocode(d, "cms_certification_number_ccn", "address_line_1", "citytown", "state",
                                           "zip_code")
                d.to_parquet(path, index=False)
        parts.append(screen.unify(kind, d, spec).assign(comstock=spec["comstock"]))
    f = pd.concat(parts, ignore_index=True)
    return f[~f.facility_id.isin(cfg.get("exclude", {}))].reset_index(drop=True)


def geocode_misses() -> int:
    d = pd.read_parquet(sources.CACHE / "facilities" / "dialysis_geocoded.parquet")
    return int((d.match != "Match").sum())


def outages(cfg: dict, fips: list[str]) -> pd.DataFrame:
    o = pd.concat([sources.eaglei_year(cfg["eaglei"], y, cfg["state_fips"]) for y in cfg["eaglei"]["years"]])
    o = o[o.fips_code.isin(fips)]
    return screen.county_outages(o, sources.eaglei_customers(cfg["eaglei"]), cfg["eaglei"]["long_outage_hours"])


def comstock_by_county(cfg: dict) -> pd.DataFrame:
    """Per county and ComStock type: the intensities of the county's climate
    zone (one representative county per zone). In zones other than the
    fallback, a type with fewer than min_n buildings takes the fallback's."""
    c = cfg["comstock"]
    zones = pd.read_csv(ROOT / c["county_zones"], dtype=str)[["fips", "zone"]]
    ints = {z: screen.comstock_intensity(sources.comstock_buildings(c, f)).assign(comstock_county=f)
            for z, f in c["zone_county"].items()}
    fb, parts = ints[c["fallback_zone"]], []
    for z, d in ints.items():
        ok = d if z == c["fallback_zone"] else d[d.n >= c["min_n"]]
        parts.append(pd.concat([ok, fb[~fb.comstock.isin(ok.comstock)]]).assign(climate_zone=z))
    return zones.rename(columns={"fips": "county_fips", "zone": "climate_zone"}).merge(pd.concat(parts), on="climate_zone")


def plot_map(g: gpd.GeoDataFrame, tracts: gpd.GeoDataFrame, title: str, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(11, 10))
    tracts.plot(ax=ax, column="RPL_THEMES", cmap="Greys", linewidth=0, legend=True, vmin=0, vmax=1,
                missing_kwds={"color": "#f2f2f2"},
                legend_kwds={"shrink": 0.5, "label": "Social Vulnerability Index (tract percentile)"})
    styles = {"hospital": ("#c0392b", "P"), "nursing_home": ("#8e44ad", "o"), "dialysis": ("#d35400", "D"),
              "fire_ems": ("#e74c3c", "^"), "police": ("#2c3e50", "s"), "shelter": ("#27ae60", "v"),
              "wastewater": ("#2980b9", "X"), "senior_housing": ("#16a085", "h")}
    size = 10 if len(g) < 4000 else 3
    for kind, (col, mk) in styles.items():
        s = g[g.kind == kind]
        if len(s):
            s.plot(ax=ax, color=col, marker=mk, markersize=size, alpha=0.8, label=f"{kind.replace('_', ' ')} ({len(s)})")
    ax.legend(loc="lower left", fontsize=8, frameon=True)
    ax.set_axis_off()
    ax.set_title(title, fontsize=12)
    fig.tight_layout()
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)
    plt.close(fig)


COLS = ["facility_id", "kind", "name", "city", "county", "tract", "category", "size_hint", "size_unit",
        "hospital_type", "generator_onsite", "lat", "lon", "RPL_THEMES", "EP_AGE65", "EP_DISABL", "EP_NOVEH",
        "RISK_SCORE", "RISK_RATNG", "HWAV_RISKS", "WNTW_RISKS", "ISTM_RISKS", "TRND_RISKS",
        "customer_hours_out_per_customer_yr", "long_spell_hours_yr", "longest_spell_hours", "max_share_out",
        "reported_over_customers",
        "ozone_nonattainment", "roof_sqft", "storeys", "floor_sqft", "footprint_distance_m", "size_check",
        "climate_zone", "comstock", "comstock_county",
        "peak_kw", "annual_kwh", "critical_kw", "generator_kw", "battery_kw", "battery_kwh", "pv_kw", "cost_usd",
        "grant_max_usd", "loan_need_usd", "outage_kwh", "generator_kwh_48h", "nox_kg_48h", "source"]
RENAME = {"RPL_THEMES": "svi_percentile", "EP_AGE65": "pct_age65", "EP_DISABL": "pct_disabled",
          "EP_NOVEH": "pct_no_vehicle", "RISK_SCORE": "nri_risk_score", "RISK_RATNG": "nri_risk_rating",
          "HWAV_RISKS": "nri_heat_wave", "WNTW_RISKS": "nri_winter_weather", "ISTM_RISKS": "nri_ice_storm",
          "TRND_RISKS": "nri_tornado"}


def write_area(g: gpd.GeoDataFrame, co: pd.DataFrame, tracts: gpd.GeoDataFrame, cfg: dict, area: str,
               folder: Path, fig: Path) -> dict:
    t = pd.DataFrame(g[COLS]).rename(columns=RENAME)
    folder.mkdir(parents=True, exist_ok=True)
    # SVI keeps CDC's 4 decimals: rounded to 3, tracts at 0.7495-0.7499 would read as the top quarter
    t.round(3).assign(svi_percentile=t.svi_percentile.round(4)).to_csv(folder / "facilities.csv", index=False)
    co.round(3).to_csv(folder / "county_outages.csv", index=False)
    sized = t[t.critical_kw.notna()]
    k = t.groupby("kind").agg(facilities=("facility_id", "count"),
                              in_high_svi_tract=("svi_percentile", lambda s: int((s >= 0.75).sum())),
                              with_footprint=("floor_sqft", lambda s: int(s.notna().sum())))
    k = k.join(sized.groupby("kind").agg(median_critical_kw=("critical_kw", "median"),
                                         total_critical_mw=("critical_kw", lambda s: s.sum() / 1000),
                                         total_cost_musd=("cost_usd", lambda s: s.sum() / 1e6),
                                         total_grant_max_musd=("grant_max_usd", lambda s: s.sum() / 1e6),
                                         nox_kg_48h_total=("nox_kg_48h", "sum")))
    k.round(2).to_csv(folder / "by_kind.csv")
    summary = {
        "area": area,
        "facilities": int(len(t)),
        "by_kind": {i: int(v) for i, v in t.kind.value_counts().items()},
        "in_high_svi_tracts": int((t.svi_percentile >= 0.75).sum()),
        "sized": int(len(sized)),
        "total_critical_mw": round(float(sized.critical_kw.sum() / 1000), 1),
        "total_cost_musd": round(float(sized.cost_usd.sum() / 1e6), 1),
        "total_grant_max_musd": round(float(sized.grant_max_usd.sum() / 1e6), 1),
        "nox_tons_if_all_run_48h": round(float(sized.nox_kg_48h.sum() / 907.185), 1),
        "nox_tons_in_nonattainment_counties": round(float(sized[sized.ozone_nonattainment].nox_kg_48h.sum()
                                                          / 907.185), 1),
        "sized_with_size_check_flag": int((sized.size_check.fillna("") != "").sum()),
        "dialysis_not_geocoded_tx": int(geocode_misses()),
        "outage_years": cfg["eaglei"]["years"],
        "note": "Need ranking (by tract SVI, a within-Texas percentile) is this screen's, for outreach. PUCT reviews "
                "applications first come, first served. Sizes are screening estimates; REopt calibrates the costs.",
    }
    (folder / "summary.json").write_text(json.dumps(summary, indent=2))
    plot_map(g, tracts, f"Critical facilities, {area}, over social vulnerability", fig)
    return summary


def main() -> None:
    cfg = yaml.safe_load(open(ROOT / "config.yaml"))
    tracts = sources.tract_shapes(cfg["tracts"])
    all_counties = tracts.drop_duplicates("COUNTYFP").set_index("county").COUNTYFP.to_dict()
    g = screen.place(inventory(cfg), tracts, all_counties)

    b = sources.footprints_near(cfg["buildings"], g, screen.METRIC_CRS, "texas")
    g = screen.match_footprints(g, b, cfg["buildings"]["match_m"], cfg["buildings"]["storey_m"])
    g["county_fips"] = g.tract.str[:5]
    g = g.merge(comstock_by_county(cfg)[["county_fips", "comstock", "climate_zone", "comstock_county",
                                         "peak_w_sqft", "kwh_sqft", "median_sqft"]],
                on=["county_fips", "comstock"], how="left")
    g["climate_zone"] = g.county_fips.map(pd.read_csv(ROOT / cfg["comstock"]["county_zones"], dtype=str)
                                          .set_index("fips").zone)
    g = screen.size_systems(g, cfg["sizing"], cfg["costs"], cfg["emissions"], tuple(cfg["buildings"]["size_check_kinds"]))

    nri = sources.nri_tracts(cfg["nri"], cfg["state_fips"]).rename(columns={"TRACTFIPS": "tract"})
    svi = sources.svi_tracts(cfg["svi"]).rename(columns={"FIPS": "tract"})
    svi = svi.mask(svi == -999)
    g = g.merge(nri, on="tract", how="left").merge(svi, on="tract", how="left")
    co = outages(cfg, [cfg["state_fips"] + v for v in all_counties.values()])
    co["county"] = co.fips_code.str[2:].map({v: k for k, v in all_counties.items()})
    g = g.merge(co.drop(columns="fips_code"), on="county", how="left")
    g["ozone_nonattainment"] = g.county.isin(cfg["ozone_nonattainment"])
    g["sized"] = g.critical_kw.notna()
    g = gpd.GeoDataFrame(g, geometry="geometry", crs=tracts.crs).sort_values("RPL_THEMES", ascending=False)

    tr = tracts.merge(svi, left_on="GEOID", right_on="tract", how="left")
    nct = cfg["counties"]
    out = {"texas": write_area(g, co, tr, cfg, f"Texas ({len(all_counties)} counties)", TABLES,
                               FIGS / "facility_map_texas.png"),
           "nctcog": write_area(g[g.county.isin(nct)], co[co.county.isin(nct)], tr[tr.COUNTYFP.isin(nct.values())],
                                cfg, f"NCTCOG ({len(nct)} counties)", TABLES / "nctcog", FIGS / "facility_map_nctcog.png")}
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
