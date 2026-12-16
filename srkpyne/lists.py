"""SRK Pyne Trading - My Lists: named strategy lists you save to by hand or from the scanner."""
from __future__ import annotations

import json
import threading
import time
import uuid

from . import catalog
from .paths import HOME

LISTS_FILE = HOME / "lists.json"
OLD_WATCHLIST = HOME / "watchlist.json"
_lock = threading.Lock()


def suspicious(s: dict) -> str | None:
    """Results that are almost always a backtest artefact, not a real edge."""
    if not s:
        return None
    dd, pf, win, trades, net = (s.get("max_drawdown_pct") or 0, s.get("profit_factor") or 0,
                                s.get("win_rate") or 0, s.get("total_trades") or 0, s.get("net_profit_pct") or 0)
    if dd > 100:
        return "drawdown above 100% (impossible with real money)"
    if pf > 10 and trades >= 20:
        return "profit factor above 10 (usually repainting or grid logic)"
    if win > 85 and trades >= 20:
        return "win rate above 85% (usually repainting or grid logic)"
    if abs(net) < 0.5 and trades >= 20:
        return "tiny position size - result says nothing"
    return None


def passes(s: dict, min_trades: int = 30) -> bool:
    if not s:
        return False
    pf = s.get("profit_factor") or 0
    if not s.get("gross_loss") and (s.get("gross_profit") or 0) > 0:
        pf = float("inf")
    return pf >= 1.3 and (s.get("max_drawdown_pct") or 99) <= 20 and (s.get("total_trades") or 0) >= min_trades


def _snap(summary: dict | None, symbol: str | None, tf: str | None) -> dict | None:
    if not summary:
        return None
    keep = ("net_profit_pct", "max_drawdown_pct", "profit_factor", "win_rate", "total_trades", "buy_hold_pct")
    return {k: summary.get(k) for k in keep} | {"symbol": symbol, "tf": tf, "date": time.strftime("%d %b %Y")}


def _default() -> dict:
    """First run: turn the old ⭐ signal list into a list called 'Signals'."""
    strategies = []
    symbol, tf = "NIFTY", "60"
    if OLD_WATCHLIST.exists():
        try:
            old = json.loads(OLD_WATCHLIST.read_text(encoding="utf-8"))
            strategies, symbol, tf = old.get("strategies", []), old.get("symbol", "NIFTY"), old.get("tf", "60")
        except Exception:  # noqa: BLE001
            pass
    if not strategies:
        from .signals import default_ids
        strategies = default_ids()
    lid = "signals"
    return {"lists": [{"id": lid, "name": "⭐ Signals", "symbol": symbol, "tf": tf, "created": time.time(),
                       "items": [{"id": s, "added": time.time()} for s in strategies]}],
            "signal_list": lid}


def load() -> dict:
    with _lock:
        if LISTS_FILE.exists():
            try:
                return json.loads(LISTS_FILE.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                pass
        data = _default()
        LISTS_FILE.write_text(json.dumps(data), encoding="utf-8")
        return data


def save(data: dict) -> dict:
    with _lock:
        LISTS_FILE.write_text(json.dumps(data), encoding="utf-8")
    return data


def find(data: dict, list_id: str) -> dict:
    for lst in data["lists"]:
        if lst["id"] == list_id:
            return lst
    raise KeyError("List not found")


def public(data: dict | None = None) -> dict:
    data = data or load()
    out = []
    for lst in data["lists"]:
        items = []
        for it in lst["items"]:
            meta = catalog.get(it["id"])
            if not meta:
                continue                      # removed strategy (e.g. crypto-only)
            items.append(it | {"title": meta.get("title", it["id"]), "grade": meta.get("grade"),
                               "tv_url": meta.get("tv_url", "")})
        out.append({k: v for k, v in lst.items() if k != "items"} | {"items": items, "count": len(items)})
    return {"lists": out, "signal_list": data.get("signal_list")}


def create(name: str, symbol: str = "NIFTY", tf: str = "60") -> dict:
    data = load()
    lst = {"id": uuid.uuid4().hex[:8], "name": (name or "New list").strip()[:60], "symbol": symbol.upper(),
           "tf": tf, "created": time.time(), "items": []}
    data["lists"].append(lst)
    save(data)
    return lst


def update(list_id: str, name: str | None = None, symbol: str | None = None, tf: str | None = None,
           use_for_signals: bool | None = None) -> dict:
    data = load()
    lst = find(data, list_id)
    if name:
        lst["name"] = name.strip()[:60]
    if symbol:
        lst["symbol"] = symbol.upper()
    if tf:
        lst["tf"] = tf
    if use_for_signals:
        data["signal_list"] = list_id
    save(data)
    return lst


def delete(list_id: str) -> None:
    data = load()
    data["lists"] = [x for x in data["lists"] if x["id"] != list_id]
    if data.get("signal_list") == list_id:
        data["signal_list"] = data["lists"][0]["id"] if data["lists"] else None
    save(data)


def add(list_id: str, strategy: str, summary: dict | None = None, symbol: str | None = None,
        tf: str | None = None) -> dict:
    if not catalog.get(strategy):
        raise KeyError("Strategy not found")
    data = load()
    lst = find(data, list_id)
    item = {"id": strategy, "added": time.time()}
    snap = _snap(summary, symbol, tf)
    if snap:
        item["stats"] = snap
    lst["items"] = [x for x in lst["items"] if x["id"] != strategy] + [item]
    save(data)
    return lst


def remove(list_id: str, strategy: str) -> dict:
    data = load()
    lst = find(data, list_id)
    lst["items"] = [x for x in lst["items"] if x["id"] != strategy]
    save(data)
    return lst


def save_scan(job: dict, ranked: list[dict], mode: str = "passing", top: int = 10,
              list_id: str | None = None, name: str | None = None) -> dict:
    """Save the best scan results (never the suspicious ones) into a new or existing list."""
    good = [r for r in ranked if not suspicious(r["summary"])]
    if mode == "passing":
        chosen = [r for r in good if passes(r["summary"], job.get("min_trades", 30) or 30)]
    else:
        chosen = good[:max(1, int(top))]
    if not chosen:
        raise ValueError("No strategies qualify - try 'Top 10' instead of 'passes filter'.")
    tf_label = {"5": "5m", "15": "15m", "60": "1h", "1D": "1D", "1W": "1W"}.get(job["tf"], job["tf"])
    if list_id:
        lst_id = list_id
    else:
        lst_id = create(name or f"{job['symbol']} {tf_label} best · {time.strftime('%d %b')}",
                        job["symbol"], job["tf"])["id"]
    for r in chosen:
        add(lst_id, r["strategy"], r["summary"], job["symbol"], job["tf"])
    return {"list_id": lst_id, "saved": len(chosen),
            "skipped_suspicious": len([r for r in ranked if suspicious(r["summary"])])}
