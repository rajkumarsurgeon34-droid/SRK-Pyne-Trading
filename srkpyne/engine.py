"""SRK Pyne Trading - backtest engine.

Each backtest runs PyneCore in a fresh child process (scripts keep global state,
and a stuck script can be killed on timeout). Results are parsed from the
strategy-statistics and trade CSVs PyneCore writes.
"""
from __future__ import annotations

import csv
import json
import multiprocessing as mp
import os
import shutil
import time
import traceback
import uuid
from pathlib import Path

from .paths import STRATEGIES_DIR, RUNS_DIR, DATA_DIR
from . import nse

DEFAULT_TIMEOUT = 180


def _child(script: str, data: str, run_dir: str, inputs: dict, settings: dict, conn) -> None:
    os.environ["PYNE_NO_LOGO"] = "1"
    os.environ["PYNE_SAVE_SCRIPT_TOML"] = "0"     # never rewrite the shared strategy .toml
    try:
        from pynecore.core.ohlcv import OHLCVReader, ChartBarWindow
        from pynecore.core.syminfo import SymInfo
        from pynecore.core.script_runner import ScriptRunner

        data_path = Path(data)
        syminfo = SymInfo.load_toml(data_path.with_suffix(".toml"))
        out = Path(run_dir)
        with OHLCVReader(data_path) as reader:
            window = ChartBarWindow(reader.path, int(reader.start_timestamp), None)
            runner = ScriptRunner(
                Path(script), window.bars(), syminfo,
                strat_path=out / "strat.csv", trade_path=out / "trades.csv",
                inputs=inputs or None, settings=settings or None,
                last_bar_time=None,
            )
            runner.run()
        conn.send({"ok": True})
    except BaseException as e:  # noqa: BLE001 - report everything to the parent
        msg = str(e) or e.__class__.__name__
        conn.send({"ok": False, "error": msg.splitlines()[0][:400],
                   "trace": traceback.format_exc()[-3000:]})


def _num(v):
    if v in (None, ""):
        return None
    try:
        return float(v)
    except ValueError:
        return v


def parse_stats(path: Path) -> dict:
    stats = {}
    if not path.exists():
        return stats
    with path.open(encoding="utf-8") as f:
        r = csv.reader(f)
        header = next(r, None)
        for row in r:
            if not row or not row[0]:
                continue
            key = row[0].strip()
            vals = [_num(x) for x in row[1:]] + [None] * 6
            stats[key] = {"all": vals[0], "all_pct": vals[1], "long": vals[2],
                          "long_pct": vals[3], "short": vals[4], "short_pct": vals[5]}
    return stats


def parse_trades(path: Path) -> list[dict]:
    trades: dict[int, dict] = {}
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            n = int(row["Trade #"])
            t = trades.setdefault(n, {"n": n})
            price_key = next(k for k in row if k.startswith("Price"))
            profit_key = next(k for k in row if k.startswith("Profit") and not k.endswith("%"))
            cum_key = next(k for k in row if k.startswith("Cumulative profit") and not k.endswith("%"))
            side = "entry" if row["Type"].startswith("Entry") else "exit"
            t["dir"] = "long" if "long" in row["Type"].lower() else "short"
            t[f"{side}_time"] = row["Date/Time"]
            t[f"{side}_bar"] = int(row["Bar Index"])
            t[f"{side}_price"] = _num(row[price_key])
            t[f"{side}_signal"] = row["Signal"]
            t["qty"] = _num(row["Contracts"])
            t["profit"] = _num(row[profit_key])
            t["profit_pct"] = _num(row.get("Profit %"))
            if side == "exit":
                t["cum_profit"] = _num(row[cum_key])
                t["open"] = row["Signal"].strip() == "Open"
    return [trades[k] for k in sorted(trades)]


def summarize(stats: dict, trades: list[dict], capital: float) -> dict:
    g = lambda k, f="all": (stats.get(k) or {}).get(f)
    closed = [t for t in trades if "exit_time" in t and not t.get("open")]
    return {
        "net_profit": g("Net profit"), "net_profit_pct": g("Net profit", "all_pct"),
        "gross_profit": g("Gross profit"), "gross_loss": g("Gross loss"),
        "max_drawdown": g("Max equity drawdown"), "max_drawdown_pct": g("Max equity drawdown", "all_pct"),
        "buy_hold_pct": g("Buy & hold return", "all_pct"),
        "total_trades": g("Total trades") or len(closed), "open_trades": g("Total open trades"),
        "win_rate": g("Percent profitable", "all_pct"), "profit_factor": g("Profit factor"),
        "avg_trade": g("Avg P&L"), "avg_win": g("Avg winning trade"), "avg_loss": g("Avg losing trade"),
        "largest_win": g("Largest winning trade"), "largest_loss": g("Largest losing trade"),
        "sharpe": g("Sharpe ratio"), "sortino": g("Sortino ratio"),
        "commission": g("Commission paid"),
        "long_net": g("Net profit", "long"), "short_net": g("Net profit", "short"),
        "capital": capital,
    }


def run_backtest(strategy_id: str, symbol: str, tf: str, inputs: dict | None = None,
                 settings: dict | None = None, timeout: int = DEFAULT_TIMEOUT,
                 keep: bool = True) -> dict:
    script = STRATEGIES_DIR / "scripts" / f"{strategy_id}.py"
    if not script.exists():
        raise FileNotFoundError(f"Strategy not found: {strategy_id}")
    data = DATA_DIR / f"{nse.data_stem(symbol, tf)}.ohlcv"
    if not data.exists():
        raise FileNotFoundError(f"No candles for {symbol} {tf}. Download them first.")
    settings = dict(settings or {})
    settings.setdefault("currency", "INR")
    run_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    run_dir = RUNS_DIR / run_id
    run_dir.mkdir(parents=True)

    ctx = mp.get_context("spawn")
    # A Pipe (not a Queue) - Queues need POSIX semaphores, which some phones (Termux) lack
    parent, child = ctx.Pipe(duplex=False)
    t0 = time.time()
    p = ctx.Process(target=_child, args=(str(script), str(data), str(run_dir),
                                         inputs or {}, settings, child), daemon=True)
    p.start()
    child.close()
    result = None
    deadline = t0 + timeout
    while time.time() < deadline:
        try:
            if parent.poll(0.25):
                result = parent.recv()
                break
        except (EOFError, OSError):
            break
        if not p.is_alive() and not parent.poll(0):
            break
    if result is None:
        if p.is_alive():
            p.kill()
            result = {"ok": False, "error": f"Timed out after {timeout}s"}
        else:
            result = {"ok": False, "error": f"Engine stopped (exit code {p.exitcode})"}
    p.join(2)

    stats = parse_stats(run_dir / "strat.csv")
    trades = parse_trades(run_dir / "trades.csv")
    capital = float(settings.get("initial_capital") or 0) or None
    out = {
        "id": run_id, "strategy": strategy_id, "symbol": symbol.upper(), "tf": tf,
        "inputs": inputs or {}, "settings": settings, "ok": result["ok"] and bool(stats),
        "error": result.get("error") or (None if stats else "Strategy produced no statistics"),
        "seconds": round(time.time() - t0, 2),
        "summary": summarize(stats, trades, capital) if stats else {},
        "stats": stats, "trades": trades,
    }
    if result.get("trace"):
        out["trace"] = result["trace"]
    (run_dir / "result.json").write_text(json.dumps(out), encoding="utf-8")
    if not keep:
        shutil.rmtree(run_dir, ignore_errors=True)
    return out


def load_run(run_id: str) -> dict | None:
    f = RUNS_DIR / run_id / "result.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def list_runs(limit: int = 100) -> list[dict]:
    out = []
    for d in sorted(RUNS_DIR.iterdir(), reverse=True)[:limit]:
        r = load_run(d.name)
        if r:
            out.append({k: r[k] for k in ("id", "strategy", "symbol", "tf", "ok", "error", "seconds")}
                       | {"summary": r.get("summary", {})})
    return out
