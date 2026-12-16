"""SRK Pyne Trading - background jobs: data downloads and strategy scans (run many, rank)."""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import engine, catalog
from .paths import CACHE_DIR

JOBS: dict[str, dict] = {}
_lock = threading.Lock()
WORKERS = max(1, min(4, (os.cpu_count() or 2) - 1))

RANKERS = {
    "net_profit_pct": lambda s: s.get("net_profit_pct") or -1e9,
    "profit_factor": lambda s: s.get("profit_factor") or 0,
    "win_rate": lambda s: s.get("win_rate") or 0,
    "low_drawdown": lambda s: -(s.get("max_drawdown_pct") or 1e9),
    "return_to_dd": lambda s: (s.get("net_profit_pct") or 0) / max(s.get("max_drawdown_pct") or 0.1, 0.1),
}


def new_job(kind: str, **meta) -> dict:
    job = {"id": uuid.uuid4().hex[:10], "kind": kind, "status": "running", "done": 0,
           "total": 0, "started": time.time(), "results": [], "error": None, **meta}
    with _lock:
        JOBS[job["id"]] = job
    return job


def start_scan(symbol: str, tf: str, strategy_ids: list[str] | None, settings: dict,
               min_trades: int = 5, timeout: int = 90) -> dict:
    items = catalog.catalog()
    ids = strategy_ids or [s["id"] for s in items if not s["needs_security"]]
    job = new_job("scan", symbol=symbol.upper(), tf=tf, settings=settings, min_trades=min_trades)
    job["total"] = len(ids)

    def one(sid):
        if job["status"] == "cancelled":
            return
        try:
            r = engine.run_backtest(sid, symbol, tf, settings=settings, timeout=timeout, keep=False)
            row = {"strategy": sid, "ok": r["ok"], "error": r["error"], "summary": r["summary"],
                   "seconds": r["seconds"]}
        except Exception as e:  # noqa: BLE001
            row = {"strategy": sid, "ok": False, "error": str(e), "summary": {}}
        meta = catalog.get(sid) or {}
        row["title"] = meta.get("title", sid)
        row["grade"] = meta.get("grade")
        with _lock:
            job["results"].append(row)
            job["done"] += 1

    def runner():
        with ThreadPoolExecutor(WORKERS) as pool:
            list(pool.map(one, ids))
        if job["status"] == "running":
            job["status"] = "done"
        job["finished"] = time.time()
        (CACHE_DIR / f"scan_{job['id']}.json").write_text(json.dumps(job), encoding="utf-8")

    threading.Thread(target=runner, daemon=True).start()
    return job


def ranked(job: dict, by: str = "return_to_dd") -> list[dict]:
    key = RANKERS.get(by, RANKERS["return_to_dd"])
    good = [r for r in job["results"] if r["ok"]
            and (r["summary"].get("total_trades") or 0) >= job.get("min_trades", 0)]
    from .lists import suspicious
    for r in good:
        r["suspicious"] = suspicious(r["summary"])
    return sorted(good, key=lambda r: (r["suspicious"] is None, key(r["summary"])), reverse=True)


def public(job: dict, by: str = "return_to_dd", top: int = 100) -> dict:
    res = ranked(job, by)
    failed = [r for r in job["results"] if not r["ok"]]
    few = [r for r in job["results"] if r["ok"] and r not in res]
    return {k: v for k, v in job.items() if k != "results"} | {
        "ranked": res[:top], "failed": len(failed), "too_few_trades": len(few),
        "elapsed": round((job.get("finished") or time.time()) - job["started"], 1),
    }


def past_scans() -> list[dict]:
    out = []
    for f in sorted(CACHE_DIR.glob("scan_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:20]:
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
            JOBS.setdefault(j["id"], j)
            out.append({k: j.get(k) for k in ("id", "symbol", "tf", "status", "total", "done", "started")})
        except Exception:
            pass
    return out
