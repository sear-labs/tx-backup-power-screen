"""REopt sizes for a pilot set (python scripts/run_reopt.py) after run_all.py.
Writes results/tables/reopt_pilot.csv beside the screening sizes."""
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from tx_backup_power_screen import reopt  # noqa: E402

cfg = yaml.safe_load(open(ROOT / "config.yaml"))
t = pd.read_csv(ROOT / "results" / "tables" / "facilities.csv", dtype={"tract": str})
fac = t[t.critical_kw.notna() & t.size_check.isna() & t.svi_percentile.notna()]
pilot = fac.sort_values("svi_percentile", ascending=False).groupby("kind").head(cfg["reopt"]["pilot_per_kind"])
rows = []
for _, r in pilot.iterrows():
    row = r.to_dict()
    res = reopt.run(reopt.scenario(row, cfg), ROOT / "data" / "raw" / "external" / "reopt" /
                    f"{r.facility_id.replace(':', '_')}.json")
    s = reopt.summarise(res)
    print(r.kind, r["name"][:40], s["reopt_status"], s["reopt_generator_kw"], s["reopt_pv_kw"], s["reopt_battery_kwh"],
          flush=True)
    rows.append({**{k: r[k] for k in ("facility_id", "kind", "name", "county", "svi_percentile", "critical_kw",
                                      "generator_kw", "pv_kw", "battery_kw", "battery_kwh", "cost_usd")}, **s})
pd.DataFrame(rows).round(1).to_csv(ROOT / "results" / "tables" / "reopt_pilot.csv", index=False)
