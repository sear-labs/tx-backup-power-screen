import numpy as np
import pandas as pd
import yaml
from pathlib import Path

from tx_backup_power_screen import calibrate, screen, sources

CFG = yaml.safe_load(open(Path(__file__).resolve().parents[1] / "config.yaml"))


def test_spells_and_customer_hours():
    t = pd.date_range("2021-02-15", periods=40, freq="15min")
    o = pd.DataFrame({"fips_code": "48113", "run_start_time": t, "customers_out": [500] * 36 + [5] * 4})
    c = pd.DataFrame({"fips_code": ["48113"], "customers": [10_000]})
    r = screen.county_outages(o, c, long_hours=8).iloc[0]
    assert r.longest_spell_hours == 9.0           # 36 stamps at 5% out
    assert r.long_spell_hours_yr == 9.0
    assert np.isclose(r.customer_hours_out_per_customer_yr, (36 * 500 + 4 * 5) * 0.25 / 10_000)


def test_sizing_cap_grant_and_nox():
    g = pd.DataFrame({"kind": ["hospital", "fire_ems"], "floor_sqft": [2_000_000, 10_000],
                      "roof_sqft": [400_000, 10_000], "peak_w_sqft": [6.0, 7.0], "kwh_sqft": [25.0, 16.0],
                      "median_sqft": [175_000, 5_500]})
    s = screen.size_systems(g, CFG["sizing"], CFG["costs"], CFG["emissions"], ("hospital",))
    assert s.critical_kw.iloc[0] == CFG["sizing"]["cap_kw"]          # 6 MW peak x 0.5 capped at 2.5 MW
    assert np.isclose(s.critical_kw.iloc[1], 10_000 * 7.0 / 1000 * 0.5)
    assert (s.grant_max_usd <= CFG["costs"]["grant_per_kw"] * s.critical_kw + 1e-9).all()
    assert (s.grant_max_usd + s.loan_need_usd - s.cost_usd).abs().max() < 1e-6
    assert s.size_check.tolist() == ["much larger than typical", ""]   # fire_ems is not a checked kind
    assert (s.nox_kg_48h >= 0).all()


def test_unify_drops_terminated_wastewater_and_reads_no_contacts():
    d = pd.DataFrame({"NPDES_ID": ["A", "B"], "CWP_NAME": ["x", "y"], "CWP_CITY": ["c", "c"],
                      "CWP_PERMIT_STATUS_DESC": ["Effective", "Terminated"], "CWP_FACILITY_TYPE_INDICATOR": ["POTW"] * 2,
                      "lon": [-97.0, -97.1], "lat": [32.7, 32.8]})
    u = screen.unify("wastewater", d, CFG["facilities"]["wastewater"])
    assert u.facility_id.tolist() == ["wastewater:A"]
    for spec in CFG["facilities"].values():
        assert not any(k in f.lower() for f in spec["fields"] for k in ("phone", "email", "poc", "contact"))


def test_quadkey():
    assert sources._quadkey(-96.8, 32.78, 9) == "023112330"   # downtown Dallas


def test_county_outages_caps_readings_above_customers():
    t = pd.date_range("2021-02-15", periods=4, freq="15min")
    o = pd.DataFrame({"fips_code": "48039", "run_start_time": t, "customers_out": [50, 300, 300, 0]})
    c = pd.DataFrame({"fips_code": ["48039"], "customers": [100]})
    r = screen.county_outages(o, c, long_hours=0.25).iloc[0]
    assert r.max_share_out == 1.0 and r.max_share_reported == 3.0 and r.reported_over_customers
    # capped: (50 + 100 + 100) customer-quarter-hours / 100 customers, one year
    assert abs(r.customer_hours_out_per_customer_yr - 250 * 0.25 / 100) < 1e-9


def _runs(kind, zone, ratios, price=812.5):
    return pd.DataFrame({"kind": kind, "climate_zone": zone, "reopt_status": "optimal", "cost_usd": 100.0,
                         "generator_kw": 0.0, "reopt_generator_kw": 0.0, "generator_per_kw_run": price,
                         "reopt_capital_cost_usd": [100.0 * r for r in ratios]})


def test_ratios_use_own_zone_and_pool_only_thin_strata():
    runs = calibrate.ratios(pd.concat([_runs("police", "3A", [9] * 5), _runs("police", "2A", [1] * 5),
                                       _runs("police", "4B", [3] * 4)]), 812.5)
    c = calibrate.by_zone(runs, ["2A", "3A", "4B"], pool=["2A", "4B"]).set_index("climate_zone")
    assert c.ratio_median.to_dict() == {"2A": 1.0, "3A": 9.0, "4B": 1.0}   # 4B: median of 2A and 4B, never 3A
    assert c.basis.to_dict() == {"2A": "zone", "3A": "zone", "4B": "pooled"} and c.n["4B"] == 9


def test_a_thin_zone_outside_the_pool_gets_no_ratio():
    runs = calibrate.ratios(pd.concat([_runs("police", "3A", [9] * 4), _runs("police", "2A", [1] * 5)]), 812.5)
    assert set(calibrate.by_zone(runs, ["2A", "3A"], pool=["2A"]).climate_zone) == {"2A"}


def test_ratios_reprice_old_runs_and_drop_failed_ones():
    s = _runs("police", "3A", [2, 2], price=650).assign(generator_kw=1.0, reopt_generator_kw=0.5)
    s.loc[1, "reopt_status"] = "error"
    r = calibrate.ratios(s, 750)
    assert len(r) == 1 and np.isclose(r.ratio.iloc[0], (200 + 50) / (100 + 100))
