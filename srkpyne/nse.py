"""SRK Pyne Trading - Indian market (NSE/BSE) candles.

Downloads OHLCV from Yahoo Finance (free, no login) and stores it in PyneCore's
``.ohlcv`` format with an NSE trading session (Mon-Fri 09:15-15:30 IST, INR).
Users can also upload their own CSV (e.g. exported from Angel One / HDFC Securities).
"""
from __future__ import annotations

import csv
import io
import re
import time
from dataclasses import replace
from datetime import datetime, timezone, time as dtime
from pathlib import Path

from .paths import DATA_DIR

IST = "Asia/Kolkata"

INDICES = [
    ("NIFTY", "^NSEI", "Nifty 50"),
    ("BANKNIFTY", "^NSEBANK", "Nifty Bank"),
    ("SENSEX", "^BSESN", "BSE Sensex"),
    ("FINNIFTY", "NIFTY_FIN_SERVICE.NS", "Nifty Financial Services"),
    ("MIDCPNIFTY", "NIFTY_MID_SELECT.NS", "Nifty Midcap Select"),
    ("NIFTYIT", "^CNXIT", "Nifty IT"),
    ("INDIAVIX", "^INDIAVIX", "India VIX"),
]

FNO_STOCKS = """RELIANCE HDFCBANK ICICIBANK INFY TCS SBIN BHARTIARTL ITC LT KOTAKBANK AXISBANK
HINDUNILVR BAJFINANCE MARUTI SUNPHARMA TATAMOTORS M&M NTPC TITAN ULTRACEMCO ASIANPAINT
POWERGRID ONGC TATASTEEL ADANIENT ADANIPORTS COALINDIA BAJAJFINSV HCLTECH WIPRO TECHM
JSWSTEEL HINDALCO GRASIM NESTLEIND CIPLA DRREDDY DIVISLAB EICHERMOT HEROMOTOCO BAJAJ-AUTO
BRITANNIA APOLLOHOSP INDUSINDBK SBILIFE HDFCLIFE TATACONSUM BPCL SHRIRAMFIN TRENT BEL HAL
DLF VEDL IRCTC BANKBARODA PNB CANBK TATAPOWER GAIL ZYDUSLIFE LUPIN AUROPHARMA PIDILITIND
SIEMENS ABB DMART CHOLAFIN MUTHOOTFIN LICHSGFIN IDFCFIRSTB FEDERALBNK AUBANK INDIGO
TVSMOTOR ASHOKLEY BHEL SAIL NMDC JINDALSTEL HAVELLS VOLTAS DIXON POLYCAB PERSISTENT
COFORGE LTIM MPHASIS NAUKRI PAYTM ZOMATO PFC RECLTD IRFC IOC HINDPETRO""".split()

TIMEFRAMES = {
    # TradingView period: (Yahoo interval, max days of history Yahoo gives, label)
    "5": ("5m", 59, "5 min"),
    "15": ("15m", 59, "15 min"),
    "60": ("60m", 729, "1 hour"),
    "1D": ("1d", 365 * 20, "1 day"),
    "1W": ("1wk", 365 * 20, "1 week"),
}


def symbols() -> list[dict]:
    out = [{"symbol": s, "yahoo": y, "name": n, "kind": "index"} for s, y, n in INDICES]
    out += [{"symbol": s, "yahoo": f"{s}.NS", "name": s, "kind": "stock"} for s in FNO_STOCKS]
    return out


def yahoo_ticker(symbol: str) -> str:
    symbol = symbol.strip().upper()
    for s, y, _ in INDICES:
        if symbol in (s, y.upper()):
            return y
    if symbol.endswith((".NS", ".BO")) or symbol.startswith("^"):
        return symbol
    return f"{symbol}.NS"


def safe_name(symbol: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", symbol).strip("_").upper()


def data_stem(symbol: str, tf: str) -> str:
    return f"NSE_{safe_name(symbol)}_{tf}"


# ----------------------------------------------------------------------------- storage

def _write_csv(path: Path, rows: list[tuple]) -> None:
    rows = sorted({r[0]: r for r in rows}.values())
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["time", "open", "high", "low", "close", "volume"])
        for r in rows:
            o, h, l, c = (float(x) for x in r[1:5])
            if min(o, h, l, c) <= 0:
                continue                      # skip broken bars from the data feed
            h, l = max(o, h, l, c), min(o, h, l, c)   # repair bad high/low prints
            w.writerow([int(r[0]), f"{o:.4f}", f"{h:.4f}", f"{l:.4f}", f"{c:.4f}", int(float(r[5] or 0))])


def _nse_syminfo(csv_path: Path, symbol: str, tf: str, name: str):
    """Convert the CSV to .ohlcv and give it an NSE session + INR syminfo."""
    from pynecore.core.data_converter import DataConverter
    from pynecore.core.syminfo import SymInfo, SymInfoInterval, SymInfoSession

    DataConverter().convert_to_ohlcv(csv_path, force=True, provider="NSE",
                                     symbol=safe_name(symbol), timezone="UTC")
    toml = csv_path.with_suffix(".toml")
    info = SymInfo.load_toml(toml)
    open_t, close_t = dtime(9, 15), dtime(15, 30)
    is_index = symbol.upper() in {s for s, _, _ in INDICES} or symbol.startswith("^")
    info = replace(
        info,
        prefix="NSE", ticker=safe_name(symbol), description=name or symbol,
        currency="INR", basecurrency="INR", period=tf,
        type="index" if is_index else "stock",
        mintick=0.05, pricescale=20, minmove=1, pointvalue=1.0,
        mincontract=0.01 if is_index else 1.0,   # index: fractional units so % sizing works
        timezone=IST, country="IN",
        opening_hours=[SymInfoInterval(day=d, start=open_t, end=close_t) for d in range(5)],
        session_starts=[SymInfoSession(day=d, time=open_t) for d in range(5)],
        session_ends=[SymInfoSession(day=d, time=close_t) for d in range(5)],
        session_anchors=[], session_schedules=[], session_corrections={},
    )
    info.save_toml(toml)
    return info


BAR_SECONDS = {"5": 300, "15": 900, "60": 3600}


def drop_incomplete(rows: list[tuple], tf: str, now: float | None = None) -> list[tuple]:
    """Remove candles that are still forming, so signals only use closed candles."""
    from zoneinfo import ZoneInfo
    now = now or time.time()
    z = ZoneInfo(IST)

    def closed(ts: int) -> bool:
        start = datetime.fromtimestamp(ts, z)
        session_end = start.replace(hour=15, minute=30, second=0, microsecond=0)
        if tf in BAR_SECONDS:
            end = min(ts + BAR_SECONDS[tf], int(session_end.timestamp()))
        elif tf == "1W":
            from datetime import timedelta
            friday = start + timedelta(days=(4 - start.weekday()) % 7)
            end = int(friday.replace(hour=15, minute=30, second=0).timestamp())
        else:  # 1D
            end = int(session_end.timestamp())
        return end <= now

    rows = sorted(rows)
    while rows and not closed(int(rows[-1][0])):
        rows.pop()
    return rows


def _fetch_yahoo_plain(ticker: str, interval: str, days: int) -> list[tuple]:
    """Yahoo chart API with only the standard library (used on phones / Termux)."""
    import json as _json
    import urllib.parse
    import urllib.request
    now = int(time.time())
    q = urllib.parse.urlencode({"period1": max(0, now - days * 86400), "period2": now,
                                "interval": interval, "includePrePost": "false", "events": "div,splits"})
    last_err = None
    for host in ("query1", "query2"):
        url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}?{q}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) SRKPyneTrading/1.0",
                                                   "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = _json.loads(r.read().decode("utf-8"))
            res = data["chart"]["result"][0]
            qt = res["indicators"]["quote"][0]
            rows = []
            for i, ts in enumerate(res.get("timestamp") or []):
                o, h, l, c = qt["open"][i], qt["high"][i], qt["low"][i], qt["close"][i]
                if None in (o, h, l, c):
                    continue
                rows.append((int(ts), o, h, l, c, (qt.get("volume") or [0] * (i + 1))[i] or 0))
            return rows
        except Exception as e:  # noqa: BLE001
            last_err = e
    raise RuntimeError(f"Yahoo Finance did not answer for {ticker}: {last_err}")


def fetch_yahoo(symbol: str, tf: str = "1D", days: int | None = None) -> dict:
    """Download candles for an NSE symbol and store them. Returns a data summary."""
    try:
        import pandas as pd
        import yfinance as yf
    except ImportError:          # phone / Termux install: no pandas or yfinance
        if tf not in TIMEFRAMES:
            raise ValueError(f"Timeframe must be one of {', '.join(TIMEFRAMES)}")
        interval, max_days, _ = TIMEFRAMES[tf]
        ticker = yahoo_ticker(symbol)
        rows = _fetch_yahoo_plain(ticker, interval, min(days or max_days, max_days))
        if tf in ("1D", "1W"):   # stamp daily/weekly bars at the 09:15 IST open
            from zoneinfo import ZoneInfo
            z = ZoneInfo(IST)
            rows = [(int(datetime.fromtimestamp(r[0], z).replace(hour=9, minute=15, second=0).timestamp()),
                     *r[1:]) for r in rows]
        rows = drop_incomplete(rows, tf)
        if not rows:
            raise RuntimeError(f"No data from Yahoo Finance for {ticker} ({interval}).")
        return store_rows(symbol, tf, rows, name=ticker)

    if tf not in TIMEFRAMES:
        raise ValueError(f"Timeframe must be one of {', '.join(TIMEFRAMES)}")
    interval, max_days, _ = TIMEFRAMES[tf]
    days = min(days or max_days, max_days)
    ticker = yahoo_ticker(symbol)
    df = None
    for attempt in range(3):
        try:
            df = yf.download(ticker, period=f"{days}d" if days < 3650 else "max",
                             interval=interval, auto_adjust=False, progress=False,
                             multi_level_index=False, threads=False)
            if df is not None and len(df):
                break
        except Exception:
            pass
        time.sleep(1.5 * (attempt + 1))
    if df is None or not len(df):
        raise RuntimeError(f"No data from Yahoo Finance for {ticker} ({interval}). "
                           "Check the symbol, or upload a CSV instead.")
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    idx = df.index
    if idx.tz is None:
        idx = idx.tz_localize(IST)
    if tf in ("1D", "1W"):
        # daily bars: stamp them at the 09:15 IST open
        idx = idx.tz_convert(IST).normalize() + pd.Timedelta(hours=9, minutes=15)
    rows = [(int(ts.timestamp()), o, h, l, c, v) for ts, o, h, l, c, v in
            zip(idx, df["Open"], df["High"], df["Low"], df["Close"], df.get("Volume", 0))]
    return store_rows(symbol, tf, drop_incomplete(rows, tf), name=ticker)


def store_rows(symbol: str, tf: str, rows: list[tuple], name: str = "") -> dict:
    if len(rows) < 50:
        raise ValueError("Need at least 50 candles to backtest.")
    path = DATA_DIR / f"{data_stem(symbol, tf)}.csv"
    _write_csv(path, rows)
    _nse_syminfo(path, symbol, tf, name)
    return info(symbol, tf)


def parse_upload(content: bytes) -> list[tuple]:
    """Accept CSVs from brokers/TradingView: a date/time column + open/high/low/close[/volume]."""
    text = content.decode("utf-8-sig", errors="replace")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    header = [h.strip().lower() for h in next(reader)]

    def col(*names):
        for n in names:
            for i, h in enumerate(header):
                if h == n or h.startswith(n):
                    return i
        return None

    it = col("time", "timestamp", "datetime", "date")
    io_, ih, il, ic = col("open", "o"), col("high", "h"), col("low", "l"), col("close", "c")
    iv = col("volume", "vol", "v")
    if None in (it, io_, ih, il, ic):
        raise ValueError("CSV needs columns: date/time, open, high, low, close (volume optional)")
    date_col2 = col("time") if header[it].startswith("date") and col("time") not in (None, it) else None
    rows = []
    for r in reader:
        if not r or len(r) <= max(ic, ih, il, io_):
            continue
        raw = r[it].strip() + (" " + r[date_col2].strip() if date_col2 is not None else "")
        ts = _parse_time(raw)
        if ts is None:
            continue
        try:
            rows.append((ts, float(r[io_]), float(r[ih]), float(r[il]), float(r[ic]),
                         float(r[iv]) if iv is not None and iv < len(r) and r[iv].strip() else 0))
        except ValueError:
            continue
    return rows


def _parse_time(raw: str) -> int | None:
    raw = raw.strip().strip('"')
    if re.fullmatch(r"\d{9,13}(\.\d+)?", raw):
        v = float(raw)
        return int(v / 1000 if v > 1e11 else v)
    from zoneinfo import ZoneInfo
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M", "%d-%m-%Y %H:%M:%S",
                "%d/%m/%Y %H:%M:%S", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y"):
        try:
            dt = datetime.strptime(raw.replace("+05:30", "+0530").replace("Z", "+0000"), fmt)
        except ValueError:
            continue
        if dt.tzinfo is None:
            if dt.hour == 0 and dt.minute == 0:
                dt = dt.replace(hour=9, minute=15)
            dt = dt.replace(tzinfo=ZoneInfo(IST))
        return int(dt.timestamp())
    return None


def info(symbol: str, tf: str) -> dict | None:
    path = DATA_DIR / f"{data_stem(symbol, tf)}.csv"
    if not path.exists() or not path.with_suffix(".ohlcv").exists():
        return None
    with path.open(encoding="utf-8") as f:
        lines = f.read().splitlines()
    first, last = lines[1].split(","), lines[-1].split(",")
    from zoneinfo import ZoneInfo
    fmt = lambda t: datetime.fromtimestamp(int(t), timezone.utc).astimezone(ZoneInfo(IST)).strftime("%Y-%m-%d %H:%M")
    return {"symbol": symbol.upper(), "tf": tf, "bars": len(lines) - 1,
            "from": fmt(first[0]), "to": fmt(last[0]), "last_close": float(last[4]),
            "updated": datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
            "csv": str(path), "ohlcv": str(path.with_suffix(".ohlcv"))}


def downloaded() -> list[dict]:
    out = []
    for p in sorted(DATA_DIR.glob("NSE_*.csv")):
        m = re.fullmatch(r"NSE_(.+)_(5|15|60|1D|1W)", p.stem)
        if m and (i := info(m.group(1), m.group(2))):
            out.append(i)
    return out


def candles(symbol: str, tf: str, max_points: int = 1500) -> list[list]:
    path = DATA_DIR / f"{data_stem(symbol, tf)}.csv"
    with path.open(encoding="utf-8") as f:
        rows = list(csv.reader(f))[1:]
    rows = rows[-max_points:]
    return [[int(r[0]), *map(float, r[1:5])] for r in rows]
