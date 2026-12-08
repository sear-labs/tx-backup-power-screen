"""Facility inventory, risk joins and screening-level sizing. Pure functions
of the loaded tables; scripts/run_all.py wires them to the sources."""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd

METRIC_CRS = "EPSG:32614"      # UTM 14N; at the far west and east of Texas, areas read up to ~1.2% high


# --- inventory ---------------------------------------------------------------
def unify(kind: str, d: pd.DataFrame, spec: dict) -> pd.DataFrame:
    """One schema for every layer: id, kind, name, city, size_hint, lon, lat."""
    m = {
        "hospital": ("ID", "NAME", "CITY", "BEDS", "beds"),
        "nursing_home": ("cms_certification_number_ccn", "provider_name", "citytown", "number_of_certified_beds", "beds"),
        "dialysis": ("cms_certification_number_ccn", "facility_name", "citytown", "of_dialysis_stations", "stations"),
        "fire_ems": ("permanent_identifier", "name", "city", None, None),
        "police": ("permanent_identifier", "name", "city", None, None),
        "shelter": ("shelter_id", "shelter_name", "city", "evacuation_capacity", "evacuation capacity"),
        "wastewater": ("NPDES_ID", "CWP_NAME", "CWP_CITY", None, None),
        "senior_housing": ("PROPERTY_ID", "PROPERTY_NAME_TEXT", "PLACED_BASE_CITY_NAME_TEXT", "TOTAL_UNIT_COUNT", "units"),
    }[kind]
    idc, name, city, size, unit = m
    if kind == "wastewater":
        d = d[d.CWP_PERMIT_STATUS_DESC.isin(["Effective", "Admin Continued"]) & (d.CWP_FACILITY_TYPE_INDICATOR == "POTW")]
    if kind == "nursing_home":
        d = d.assign(lon=pd.to_numeric(d.longitude, errors="coerce"), lat=pd.to_numeric(d.latitude, errors="coerce"))
    out = pd.DataFrame({
        "facility_id": kind + ":" + d[idc].astype(str),
        "kind": kind,
        "name": d[name].astype(str).str.title(),
        "city": d[city].astype(str).str.title(),
        "size_hint": pd.to_numeric(d[size], errors="coerce").where(lambda s: s > 0) if size else np.nan,
        "size_unit": unit,
        "category": spec["category"],
        "source": spec["source"],
        "lon": pd.to_numeric(d.lon, errors="coerce"),
        "lat": pd.to_numeric(d.lat, errors="coerce"),
    })
    if kind == "shelter":
        out["generator_onsite"] = d.generator_onsite.str.upper().map({"YES": "yes", "NO": "no"}).values
    if kind == "hospital":
        out["hospital_type"] = d.TYPE.str.title().values
    return out.dropna(subset=["lon", "lat"]).drop_duplicates("facility_id")


def place(f: pd.DataFrame, tracts: gpd.GeoDataFrame, counties: dict) -> gpd.GeoDataFrame:
    """Facilities inside the region, with county name and tract GEOID."""
    g = gpd.GeoDataFrame(f, geometry=gpd.points_from_xy(f.lon, f.lat), crs=4326).to_crs(tracts.crs)
    name_by_fips = {v: k for k, v in counties.items()}
    t = tracts[tracts.COUNTYFP.isin(name_by_fips)]
    g = gpd.sjoin(g, t[["GEOID", "COUNTYFP", "geometry"]], predicate="within", how="inner").drop(columns="index_right")
    g["county"] = g.COUNTYFP.map(name_by_fips)
    return g.rename(columns={"GEOID": "tract"}).drop(columns="COUNTYFP")


# --- outage history ----------------------------------------------------------
def county_outages(o: pd.DataFrame, customers: pd.DataFrame, long_hours: float) -> pd.DataFrame:
    """Per county, over the years given: customer-hours out per customer per
    year (a SAIDI-like average), the worst share of customers out at once,
    and hours per year with 1%+ of customers out in spells of long_hours+.

    EAGLE-I sometimes reports more customers out than a county has (e.g.
    Brazoria in Uri: 318,242 against 144,164 modelled customers), so each
    reading is capped at the county's customers; `reported_over_customers`
    marks counties where that happened, and `max_share_reported` keeps the
    uncapped peak."""
    o = o.merge(customers, on="fips_code", how="inner")
    o = o.sort_values(["fips_code", "run_start_time"])
    years = o.run_start_time.dt.year.nunique()
    raw = (o.customers_out / o.customers).groupby(o.fips_code).max()
    o["customers_out"] = o.customers_out.clip(upper=o.customers)
    o["share"] = o.customers_out / o.customers
    rows = []
    for fips, g in o.groupby("fips_code"):
        hit = g[g.share >= 0.01]
        # spells: consecutive 15-minute stamps with 1%+ out
        gap = hit.run_start_time.diff() != pd.Timedelta(minutes=15)
        spell = gap.cumsum()
        lengths = hit.groupby(spell).size() * 0.25
        rows.append({
            "fips_code": fips,
            "customer_hours_out_per_customer_yr": float((g.customers_out * 0.25).sum() / g.customers.iloc[0] / years),
            "max_share_out": float(g.share.max()),
            "long_spell_hours_yr": float(lengths[lengths >= long_hours].sum() / years),
            "longest_spell_hours": float(lengths.max()) if len(lengths) else 0.0,
            "max_share_reported": float(raw[fips]),
            "reported_over_customers": bool(raw[fips] > 1),
        })
    return pd.DataFrame(rows)


# --- buildings and load ------------------------------------------------------
def match_footprints(g: gpd.GeoDataFrame, b: gpd.GeoDataFrame, match_m: float, storey_m: float) -> gpd.GeoDataFrame:
    """Footprint containing each facility point (the larger of overlapping
    ones), else the nearest within match_m. Floor area = footprint x storeys (from height when known, else 1)."""
    p = g.to_crs(METRIC_CRS)
    b = b.to_crs(METRIC_CRS).reset_index(drop=True)
    b["roof_sqft"] = b.area * 10.7639
    h = pd.to_numeric(b.get("height", pd.Series(-1, index=b.index)), errors="coerce")
    b["storeys"] = np.where(h > 0, np.maximum(1, np.round(h / storey_m)), 1)
    j = gpd.sjoin_nearest(p, b[["roof_sqft", "storeys", "geometry"]], how="left", max_distance=match_m,
                          distance_col="footprint_distance_m")
    # a point inside overlapping footprints ties at distance 0: the larger wins, with a stable sort, so
    # repeated runs pick the same one (an unstable sort moved 8 Texas facilities between runs, 2026-12-08)
    j = (j.sort_values(["footprint_distance_m", "roof_sqft"], ascending=[True, False], kind="stable")
         .loc[lambda x: ~x.index.duplicated()].sort_index())
    j["floor_sqft"] = j.roof_sqft * j.storeys
    return j.drop(columns="index_right").to_crs(g.crs)


def comstock_intensity(cs: pd.DataFrame) -> pd.DataFrame:
    """Weighted-median peak W/sq ft and annual kWh/sq ft by ComStock building type."""
    cs = cs.assign(peak_w_sqft=cs["out.electricity.total.peak_demand..kw"] * 1000 / cs["in.sqft..ft2"],
                   kwh_sqft=cs["out.electricity.total.energy_consumption..kwh"] / cs["in.sqft..ft2"])

    def wmed(x, w):
        o = np.argsort(x.values)
        c = np.cumsum(w.values[o])
        return float(x.values[o][np.searchsorted(c, c[-1] / 2)])

    return pd.DataFrame([{"comstock": t, "n": len(d), "peak_w_sqft": wmed(d.peak_w_sqft, d.weight),
                          "kwh_sqft": wmed(d.kwh_sqft, d.weight), "median_sqft": wmed(d["in.sqft..ft2"], d.weight)}
                         for t, d in cs.groupby("in.comstock_building_type")])


def size_systems(g: pd.DataFrame, s: dict, c: dict, e: dict, check_kinds: tuple = ()) -> pd.DataFrame:
    """Screening sizes, costs, grant and 48-h generator NOx per facility.

    Peak load = floor area x ComStock peak intensity; critical = fraction x
    peak, capped at cap_kw. Generator carries the critical peak alone; battery
    covers battery_hours of it; PV recharges the battery in pv_recharge_hours,
    limited by the roof. These are starting sizes for REopt, not designs.
    """
    g = g.copy()
    # flag footprints far from the type's typical size (a shared or
    # neighbouring building matched); kept, but marked for review
    r = g.floor_sqft / g.median_sqft
    g["size_check"] = np.where(g.kind.isin(check_kinds),
                               np.select([r > 5, r < 0.2], ["much larger than typical", "much smaller than typical"],
                                         ""), "")
    g["peak_kw"] = g.floor_sqft * g.peak_w_sqft / 1000
    g["annual_kwh"] = g.floor_sqft * g.kwh_sqft
    g["critical_kw"] = np.minimum(g.peak_kw * s["critical_load_fraction"], s["cap_kw"])
    avg_crit = np.minimum(g.annual_kwh / 8760 * s["critical_load_fraction"], g.critical_kw)
    g["outage_kwh"] = avg_crit * s["outage_hours"]
    g["generator_kw"] = g.critical_kw
    g["battery_kw"] = g.critical_kw
    g["battery_kwh"] = g.critical_kw * s["battery_hours"]
    roof_kw = g.roof_sqft * s["roof_usable"] * s["pv_w_per_sqft"] / 1000
    g["pv_kw"] = np.minimum(g.battery_kwh / s["pv_recharge_hours"], roof_kw)
    pv_cost = np.where(g.pv_kw < 100, c["pv_per_kw"]["small"], c["pv_per_kw"]["large"]) * g.pv_kw
    large = g.battery_kw >= c["battery"]["large_from_kw"]
    bat_cost = (np.where(large, c["battery"]["kw_large"], c["battery"]["kw_small"]) * g.battery_kw
                + np.where(large, c["battery"]["kwh_large"], c["battery"]["kwh_small"]) * g.battery_kwh)
    g["cost_usd"] = pv_cost + bat_cost + c["generator_per_kw"] * g.generator_kw
    g["grant_max_usd"] = np.minimum(c["grant_per_kw"] * g.critical_kw, g.cost_usd)
    g["loan_need_usd"] = g.cost_usd - g.grant_max_usd
    pv_kwh = g.pv_kw * s["pv_kwh_per_kwdc_day"] * s["outage_hours"] / 24
    gen_kwh = np.maximum(g.outage_kwh - pv_kwh, 0)
    g["generator_kwh_48h"] = gen_kwh
    g["nox_kg_48h"] = gen_kwh / e["generator_efficiency"] / 0.7457 * e["nox_g_per_hp_hr"] / 1000
    return g
