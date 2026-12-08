"""REopt sizes for a sample of facilities, after run_all.py.

python scripts/run_reopt.py              NCTCOG sample -> results/tables/reopt_sample.csv
python scripts/run_reopt.py --statewide  rest of Texas -> results/tables/reopt_sample_statewide.csv
python scripts/run_reopt.py --statewide --dry-run   count only, no API calls

NCTCOG: for each kind, facilities are split into size quartiles of screening
critical load and an equal number is drawn from each (fixed seed), plus the
highest-SVI facility of each kind.

Statewide (Jones, 2026-12-08: "do the 411 runs"): NCTCOG is all climate zone
3A, already covered, so the statewide sample is the other zones (2A, 2B, 3B,
4B). In each kind x zone stratum, 4 per size quartile (16), or every facility
where the stratum has fewer than 16. Runs use the generator price in
config.yaml at run time, recorded in generator_per_kw_run."""
import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from tx_backup_power_screen import reopt  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--statewide", action="store_true")
ap.add_argument("--dry-run", action="store_true")
args = ap.parse_args()
cfg = yaml.safe_load(open(ROOT / "config.yaml"))
r = cfg["reopt"]
per_q = max(1, r["sample_per_kind"] // 4)


def quartile_draw(fac: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    fac = fac.copy()
    fac["q"] = fac.groupby(by).critical_kw.transform(
        lambda s: pd.qcut(s.rank(method="first"), min(4, len(s)), labels=False))
    return pd.concat([g.sample(min(len(g), per_q), random_state=r["seed"]) for _, g in fac.groupby(by + ["q"])])


if args.statewide:
    t = pd.read_csv(ROOT / "results" / "tables" / "facilities.csv", dtype={"tract": str})
    fac = t[t.critical_kw.notna() & t.size_check.isna() & t.climate_zone.ne("3A")
            & t.kind.isin(r["statewide_kinds"])].copy()
    small = fac.groupby(["kind", "climate_zone"]).facility_id.transform("size") < 4 * per_q
    sample = pd.concat([fac[small], quartile_draw(fac[~small], ["kind", "climate_zone"])]).drop_duplicates("facility_id")
    out_csv = ROOT / "results" / "tables" / "reopt_sample_statewide.csv"
    print(sample.groupby(["kind", "climate_zone"]).size().unstack(fill_value=0), flush=True)
else:
    t = pd.read_csv(ROOT / "results" / "tables" / "nctcog" / "facilities.csv", dtype={"tract": str})
    fac = t[t.critical_kw.notna() & t.size_check.isna() & t.svi_percentile.notna()].copy()
    draw = quartile_draw(fac, ["kind"])
    top = fac.sort_values("svi_percentile", ascending=False).groupby("kind").head(1)
    sample = pd.concat([top, draw]).drop_duplicates("facility_id")
    out_csv = ROOT / "results" / "tables" / "reopt_sample.csv"
print(len(sample), "facilities", flush=True)
if args.dry_run:
    sys.exit(0)
KEEP = ("facility_id", "kind", "name", "county", "climate_zone", "svi_percentile", "critical_kw", "generator_kw",
        "pv_kw", "battery_kw", "battery_kwh", "cost_usd")


def one(f):
    try:
        res = reopt.run(reopt.scenario(f.to_dict(), cfg), ROOT / "data" / "raw" / "external" / "reopt" /
                        f"{f.facility_id.replace(':', '_')}.json", poll_s=r["poll_s"])
        s = reopt.summarise(res)
    except Exception as e:                      # keep going; record the failure
        s = {"reopt_status": f"failed: {str(e)[:200]}"}
    return {**{k: f[k] for k in KEEP}, "generator_per_kw_run": cfg["costs"]["generator_per_kw"], **s}


# parallel jobs x one poll per poll_s stays under REopt's 1,000 calls an hour
rows = []
with ThreadPoolExecutor(max_workers=r["parallel"]) as ex:
    for row in ex.map(one, [f for _, f in sample.iterrows()]):
        rows.append(row)
        print(row["kind"], row.get("reopt_status"), len(rows), flush=True)
        pd.DataFrame(rows).round(1).to_csv(out_csv, index=False)
