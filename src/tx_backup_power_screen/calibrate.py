"""REopt/screening cost ratios by facility kind and climate zone."""
from __future__ import annotations

import pandas as pd

RATIOS = ["ratio_p25", "ratio_median", "ratio_p75"]
COLUMNS = ["kind", "climate_zone", "n", *RATIOS, "basis"]


def ratios(sample: pd.DataFrame, price: float) -> pd.DataFrame:
    """The optimal runs, with REopt's capital cost over the screening cost at generator price `price` ($/kW).

    A run made at another price (`generator_per_kw_run`) has both its REopt and its screening generator repriced,
    with REopt's sizes held: an upper bound, since REopt could only pick a cheaper mix at the new price."""
    s = sample[sample.reopt_status.eq("optimal") & sample.reopt_capital_cost_usd.notna() & (sample.cost_usd > 0)].copy()
    delta = price - s.generator_per_kw_run
    s["ratio"] = ((s.reopt_capital_cost_usd + delta * s.reopt_generator_kw.fillna(0))
                  / (s.cost_usd + delta * s.generator_kw.fillna(0)))
    return s


def _quartiles(runs: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    return runs.groupby(by).ratio.agg(n="size", ratio_p25=lambda x: x.quantile(.25), ratio_median="median",
                                      ratio_p75=lambda x: x.quantile(.75)).reset_index()


def by_zone(runs: pd.DataFrame, zones: list[str], pool: list[str], min_n: int = 5) -> pd.DataFrame:
    """Ratio quartiles for every kind in every zone of `zones`.

    A kind with fewer than `min_n` runs in one of the `pool` zones takes that kind's runs from all the `pool` zones
    together (basis "pooled"); if those are still under `min_n`, or the zone is not in `pool`, it gets no ratio."""
    own = _quartiles(runs, ["kind", "climate_zone"])
    own = own[(own.n >= min_n) & own.climate_zone.isin(zones)].assign(basis="zone")
    allz = _quartiles(runs[runs.climate_zone.isin(pool)], ["kind"])
    allz = allz[allz.n >= min_n]
    have = set(zip(own.kind, own.climate_zone))
    fill = [{**r, "climate_zone": z, "basis": "pooled"} for r in allz.to_dict("records") for z in zones
            if z in pool and (r["kind"], z) not in have]
    out = pd.concat([own, pd.DataFrame(fill, columns=COLUMNS)]) if fill else own
    return out[COLUMNS].sort_values(["kind", "climate_zone"]).reset_index(drop=True)
