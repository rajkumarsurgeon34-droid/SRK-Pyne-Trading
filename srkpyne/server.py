"""SRK Pyne Trading - API server + web dashboard.

Run:  python -m srkpyne.server            (http://127.0.0.1:8765)
      python -m srkpyne.server --lan      (reachable from your phone on the same Wi-Fi)
"""
from __future__ import annotations

import argparse
import os
import secrets
import socket
import threading

from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, catalog, engine, jobs, lists, nse, signals
from .paths import WEB_DIR, HOME, STRATEGIES_DIR

app = FastAPI(title="SRK Pyne Trading", version=__version__)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

PIN = os.environ.get("SRK_PYNE_PIN", "")   # set by --lan; phone must send it


@app.middleware("http")
async def pin_guard(request: Request, call_next):
    if PIN and request.url.path.startswith("/api/") and request.url.path != "/api/ping":
        client = request.client.host if request.client else ""
        if client not in ("127.0.0.1", "::1") and request.headers.get("x-srk-pin") != PIN:
            return JSONResponse({"detail": "Wrong or missing PIN"}, status_code=401)
    return await call_next(request)


# ------------------------------------------------------------------ meta
@app.get("/api/ping")
def ping():
    return {"app": "SRK Pyne Trading", "version": __version__, "pin_required": bool(PIN),
            "strategies_ready": (STRATEGIES_DIR / "scripts").exists()}


@app.get("/api/meta")
def meta():
    cat = catalog.catalog()
    tags = sorted({t for s in cat for t in s["tags"]})
    return {"strategies": len(cat), "tags": tags, "timeframes": [
        {"tf": k, "label": v[2], "max_days": v[1]} for k, v in nse.TIMEFRAMES.items()],
        "home": str(HOME), "workers": jobs.WORKERS}


@app.get("/api/lan")
def lan(request: Request):
    """Phone connection details - only shown to the computer running SRK Pyne Trading."""
    if not request.client or request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(403)
    return {"enabled": os.environ.get("SRK_PYNE_LAN") == "1",
            "url": f"http://{lan_ip()}:{os.environ.get('SRK_PYNE_PORT', '8765')}", "pin": PIN}


# ------------------------------------------------------------------ strategies
@app.get("/api/strategies")
def strategies(q: str = "", tag: str = "", grade: str = "", single_tf_only: bool = False):
    words = q.lower().split()
    out = []
    for s in catalog.catalog():
        hay = (s["title"] + " " + s["id"] + " " + " ".join(s["tags"])).lower()
        if words and not all(w in hay for w in words):
            continue
        if tag and tag not in s["tags"]:
            continue
        if grade and s["grade"] != grade:
            continue
        if single_tf_only and s["needs_security"]:
            continue
        out.append({k: s[k] for k in ("id", "title", "grade", "tags", "needs_security", "tv_url")}
                   | {"n_inputs": sum(1 for i in s["inputs"] if i["editable"])})
    return out


@app.get("/api/strategies/{sid}")
def strategy(sid: str):
    s = catalog.get(sid)
    if not s:
        raise HTTPException(404, "Strategy not found")
    return s


@app.get("/api/strategies/{sid}/pine")
def strategy_pine(sid: str):
    s = catalog.get(sid)
    if not s:
        raise HTTPException(404)
    pine = STRATEGIES_DIR / "assets" / "strategy" / s["grade"] / f"{sid.removeprefix('strategy_')}.pine"
    py = STRATEGIES_DIR / "scripts" / f"{sid}.py"
    return {"pine": pine.read_text(encoding="utf-8", errors="replace") if pine.exists() else "",
            "python": py.read_text(encoding="utf-8", errors="replace") if py.exists() else ""}


# ------------------------------------------------------------------ market data
@app.get("/api/symbols")
def symbols():
    return nse.symbols()


@app.get("/api/data")
def data_list():
    return nse.downloaded()


class FetchReq(BaseModel):
    symbol: str
    tf: str = "1D"
    days: int | None = None


@app.post("/api/data/fetch")
def data_fetch(req: FetchReq):
    try:
        return nse.fetch_yahoo(req.symbol, req.tf, req.days)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))


@app.post("/api/data/upload")
async def data_upload(symbol: str = Form(...), tf: str = Form(...), file: UploadFile = File(...)):
    if tf not in nse.TIMEFRAMES:
        raise HTTPException(400, "Unknown timeframe")
    try:
        rows = nse.parse_upload(await file.read())
        return nse.store_rows(symbol, tf, rows, name=f"{symbol} (uploaded)")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))


@app.get("/api/data/{symbol}/{tf}/candles")
def data_candles(symbol: str, tf: str, n: int = 1500):
    if not nse.info(symbol, tf):
        raise HTTPException(404, "Not downloaded")
    return nse.candles(symbol, tf, n)


# ------------------------------------------------------------------ backtests
class BacktestReq(BaseModel):
    strategy: str
    symbol: str
    tf: str = "1D"
    inputs: dict = {}
    settings: dict = {}
    auto_fetch: bool = True


@app.post("/api/backtest")
def backtest(req: BacktestReq):
    if not catalog.get(req.strategy):
        raise HTTPException(404, "Strategy not found")
    if not nse.info(req.symbol, req.tf):
        if not req.auto_fetch:
            raise HTTPException(400, "Download candles first")
        try:
            nse.fetch_yahoo(req.symbol, req.tf)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, f"Could not download {req.symbol}: {e}")
    return engine.run_backtest(req.strategy, req.symbol, req.tf, req.inputs, req.settings)


@app.get("/api/runs")
def runs():
    return engine.list_runs()


@app.get("/api/runs/{run_id}")
def run(run_id: str):
    r = engine.load_run(run_id)
    if not r:
        raise HTTPException(404)
    return r


# ------------------------------------------------------------------ scans
class ScanReq(BaseModel):
    symbol: str
    tf: str = "1D"
    strategies: list[str] | None = None
    settings: dict = {}
    min_trades: int = 5


@app.post("/api/scan")
def scan(req: ScanReq):
    if not nse.info(req.symbol, req.tf):
        try:
            nse.fetch_yahoo(req.symbol, req.tf)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, f"Could not download {req.symbol}: {e}")
    job = jobs.start_scan(req.symbol, req.tf, req.strategies, req.settings, req.min_trades)
    return jobs.public(job)


@app.get("/api/scan")
def scans():
    return jobs.past_scans()


@app.get("/api/scan/{job_id}")
def scan_status(job_id: str, by: str = "return_to_dd", top: int = 100):
    job = jobs.JOBS.get(job_id)
    if not job:
        jobs.past_scans()
        job = jobs.JOBS.get(job_id)
    if not job:
        raise HTTPException(404)
    return jobs.public(job, by, top)


@app.post("/api/scan/{job_id}/cancel")
def scan_cancel(job_id: str):
    job = jobs.JOBS.get(job_id)
    if job and job["status"] == "running":
        job["status"] = "cancelled"
    return {"ok": True}


# ------------------------------------------------------------------ live signals
@app.get("/api/watchlist")
def watchlist_get():
    wl = signals.get_watchlist()
    return wl | {"items": [{"id": i, "title": (catalog.get(i) or {}).get("title", i)} for i in wl["strategies"]]}


@app.put("/api/watchlist")
def watchlist_put(data: dict):
    return signals.save_watchlist(data)


# ------------------------------------------------------------------ my lists
@app.get("/api/lists")
def lists_get():
    return lists.public()


class ListReq(BaseModel):
    name: str | None = None
    symbol: str | None = None
    tf: str | None = None
    use_for_signals: bool | None = None


@app.post("/api/lists")
def lists_create(req: ListReq):
    return lists.create(req.name or "New list", req.symbol or "NIFTY", req.tf or "60")


@app.patch("/api/lists/{list_id}")
def lists_update(list_id: str, req: ListReq):
    try:
        return lists.update(list_id, req.name, req.symbol, req.tf, req.use_for_signals)
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.delete("/api/lists/{list_id}")
def lists_delete(list_id: str):
    lists.delete(list_id)
    return {"ok": True}


class ListItemReq(BaseModel):
    strategy: str
    summary: dict | None = None
    symbol: str | None = None
    tf: str | None = None


@app.post("/api/lists/{list_id}/add")
def lists_add(list_id: str, req: ListItemReq):
    try:
        return lists.add(list_id, req.strategy, req.summary, req.symbol, req.tf)
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.post("/api/lists/{list_id}/remove")
def lists_remove(list_id: str, req: ListItemReq):
    try:
        return lists.remove(list_id, req.strategy)
    except KeyError as e:
        raise HTTPException(404, str(e))


class SaveScanReq(BaseModel):
    mode: str = "passing"
    top: int = 10
    list_id: str | None = None
    name: str | None = None


@app.post("/api/scan/{job_id}/save")
def scan_save(job_id: str, req: SaveScanReq):
    job = jobs.JOBS.get(job_id)
    if not job:
        jobs.past_scans()
        job = jobs.JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Scan not found")
    try:
        return lists.save_scan(job, jobs.ranked(job), req.mode, req.top, req.list_id, req.name)
    except (ValueError, KeyError) as e:
        raise HTTPException(400, str(e))


class SignalReq(BaseModel):
    symbol: str | None = None
    tf: str | None = None
    strategies: list[str] | None = None
    settings: dict | None = None
    refresh: bool = True


@app.post("/api/signals")
def signals_check(req: SignalReq):
    wl = signals.get_watchlist()
    try:
        return signals.check(req.symbol or wl["symbol"], req.tf or wl["tf"], req.strategies,
                             req.settings, req.refresh)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))


# ------------------------------------------------------------------ web app
if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    @app.get("/")
    def index():
        return FileResponse(WEB_DIR / "index.html")


def lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def serve(host: str = "127.0.0.1", port: int = 8765, pin: str = "", log: str = "warning"):
    import uvicorn
    global PIN
    PIN = pin
    threading.Thread(target=catalog.catalog, daemon=True).start()   # warm the catalog
    uvicorn.run(app, host=host, port=port, log_level=log)


def main():
    import multiprocessing
    multiprocessing.freeze_support()
    ap = argparse.ArgumentParser(description="SRK Pyne Trading server")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8765)))
    ap.add_argument("--lan", action="store_true", help="allow phones on your Wi-Fi to connect")
    ap.add_argument("--host", default=None)
    ap.add_argument("--pin", default=os.environ.get("SRK_PYNE_PIN"))
    a = ap.parse_args()
    host = a.host or ("0.0.0.0" if a.lan else "127.0.0.1")
    pin = a.pin if a.pin is not None else (f"{secrets.randbelow(10**6):06d}" if a.lan else "")
    if not pin and os.environ.get("SRK_PYNE_REQUIRE_PIN") == "1":
        pin = f"{secrets.randbelow(10**6):06d}"
        print("No SRK_PYNE_PIN secret set - using a temporary PIN:", pin, flush=True)
    os.environ["SRK_PYNE_LAN"] = "1" if host == "0.0.0.0" else "0"
    os.environ["SRK_PYNE_PORT"] = str(a.port)
    print(f"SRK Pyne Trading {__version__} -> http://127.0.0.1:{a.port}")
    if host == "0.0.0.0":
        print(f"Phone (same Wi-Fi): http://{lan_ip()}:{a.port}   PIN: {pin or '(none)'}")
    serve(host, a.port, pin)


if __name__ == "__main__":
    main()
