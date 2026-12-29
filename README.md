# Trading Journal

A free trading journal that runs on your own computer. Built with Python and Flask.

- **Dashboard**: stat cards, a month calendar, a score from 0 to 100, your running P&L, streaks and weekdays, by week,
  month, year or in total, in dark or light mode
- **Trades**: log side, size, prices, risk, mistakes and notes, then search and edit them
- **Chart screenshots**: crop your screen with PrtSc, paste it into a trade with Ctrl+V, and see it in your trade list
- **Backtest**: a full-window replay of old NQ, MNQ, ES and MES prices with moving candles, drawing tools, market, limit
  and stop orders, stops and targets you can drag, and a second market next to it with SMT divergences marked.
  Right-click the chart for alerts, orders and settings, or practice on a funded-style account with a balance, a profit
  target and loss limits
- **Import**: load closed trades from TradingView's exports (one tab or all of them) or another broker's CSV file
- **Calendar**: every day's result, weekly totals, and a page per day with your own note
- **Reports**: compare strategies, symbols, weekdays, time of day, long and short, and mistakes

## Run it
1. Install Python 3.
2. Download this project (**Code → Download ZIP**) and unzip it.
3. Open a terminal in the project folder and install Flask:
   - Windows: `py -m pip install -r requirements.txt`
   - Mac/Linux: `python3 -m pip install -r requirements.txt`
4. Start it with `py app.py` (Mac/Linux: `python3 app.py`).
5. Open http://127.0.0.1:5000

Name your journal on the **Settings** page. Your trades are saved in `trades.json`, your daily notes in `notes.json`
and your chart pictures in the `screenshots` folder, all on your own computer. Copy those three somewhere safe to
back up your journal.

## Backtesting
Prices are not part of this project. The **Backtest** page shows where to get free ones and reads the CSV files.
They are saved in the `prices` folder and your practice trades in `backtests.json`, both only on your own computer.
Times are New York time.

There is also a terminal version: `py trading_journal.py`.

This is built for one person on their own computer. It has no logins, so do not put it online as it is.

## How it was built
I wrote the stats functions (`functions.py`) and the terminal version (`trading_journal.py`) with AI guidance. The web app was built mostly by AI (Claude).
