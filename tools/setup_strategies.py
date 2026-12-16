"""Download the strategy library (theonetrade/pynecore-strategies, MIT) into ./strategies."""
import shutil, subprocess, sys
from pathlib import Path

REPO = "https://github.com/theonetrade/pynecore-strategies.git"
dest = Path(__file__).resolve().parent.parent / "strategies"
if (dest / "scripts").exists():
    print("Updating", dest)
    subprocess.run(["git", "-C", str(dest), "pull", "--ff-only"], check=False)
else:
    shutil.rmtree(dest, ignore_errors=True)
    subprocess.run(["git", "clone", "--depth", "1", REPO, str(dest)], check=True)
shutil.rmtree(dest / ".git", ignore_errors=True) if "--no-git" in sys.argv else None
print("Strategies:", len(list((dest / "scripts").glob("strategy_*.py"))))
