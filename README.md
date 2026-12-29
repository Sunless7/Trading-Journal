# Trading Journal

A free trading journal that runs on your own computer. Built with Python and Flask.

- **Dashboard**: stat cards, a month calendar, a score from 0 to 100, your running P&L, streaks and weekdays, by week,
  month, year or in total, in dark or light mode
- **Trades**: log side, size, prices, risk, mistakes and notes. For futures the P&L is worked out from your prices.
  Filter the list, or tick a few trades and change them together
- **Rules**: your own daily checklist and limits, with streaks and whether keeping your rules pays off
- **Chart screenshots**: crop your screen with PrtSc, paste it into a trade with Ctrl+V, and see it in your trade list
- **Backtest**: a full-window replay of old NQ, MNQ, ES and MES prices with moving candles, drawing tools, market, limit
  and stop orders, stops and targets you can drag, and a second market next to it with SMT divergences marked.
  Right-click the chart for alerts, orders and settings, or practice on a funded-style account with a balance, a profit
  target and loss limits
- **Import**: load closed trades from TradingView's exports (one tab or all of them) or another broker's CSV file
- **Calendar**: every day's result, weekly totals, and a page per day with your own note
- **Reports**: what costs you and what works in plain words, by strategy, symbol, weekday, time of day, long and short,
  mistake, trade of the day and month
- **Backup**: one file with everything in your journal, and a button to put it back

## Run it
On Windows: install Python 3 from python.org, download this project (**Code → Download ZIP**), unzip it and double-click
**Start Journal.bat**. It installs Flask the first time and opens the journal in your browser. Close its window to stop.

Or start it from a terminal:
1. Install Python 3.
2. Download this project (**Code → Download ZIP**) and unzip it.
3. Open a terminal in the project folder and install Flask:
   - Windows: `py -m pip install -r requirements.txt`
   - Mac/Linux: `python3 -m pip install -r requirements.txt`
4. Start it with `py app.py` (Mac/Linux: `python3 app.py`).
5. Open http://127.0.0.1:5000

Name your journal on the **Settings** page. Your trades are saved in `trades.json`, your daily notes in `notes.json`,
your rules in `rules.json` and your chart pictures in the `screenshots` folder, all on your own computer. Use
**Download backup** on the Settings page to keep a copy somewhere safe.

## Backtesting
Prices are not part of this project. The **Backtest** page shows where to get free ones and reads the CSV files.
They are saved in the `prices` folder and your practice trades in `backtests.json`, both only on your own computer.
Times are New York time.

There is also a terminal version: `py trading_journal.py`.

This is built for one person on their own computer. It has no logins, so do not put it online as it is.

## How it was built
I wrote the stats functions (`functions.py`) and the terminal version (`trading_journal.py`) with AI guidance. The web app was built mostly by AI (Claude).
