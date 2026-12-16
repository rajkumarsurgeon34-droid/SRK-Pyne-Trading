# SRK Pyne Trading: NSE Strategy Lab

**SRK Pyne Trading** backtests **449 TradingView community strategies** on the **Indian market**: Nifty, Bank Nifty, Sensex, FinNifty, Midcap Select and about 100 F&O stocks. You don't need a TradingView account. Everything runs on your own laptop.

The app is part of the SRK family by Dr. M. Rajkumar. It is built on [theonetrade/pynecore-strategies](https://github.com/theonetrade/pynecore-strategies) (MIT) and [PyneCore](https://pynecore.org).

> Backtests are for research only. They are not trading advice, and past results don't predict future returns.

## What it does

| Tab | What you can do |
|---|---|
| **Strategies** | Search all 449 strategies by name or type (Supertrend, EMA, RSI, ICT/SMC, Machine Learning…). Each one is labelled *bit-exact* or *verified* against TradingView. |
| **Backtest** | Choose a symbol and timeframe (5m, 15m, 1h, 1D, 1W), your capital in ₹, the position size and brokerage %, then change any strategy input. The result shows net profit, win rate, profit factor, max drawdown, buy & hold, long/short P&L, Sharpe and Sortino, a price chart with trade markers, an equity curve and a full trade list in IST. |
| **Scanner** | Runs every single-timeframe strategy on one symbol and ranks them by return ÷ drawdown, net %, profit factor, win rate or lowest drawdown. Tap any row to open that strategy's full backtest. |
| **Market data** | Downloads free NSE candles from Yahoo Finance: up to 20 years of daily and weekly bars, 2 years of hourly bars, or 60 days of 5 and 15 minute bars. You can also upload your own CSV (Angel One, HDFC Securities, a TradingView export). |
| **📁 Lists** | Named lists of your best strategies. Save any strategy with 💾 (with its backtest numbers), or let the scanner save its best results for you. Suspicious results are never saved. Pick which list the Signals tab watches. |
| **🔔 Signals** | Runs your ⭐ strategies on the latest *closed* candle and shows what each would do now: BUY/SELL (enters at the next candle's open), HOLDING with entry, open P&L, stop-loss and targets, EXIT, or NO POSITION. It can auto-check every 5 minutes during market hours. |
| **History** | Lists every backtest you've run so you can reopen it. |

Every candle uses the NSE session (Mon–Fri 09:15–15:30 IST) and is priced in INR.

## Platforms

| Platform | How it works |
|---|---|
| **Windows 11** | `SRK-Pyne-Trading-Setup.exe` installs the full app. The engine and all 449 strategies run on the laptop, in the app's own window. |
| **Android** | `SRK-Pyne-Trading.apk` connects to the engine on your laptop over the same Wi-Fi, so the phone gets the whole dashboard. |
| **Web dashboard** | Open `http://<laptop-ip>:8765` in any browser on your Wi-Fi, or run the Docker image on a cloud server. |

The strategies are Python programs, so a phone can't run them on its own. The phone app is a remote control for the engine running on your laptop or on a server.

### Connecting the phone
1. Open SRK Pyne Trading on the laptop and go to **Market data → Connect your phone**.
2. In the phone app, type the address shown there (for example `192.168.1.20:8765`) and the 6-digit PIN.
3. If Windows asks about the firewall, allow the app on **private networks**.

To use the app on this computer only, open it from the **SRK Pyne Trading (this PC only, no phone)** shortcut.

## Building with GitHub Actions
Push this folder to a GitHub repo named `SRK-Pyne`. Two workflows then run:

* **Windows app** produces `SRK-Pyne-Trading-Setup.exe` and a portable zip (under Actions → artifacts).
* **Android APK** produces `SRK-Pyne-Trading.apk`.

If you push a tag such as `v1.0.0`, both files are also attached to a GitHub Release.

To sign the APK with your own key, add these repository secrets: `SRK_KEYSTORE_BASE64`, `SRK_KEYSTORE_PASSWORD`, `SRK_KEY_ALIAS`, `SRK_KEY_PASSWORD`. Without them, the APK is signed with the debug key, which still installs fine on your own phone.

## Running from source
```bash
pip install -r requirements.txt
python tools/setup_strategies.py      # downloads the 449 strategies into ./strategies
python -m srkpyne.server --lan        # prints the phone address + PIN
```
On Windows you can double-click `run_server.bat` instead.

## Phone only, no laptop: Termux
1. Install **Termux** from F-Droid (the Play Store version is outdated).
2. Open Termux and paste this command once (it takes about 5–10 minutes):
   `curl -sL https://raw.githubusercontent.com/rajkumarsurgeon34-droid/SRK-Pyne-Trading/main/tools/termux_setup.sh | bash`
3. To start the engine, type `srk-pyne` in Termux and leave Termux running in the background.
4. Open the SRK Pyne Trading app and connect to `127.0.0.1:8765`, leaving the PIN empty.

To update later, type `srk-pyne-update` in Termux.

## Phone only, anywhere: free Hugging Face Space
1. Sign up free at huggingface.co → **New Space** → name `srk-pyne-trading`, SDK **Docker**, template **Blank**, hardware **CPU basic (free)**, visibility **Private**.
2. In the Space, go to **Files → Add file → Create new file**, name it `Dockerfile`, paste the contents of [`hf-space/Dockerfile`](hf-space/Dockerfile) and commit.
3. Under **Settings → Variables and secrets → New secret**, set name `SRK_PYNE_PIN` and value your own 6-digit PIN.
4. Wait about 5 minutes for the build. The app address is `https://<your-username>-srk-pyne-trading.hf.space`.
5. In the phone app, enter that address and your PIN. It works on mobile data anywhere.

Notes: a free Space sleeps after about 2 days without use and takes about a minute to wake. Downloaded candles and history reset when it restarts. To update to the newest SRK Pyne Trading, use **Settings → Factory rebuild**.

## Cloud server (optional)
`docker build -t srk-pyne . && docker run -p 8765:8765 -e SRK_PYNE_PIN=123456 srk-pyne`
**Always set `SRK_PYNE_PIN`** when the server is on the internet.

## Notes
* Position size defaults to **100% of equity**, because many TradingView strategies use small default sizes that buy 0 units of a ₹24,000 index. Index backtests allow fractional units. Stocks use whole shares.
* About 97 strategies need data from other timeframes (`request.security`). The scanner skips them. A few others use TradingView-only data such as earnings, and those report an error.
* Brokerage is a percentage per side. For F&O you can choose a fixed quantity and set it to the lot size (for example 75 for Nifty).

## Credits
* Strategies: [theonetrade/pynecore-strategies](https://github.com/theonetrade/pynecore-strategies), MIT. The original Pine sources belong to their TradingView authors.
* Engine: [PyneCore](https://pynecore.org) by PyneSys.
* Market data: Yahoo Finance through `yfinance`.

### Crypto strategies
SRK Pyne Trading is for the Indian market, so 30 crypto-only strategies (Bitcoin, BTC/ETH/USDT, 3Commas and Coinrule bots) are hidden. To bring them back, set the environment variable `SRK_PYNE_INCLUDE_CRYPTO=1`.
