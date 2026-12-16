#!/data/data/com.termux/files/usr/bin/bash
# SRK Pyne Trading - install on an Android phone with Termux.
# Run in Termux:   curl -sL https://raw.githubusercontent.com/rajkumarsurgeon34-droid/SRK-Pyne-Trading/main/tools/termux_setup.sh | bash
set -e
echo "== SRK Pyne Trading: phone setup =="
pkg update -y
pkg install -y python git
APP="$HOME/SRK-Pyne-Trading"
if [ -d "$APP/.git" ]; then
  git -C "$APP" pull --ff-only
else
  git clone --depth 1 https://github.com/rajkumarsurgeon34-droid/SRK-Pyne-Trading.git "$APP"
fi
cd "$APP"
pip install -r requirements-termux.txt
python tools/setup_strategies.py
python -c "from srkpyne import catalog; print(len(catalog.build_catalog(force=True)), 'strategies ready')"

cat > "$PREFIX/bin/srk-pyne" <<'EOS'
#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/SRK-Pyne-Trading"
command -v termux-wake-lock >/dev/null && termux-wake-lock
echo "SRK Pyne Trading engine is running. Keep Termux open in the background."
echo "In the SRK Pyne Trading app, connect to:  127.0.0.1:8765   (PIN: leave empty)"
exec python -m srkpyne.server --host 127.0.0.1 --port 8765
EOS
chmod +x "$PREFIX/bin/srk-pyne"

cat > "$PREFIX/bin/srk-pyne-update" <<'EOS'
#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/SRK-Pyne-Trading" && git pull --ff-only && pip install -r requirements-termux.txt && python tools/setup_strategies.py
EOS
chmod +x "$PREFIX/bin/srk-pyne-update"

echo
echo "== Done! =="
echo "Start the engine any time by typing:   srk-pyne"
echo "Update later with:                      srk-pyne-update"
