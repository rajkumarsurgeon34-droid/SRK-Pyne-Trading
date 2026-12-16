"""Where SRK Pyne Trading keeps its files (works from source and inside the Windows .exe)."""
import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    APP_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    APP_DIR = Path(__file__).resolve().parent.parent

STRATEGIES_DIR = Path(os.environ.get("SRK_PYNE_STRATEGIES", APP_DIR / "strategies"))
WEB_DIR = Path(__file__).resolve().parent / "web" if not getattr(sys, "frozen", False) \
    else APP_DIR / "srkpyne" / "web"

if os.environ.get("SRK_PYNE_HOME"):
    HOME = Path(os.environ["SRK_PYNE_HOME"])
elif os.name == "nt":
    HOME = Path(os.environ.get("APPDATA", Path.home())) / "SRK Pyne Trading"
else:
    HOME = Path.home() / ".srk-pyne"

DATA_DIR = HOME / "data"        # downloaded NSE candles (.csv/.ohlcv/.toml)
RUNS_DIR = HOME / "runs"        # per-backtest output
CACHE_DIR = HOME / "cache"      # catalog.json, scan results
for d in (DATA_DIR, RUNS_DIR, CACHE_DIR):
    d.mkdir(parents=True, exist_ok=True)
