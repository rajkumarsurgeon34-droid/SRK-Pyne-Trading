"""SRK Pyne Trading - Windows 11 desktop app.

Starts the SRK Pyne Trading engine and opens the dashboard in its own window.
Phones on the same Wi-Fi can connect with the address + PIN shown in the
"Market data" tab (Connect your phone).
"""
import multiprocessing
import os
import secrets
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def free_port(preferred: int = 8765) -> int:
    for port in (preferred, 0):
        with socket.socket() as s:
            if os.name != "nt":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", port))
                return s.getsockname()[1]
            except OSError:
                continue
    return preferred


def load_pin(home) -> str:
    f = home / "phone_pin.txt"
    if f.exists() and f.read_text().strip():
        return f.read_text().strip()
    pin = f"{secrets.randbelow(10**6):06d}"
    f.write_text(pin)
    return pin


def main():
    multiprocessing.freeze_support()
    if len(sys.argv) > 1 and sys.argv[1].startswith("--multiprocessing"):
        return
    from srkpyne.paths import HOME
    from srkpyne import server

    allow_phone = "--no-phone" not in sys.argv
    port = free_port(8765)
    pin = load_pin(HOME) if allow_phone else ""
    os.environ["SRK_PYNE_LAN"] = "1" if allow_phone else "0"
    os.environ["SRK_PYNE_PORT"] = str(port)
    host = "0.0.0.0" if allow_phone else "127.0.0.1"
    threading.Thread(target=server.serve, args=(host, port, pin), daemon=True).start()

    url = f"http://127.0.0.1:{port}/"
    print("SRK Pyne Trading running at", url, flush=True)
    for _ in range(100):
        try:
            urllib.request.urlopen(url + "api/ping", timeout=1)
            break
        except Exception:
            time.sleep(0.2)

    if "--browser" in sys.argv:
        import webbrowser
        webbrowser.open(url)
        threading.Event().wait()
        return
    try:
        import webview
        webview.create_window("SRK Pyne Trading - Strategy Lab", url, width=1360, height=900, min_size=(900, 620))
        webview.start()
    except Exception:
        import webbrowser
        webbrowser.open(url)
        threading.Event().wait()


if __name__ == "__main__":
    main()
