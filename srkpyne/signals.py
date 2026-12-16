"""SRK Pyne Trading - live signals.

Runs your watch-listed strategies on the newest *closed* candle and reports, for each one,
what it would do right now: BUY / SELL (fills at the next candle open), HOLDING LONG/SHORT
(with entry, stop-loss, targets, open P&L), EXIT, or NO POSITION.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import catalog, engine, jobs, nse
from .paths import HOME, DATA_DIR

IST = ZoneInfo("Asia/Kolkata")

# The NIFTY 1-hour shortlist from the scanner - used until you pick your own
DEFAULT_WATCH = [
    "qqe_mod_ssl_hybrid_waddah_attar_explosion",
    "investments_swing_trading_strategy_for_different_assets",
    "twin_range_filter_algo",
    "multi_step_flexisupertrend_strategy_presenttrading",
    "pmax_on_rsi_w_t3_strategy",
]


# ------------------------------------------------------------------ watchlist (= the list chosen for signals)
def default_ids() -> list[str]:
    ids = []
    for prefix in DEFAULT_WATCH:
        hit = next((s["id"] for s in catalog.catalog()
                    if s["id"].removeprefix("strategy_").rsplit("_", 1)[0] == prefix), None)
        if hit:
            ids.append(hit)
    return ids


def get_watchlist() -> dict:
    from . import lists
    data = lists.load()
    lst = next((x for x in data["lists"] if x["id"] == data.get("signal_list")), None)
    if not lst:
        return {"list_id": None, "list_name": "", "symbol": "NIFTY", "tf": "60", "strategies": []}
    return {"list_id": lst["id"], "list_name": lst["name"], "symbol": lst.get("symbol", "NIFTY"),
            "tf": lst.get("tf", "60"), "strategies": [i["id"] for i in lst["items"] if catalog.get(i["id"])]}


def save_watchlist(data: dict) -> dict:
    """Update symbol/timeframe/members of the list used for signals."""
    from . import lists
    store = lists.load()
    lst = next((x for x in store["lists"] if x["id"] == store.get("signal_list")), None)
    if not lst:
        lst = lists.create("⭐ Signals")
        store = lists.load()
        store["signal_list"] = lst["id"]
        lst = lists.find(store, lst["id"])
    valid = {s["id"] for s in catalog.catalog()}
    lst["symbol"] = str(data.get("symbol") or lst.get("symbol") or "NIFTY").upper()
    lst["tf"] = data.get("tf") or lst.get("tf") or "60"
    if "strategies" in data:
        keep = {i["id"]: i for i in lst["items"]}
        lst["items"] = [keep.get(i) or {"id": i, "added": time.time()}
                        for i in dict.fromkeys(data["strategies"]) if i in valid]
    lists.save(store)
    return get_watchlist()


# ------------------------------------------------------------------ market clock
def market_status(now: float | None = None) -> dict:
    t = datetime.fromtimestamp(now or time.time(), IST)
    open_t = t.replace(hour=9, minute=15, second=0, microsecond=0)
    close_t = t.replace(hour=15, minute=30, second=0, microsecond=0)
    is_open = t.weekday() < 5 and open_t <= t < close_t
    return {"open": is_open, "now": t.strftime("%a %d %b %H:%M IST")}


def next_candle_close(tf: str, now: float | None = None) -> str | None:
    if tf not in nse.BAR_SECONDS:
        return None
    t = datetime.fromtimestamp(now or time.time(), IST)
    start = t.replace(hour=9, minute=15, second=0, microsecond=0)
    if t.weekday() >= 5 or t >= t.replace(hour=15, minute=30, second=0, microsecond=0):
        return "next trading day"
    if t < start:
        nxt = start.timestamp() + nse.BAR_SECONDS[tf]
    else:
        n = int((t.timestamp() - start.timestamp()) // nse.BAR_SECONDS[tf]) + 1
        nxt = start.timestamp() + n * nse.BAR_SECONDS[tf]
    nxt = min(nxt, t.replace(hour=15, minute=30, second=0, microsecond=0).timestamp())
    return datetime.fromtimestamp(nxt, IST).strftime("%H:%M")


# ------------------------------------------------------------------ signal logic
def _fmt_time(s: str | None) -> str:
    return (s or "")[:16].replace("T", " ")


def describe(run: dict, last_close: float, last_bar_time: str) -> dict:
    """Turn a finished backtest into 'what to do now'."""
    trades = run.get("trades") or []
    live = run.get("live") or {}
    size = live.get("size") or 0.0
    pending = live.get("pending") or []
    last = trades[-1] if trades else None
    out = {"strategy": run["strategy"], "ok": run["ok"], "error": run.get("error"),
           "last_close": last_close, "stops": [x["price"] for x in live.get("stops", [])],
           "targets": [x["price"] for x in live.get("targets", [])],
           "trails": [x["price"] for x in live.get("trails", [])]}
    if not run["ok"]:
        out["state"] = "ERROR"
        return out

    pend_entries = [p for p in pending if p.get("kind") == "entry"]
    pend_exits = [p for p in pending if p.get("kind") == "exit"]

    if size and last and last.get("open"):
        direction = "LONG" if size > 0 else "SHORT"
        entry = live.get("avg_price") or last.get("entry_price")
        pnl = ((last_close - entry) / entry * 100 * (1 if size > 0 else -1)) if entry else None
        out.update(state=f"HOLD {direction}", entry_price=entry, entry_time=_fmt_time(last.get("entry_time")),
                   open_pnl_pct=pnl, signal=last.get("entry_signal"))
        if pend_exits:
            out["state"] = f"EXIT {direction}"
        elif pend_entries and pend_entries[0].get("side") == ("sell" if size > 0 else "buy"):
            out["state"] = "REVERSE TO " + ("SHORT" if size > 0 else "LONG")
        return out

    if pend_entries:
        p = pend_entries[0]
        out.update(state="BUY" if p["side"] == "buy" else "SELL", signal=p.get("id"),
                   order_level=p.get("stop") or p.get("limit"))
        return out

    out["state"] = "NO POSITION"
    if last and not last.get("open") and last.get("exit_time"):
        out.update(last_trade={"dir": last.get("dir"), "exit_time": _fmt_time(last.get("exit_time")),
                               "profit_pct": last.get("profit_pct"),
                               "just_closed": _fmt_time(last.get("exit_time")) == last_bar_time})
    return out


def check(symbol: str, tf: str, strategy_ids: list[str] | None = None, settings: dict | None = None,
          refresh: bool = True, max_age: int = 240) -> dict:
    wl = get_watchlist()
    ids = strategy_ids or wl["strategies"]
    if not ids:
        raise ValueError("Your signal list is empty. Add strategies with ⭐ first.")
    settings = settings or {"initial_capital": 100000, "default_qty_type": "percent_of_equity",
                            "default_qty_value": 100, "commission_type": "percent", "commission_value": 0.03}

    csv_path = DATA_DIR / f"{nse.data_stem(symbol, tf)}.csv"
    fetch_note = None
    if refresh and (not csv_path.exists() or time.time() - csv_path.stat().st_mtime > max_age):
        try:
            nse.fetch_yahoo(symbol, tf)
        except Exception as e:  # noqa: BLE001
            if not csv_path.exists():
                raise
            fetch_note = f"Could not refresh candles ({e}); using saved data."
    info = nse.info(symbol, tf)
    if not info:
        raise FileNotFoundError(f"No candles for {symbol} {tf}.")
    last_bar = nse.candles(symbol, tf, 1)[-1]
    last_bar_time = datetime.fromtimestamp(last_bar[0], IST).strftime("%Y-%m-%d %H:%M")

    def one(sid):
        meta = catalog.get(sid) or {}
        try:
            r = engine.run_backtest(sid, symbol, tf, settings=settings, timeout=150, keep=False)
        except Exception as e:  # noqa: BLE001
            r = {"strategy": sid, "ok": False, "error": str(e), "trades": [], "live": {}}
        d = describe(r, last_bar[4], last_bar_time)
        d["title"] = meta.get("title", sid)
        d["tv_url"] = meta.get("tv_url", "")
        return d

    with ThreadPoolExecutor(jobs.WORKERS) as pool:
        results = list(pool.map(one, ids))
    order = {"BUY": 0, "SELL": 0, "REVERSE TO LONG": 1, "REVERSE TO SHORT": 1, "EXIT LONG": 2,
             "EXIT SHORT": 2, "HOLD LONG": 3, "HOLD SHORT": 3, "NO POSITION": 4, "ERROR": 5}
    results.sort(key=lambda r: order.get(r["state"], 9))
    return {"symbol": symbol.upper(), "tf": tf, "last_candle": last_bar_time, "last_close": last_bar[4],
            "checked": datetime.now(IST).strftime("%H:%M:%S"), "market": market_status(),
            "next_close": next_candle_close(tf), "note": fetch_note, "signals": results}
