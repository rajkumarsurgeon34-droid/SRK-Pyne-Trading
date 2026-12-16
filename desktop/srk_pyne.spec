# PyInstaller spec for SRK Pyne Trading (Windows 11 / Linux).  Build:  pyinstaller desktop/srk_pyne.spec
# Expects the strategy library cloned to ./strategies  (python tools/setup_strategies.py)
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent
datas, binaries, hidden = [], [], []
for pkg in ("pynecore", "yfinance", "uvicorn", "webview"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hidden += h
    except Exception:
        pass
hidden += collect_submodules("srkpyne") + ["multipart", "python_multipart"]

# PyneCore transforms Python source at import time, so ship its .py files too
import pynecore
pyne_dir = Path(pynecore.__file__).parent
for f in pyne_dir.rglob("*.py"):
    datas.append((str(f), str(Path("pynecore") / f.parent.relative_to(pyne_dir))))

datas += [(str(ROOT / "srkpyne" / "web"), "srkpyne/web")]
strat = ROOT / "strategies"
for sub in ("scripts", "assets/strategy", "assets/lib"):
    if (strat / sub).exists():
        datas.append((str(strat / sub), f"strategies/{sub}"))
for f in ("LICENSE", "README.md", ".pyne"):
    if (strat / f).exists():
        datas.append((str(strat / f), "strategies"))

a = Analysis([str(ROOT / "desktop" / "srk_pyne_app.py")], pathex=[str(ROOT)], binaries=binaries,
             datas=datas, hiddenimports=hidden, excludes=["tkinter", "matplotlib", "PyQt5", "PyQt6"],
             noarchive=False)
pyz = PYZ(a.pure)
icon = str(ROOT / "desktop" / "icon.ico") if (ROOT / "desktop" / "icon.ico").exists() else None
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SRK Pyne Trading", console=False, icon=icon)
coll = COLLECT(exe, a.binaries, a.datas, name="SRK Pyne Trading")
