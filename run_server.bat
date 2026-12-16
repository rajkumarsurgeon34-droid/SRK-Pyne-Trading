@echo off
REM Run SRK Pyne Trading from source on Windows (needs Python 3.11+). Phones on the same Wi-Fi can connect.
python -m pip install -r requirements.txt
if not exist strategies\scripts python tools\setup_strategies.py
python -m srkpyne.server --lan
pause
