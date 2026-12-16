"""SRK Pyne Trading - strategy catalog.

Reads every compiled PyneCore strategy in ``strategies/scripts`` and builds a
searchable index: title, TradingView id, verification grade, tags and the
editable inputs (parsed from the ``main()`` signature with ``ast``, so no
strategy code is executed to build the catalog).
"""
from __future__ import annotations

import ast
import json
import os
import re
from pathlib import Path

from .paths import STRATEGIES_DIR, CACHE_DIR

CATALOG_FILE = CACHE_DIR / "catalog_v2.json"
INCLUDE_CRYPTO = os.environ.get("SRK_PYNE_INCLUDE_CRYPTO") == "1"

# Crypto-only strategies are left out (SRK Pyne Trading is for the Indian market).
CRYPTO = re.compile(r"(bitcoin|\bbtc|btc\b|crypto|ethereum|\beth\b|altcoin|binance|bybit|bitmex|\bokx\b"
                    r"|3\s?commas|usdt|\bdoge|\bxrp\b|solana|coinrule|inwcoin|\bcoin\b|coinbase|satoshi"
                    r"|\bdefi\b|memecoin|\bperp\b|hash ribbons)", re.I)
MULTI_ASSET = re.compile(r"\bstocks?\b", re.I)   # e.g. "Crypto and Stocks" - kept


def is_crypto(title: str, sid: str) -> bool:
    text = f"{title} {sid.replace('_', ' ')}"
    return bool(CRYPTO.search(text)) and not MULTI_ASSET.search(title)
EDITABLE = {"int", "float", "bool", "string", "enum", "source"}

TAG_WORDS = {
    "ema": "EMA", "sma": "SMA", "rsi": "RSI", "macd": "MACD", "supertrend": "Supertrend",
    "vwap": "VWAP", "bollinger": "Bollinger", "bb": "Bollinger", "ichimoku": "Ichimoku",
    "stoch": "Stochastic", "atr": "ATR", "breakout": "Breakout", "orb": "Opening Range",
    "opening_range": "Opening Range", "scalp": "Scalping", "grid": "Grid", "dca": "DCA",
    "ict": "ICT / SMC", "smc": "ICT / SMC", "order_block": "ICT / SMC", "fvg": "ICT / SMC",
    "machine_learning": "Machine Learning", "ml": "Machine Learning", "lorentzian": "Machine Learning",
    "fibonacci": "Fibonacci", "pivot": "Pivots", "heikin": "Heikin Ashi", "renko": "Renko",
    "momentum": "Momentum", "mean_reversion": "Mean Reversion", "reversal": "Reversal",
    "trend": "Trend", "volume": "Volume", "adx": "ADX", "hull": "Hull MA", "hma": "Hull MA",
    "donchian": "Donchian", "keltner": "Keltner", "turtle": "Turtle", "squeeze": "Squeeze",
    "divergence": "Divergence", "parabolic": "Parabolic SAR", "sar": "Parabolic SAR",
    "candle": "Candlestick", "engulfing": "Candlestick", "harmonic": "Harmonic",
}


def _lit(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        if isinstance(node, ast.Attribute):
            return ast.unparse(node)
        return None


def _parse_input(name: str, call: ast.Call) -> dict | None:
    if not (isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name)
            and call.func.value.id == "input"):
        return None
    kind = call.func.attr
    args = [_lit(a) for a in call.args]
    kw = {k.arg: _lit(k.value) for k in call.keywords if k.arg}
    item = {
        "name": name,
        "type": kind,
        "default": kw.get("defval", args[0] if args else None),
        "title": kw.get("title", args[1] if len(args) > 1 else name),
        "group": kw.get("group"),
    }
    for key in ("options", "minval", "maxval", "step", "tooltip"):
        if kw.get(key) is not None:
            item[key] = list(kw[key]) if key == "options" else kw[key]
    if kind == "source" and isinstance(item["default"], str):
        item["options"] = ["open", "high", "low", "close", "hl2", "hlc3", "ohlc4", "hlcc4"]
    item["editable"] = kind in EDITABLE and not isinstance(item["default"], (dict, list))
    return item


def _parse_strategy(path: Path, grade: str) -> dict | None:
    src = path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return None
    consts = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            v = _lit(node.value)
            if isinstance(v, str):
                consts[node.targets[0].id] = v
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "main":
            title, settings = None, {}
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and ast.unparse(dec.func) == "script.strategy":
                    if dec.args:
                        title = _lit(dec.args[0])
                    for k in dec.keywords:
                        if k.arg in ("initial_capital", "default_qty_type", "default_qty_value",
                                     "commission_value", "commission_type", "pyramiding",
                                     "currency", "slippage"):
                            settings[k.arg] = _lit(k.value)
                    tnode = dec.args[0] if dec.args else next(
                        (k.value for k in dec.keywords if k.arg == "title"), None)
                    if isinstance(tnode, ast.Name):
                        title = consts.get(tnode.id)
                    elif tnode is not None:
                        title = _lit(tnode)
            if not isinstance(title, str) or not title:
                stem0 = re.sub(r"_[A-Za-z0-9]{8}$", "", path.stem.removeprefix("strategy_"))
                title = stem0.replace("_", " ").title()
            inputs = []
            pos = node.args.args
            defaults = node.args.defaults
            offset = len(pos) - len(defaults)
            for i, arg in enumerate(pos):
                if i >= offset and isinstance(defaults[i - offset], ast.Call):
                    parsed = _parse_input(arg.arg, defaults[i - offset])
                    if parsed:
                        inputs.append(parsed)
            stem = path.stem.removeprefix("strategy_")
            m = re.search(r"_([A-Za-z0-9]{8})$", stem)
            tv_id = m.group(1) if m else ""
            low = stem.lower()
            tags = sorted({v for k, v in TAG_WORDS.items()
                           if re.search(rf"(^|_){re.escape(k)}(_|$)", low)})
            return {
                "id": path.stem,
                "title": str(title),
                "tv_id": tv_id,
                "tv_url": f"https://www.tradingview.com/script/{tv_id}/" if tv_id else "",
                "grade": grade,
                "tags": tags,
                "needs_security": "request.security" in src,
                "settings": {k: v for k, v in settings.items() if v is not None},
                "inputs": inputs,
            }
    return None


def build_catalog(force: bool = False) -> list[dict]:
    scripts = STRATEGIES_DIR / "scripts"
    if not scripts.exists():
        return []
    if CATALOG_FILE.exists() and not force:
        if CATALOG_FILE.stat().st_mtime >= max(p.stat().st_mtime for p in scripts.glob("strategy_*.py")):
            return json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
    grades = {}
    for grade in ("bit-exact", "verified"):
        for pine in (STRATEGIES_DIR / "assets" / "strategy" / grade).glob("*.pine"):
            grades[pine.stem] = grade
    items = []
    for path in sorted(scripts.glob("strategy_*.py")):
        item = _parse_strategy(path, grades.get(path.stem.removeprefix("strategy_"), "verified"))
        if item and (INCLUDE_CRYPTO or not is_crypto(item["title"], item["id"])):
            items.append(item)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    CATALOG_FILE.write_text(json.dumps(items), encoding="utf-8")
    return items


_catalog: list[dict] | None = None


def catalog() -> list[dict]:
    global _catalog
    if _catalog is None:
        _catalog = build_catalog()
    return _catalog


def get(strategy_id: str) -> dict | None:
    return next((s for s in catalog() if s["id"] == strategy_id), None)
