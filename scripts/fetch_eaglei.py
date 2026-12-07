"""Cache EAGLE-I county outages for the configured years (Texas counties only).
Streams each yearly national file (about 1-1.4 GB) and keeps only Texas."""
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from tx_backup_power_screen import sources  # noqa: E402

cfg = yaml.safe_load(open(ROOT / "config.yaml"))
for y in cfg["eaglei"]["years"]:
    t = time.time()
    d = sources.eaglei_year(cfg["eaglei"], y, cfg["state_fips"])
    print(y, len(d), f"{time.time() - t:.0f}s", flush=True)
