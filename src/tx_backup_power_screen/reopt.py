"""Size a facility's backup system with NREL REopt (API v3).

The key is read from NREL_API_KEY (process environment, else the Windows
user registry) and sent in the X-Api-Key header, never in a URL or a log.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import requests

BASE = "https://developer.nlr.gov/api/reopt/v3"


def api_key() -> str:
    k = os.environ.get("NREL_API_KEY")
    if not k and os.name == "nt":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as h:
            k = winreg.QueryValueEx(h, "NREL_API_KEY")[0]
    if not k:
        raise RuntimeError("NREL_API_KEY is not set")
    return k


def scenario(row: dict, cfg: dict) -> dict:
    """REopt inputs for one facility: its own annual use on a DOE reference
    load shape, 48-hour outages at several start times that must all be met, and the program's mix
    (PV and battery at least the screening start, generator sized freely)."""
    r, s = cfg["reopt"], cfg["sizing"]
    return {
        "Site": {"latitude": row["lat"], "longitude": row["lon"],
                 "roof_squarefeet": float(row["roof_sqft"] * s["roof_usable"]),
                 "min_resil_time_steps": s["outage_hours"]},
        "ElectricLoad": {"doe_reference_name": row["comstock"], "annual_kwh": float(row["annual_kwh"]),
                         "critical_load_fraction": s["critical_load_fraction"]},
        "ElectricTariff": {"blended_annual_energy_rate": r["energy_rate"], "blended_annual_demand_rate": 0.0},
        "ElectricUtility": {"outage_start_time_steps": r["outage_start_time_steps"],
                            "outage_durations": [s["outage_hours"]], "outage_probabilities": [1.0]},
        "PV": {"min_kw": float(row["pv_kw"])},
        "ElectricStorage": {"min_kw": float(row["battery_kw"]), "min_kwh": float(row["battery_kwh"])},
        "Generator": {"installed_cost_per_kw": cfg["costs"]["generator_per_kw"], "only_runs_during_grid_outage": True},
    }


def run(post: dict, cache: Path, poll_s: int = 10, timeout_s: int = 1800) -> dict:
    """Submit (or reuse a cached result) and wait for an optimal or error status."""
    if cache.exists():
        return json.loads(cache.read_text())
    h = {"X-Api-Key": api_key(), "Content-Type": "application/json"}
    for _ in range(20):                  # over the hourly limit (429): wait and retry, up to ~40 min
        r = requests.post(f"{BASE}/job/", headers=h, data=json.dumps(post), timeout=120)
        if r.status_code != 429:
            break
        time.sleep(120)
    if not r.ok:
        raise RuntimeError(f"REopt submit {r.status_code}: {r.text[:500]}")
    uuid = r.json()["run_uuid"]
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        time.sleep(poll_s)
        res = requests.get(f"{BASE}/job/{uuid}/results/", headers=h, timeout=120).json()
        status = res.get("status", "")
        if status.lower() not in ("optimizing...", "optimizing", ""):
            cache.parent.mkdir(parents=True, exist_ok=True)
            # Only an optimal result is reused; a failure (REopt's solver timeout, server down) is kept
            # beside it for the record and tried again on the next run.
            (cache if status == "optimal" else cache.with_suffix(".error.json")).write_text(json.dumps(res))
            return res
    raise TimeoutError(f"REopt job {uuid} still running after {timeout_s}s")


def summarise(res: dict) -> dict:
    o = res.get("outputs", {})

    def g(tech, key):
        return (o.get(tech) or {}).get(key)

    return {"reopt_status": res.get("status"),
            "reopt_pv_kw": g("PV", "size_kw"),
            "reopt_battery_kw": g("ElectricStorage", "size_kw"),
            "reopt_battery_kwh": g("ElectricStorage", "size_kwh"),
            "reopt_generator_kw": g("Generator", "size_kw"),
            "reopt_capital_cost_usd": g("Financial", "initial_capital_costs"),
            "reopt_npv_usd": g("Financial", "npv"),
            "reopt_messages": _errors(res)[:300]}


def _errors(res: dict) -> str:
    """REopt's error text: v3 returns messages.error as one string, older runs messages.errors as a list."""
    m = res.get("messages") or {}
    e = m.get("errors") or m.get("error") or []
    return "; ".join(str(x) for x in ([e] if isinstance(e, str) else e))
