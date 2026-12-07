"""REopt sizes for a sample of facilities (python scripts/run_reopt.py),
after run_all.py. The sample is stratified: for each kind, facilities are
split into size quartiles of screening critical load and an equal number is
drawn from each (fixed seed), plus the highest-SVI facility of each kind.
Writes results/tables/reopt_sample.csv beside the screening sizes."""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from tx_backup_power_screen import reopt  # noqa: E402

cfg = yaml.safe_load(open(ROOT / "config.yaml"))
r = cfg["reopt"]
t = pd.read_csv(ROOT / "results" / "tables" / "nctcog" / "facilities.csv", dtype={"tract": str})   # the REopt sample is NCTCOG
fac = t[t.critical_kw.notna() & t.size_check.isna() & t.svi_percentile.notna()].copy()
fac["q"] = fac.groupby("kind").critical_kw.transform(lambda s: pd.qcut(s.rank(method="first"), 4, labels=False))
per_q = max(1, r["sample_per_kind"] // 4)
draw = pd.concat([g.sample(min(len(g), per_q), random_state=r["seed"]) for _, g in fac.groupby(["kind", "q"])])
top = fac.sort_values("svi_percentile", ascending=False).groupby("kind").head(1)
sample = pd.concat([top, draw]).drop_duplicates("facility_id")
print(len(sample), "facilities", flush=True)
KEEP = ("facility_id", "kind", "name", "county", "svi_percentile", "critical_kw", "generator_kw", "pv_kw",
        "battery_kw", "battery_kwh", "cost_usd")


def one(f):
    try:
        res = reopt.run(reopt.scenario(f.to_dict(), cfg), ROOT / "data" / "raw" / "external" / "reopt" /
                        f"{f.facility_id.replace(':', '_')}.json", poll_s=r["poll_s"])
        s = reopt.summarise(res)
    except Exception as e:                      # keep going; record the failure
        s = {"reopt_status": f"failed: {str(e)[:200]}"}
    return {**{k: f[k] for k in KEEP}, **s}


# parallel jobs x one poll per poll_s stays under REopt's 1,000 calls an hour
rows = []
with ThreadPoolExecutor(max_workers=r["parallel"]) as ex:
    for row in ex.map(one, [f for _, f in sample.iterrows()]):
        rows.append(row)
        print(row["kind"], row.get("reopt_status"), len(rows), flush=True)
        pd.DataFrame(rows).round(1).to_csv(ROOT / "results" / "tables" / "reopt_sample.csv", index=False)
