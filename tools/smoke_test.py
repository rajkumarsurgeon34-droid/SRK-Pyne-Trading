"""CI check: catalog builds and one strategy backtests on synthetic NSE candles (no network)."""
import math, os, random, sys, tempfile
from pathlib import Path

os.environ.setdefault("SRK_PYNE_HOME", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

def main():
    from srkpyne import catalog, engine, nse
    cat = catalog.build_catalog(force=True)
    assert len(cat) > 380, len(cat)
    random.seed(7)
    t, p, rows = 1640000000 + 13500, 18000.0, []
    for i in range(800):
        o = p; p *= math.exp(random.gauss(0.0004, 0.011))
        rows.append((t + i * 86400, o, max(o, p) * 1.004, min(o, p) * 0.996, p, 0))
    nse.store_rows("NIFTY", "1D", rows, "smoke")
    r = engine.run_backtest("strategy_20_200_sma_strategy_ZqnuKIAw", "NIFTY", "1D",
                            settings={"initial_capital": 100000})
    assert r["ok"], r
    print(f"OK: {len(cat)} strategies, {r['summary']['total_trades']} trades in {r['seconds']}s")

if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
