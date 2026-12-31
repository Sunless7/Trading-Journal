# Trading Journal

A free trading journal that runs on your own computer. Built with Python and Flask.

![The dashboard with your account as a candle chart, your main numbers and today's rules](pictures/dashboard.png)

| Replay old futures prices | See what works and what costs you |
|---|---|
| ![The replay with MNQ and ES charts and an order panel](pictures/replay.png) | ![The reports page with results for each strategy](pictures/reports.png) |

The pictures show sample data, not real results.

- **Dashboard**: your account as a chart with one candle per trading day, a month calendar, a score from 0 to 100,
  streaks and weekdays, by week, month, year or in total, in dark or light mode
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
**Start Journal.bat** in File Explorer (in VS Code a double-click only shows the file as text). It installs Flask the
first time and opens the journal in your browser. Close its window to stop.

Or start it from a terminal:
1. Install Python 3.
2. Download this project (**Code → Download ZIP**) and unzip it.
3. Open a terminal in the project folder and install Flask:
   - Windows: `py -m pip install -r requirements.txt`
   - Mac/Linux: `python3 -m pip install -r requirements.txt`
4. Start it with `py app.py` (Mac/Linux: `python3 app.py`).
5. Open http://127.0.0.1:5000

Name your journal on the **Settings** page.

## Your data
Everything stays in the journal's own folder on your computer:

| File | What is in it |
|---|---|
| `trades.json` | your trades |
| `notes.json` | your daily notes |
| `rules.json` | your rules and what you ticked |
| `settings.json` | the name of your journal |
| `backtests.json` | your practice sessions |
| `deleted.json` | what you last cleared, so you can put it back |
| `screenshots` | your chart pictures |
| `prices` | the price files you added for backtesting |

- **Make backups.** Settings → **Download backup** gives you one file with everything except the prices. Keep it somewhere
  outside this folder. **Put back a backup** on the same page loads it again.
- **Deleting:** deleting one trade, or the ones you ticked, is for good. After **Delete all trades** or a reset you can put
  them back.
- **Getting a newer version:** download a backup and close the journal first. Then unzip the new version over the old
  folder. Your own files are not part of the download, so they stay.
- **If the journal says a file is damaged:** move that file to another folder, open Settings and put back your last
  backup.

## Backtesting
Prices are not part of this project. The **Backtest** page shows where to get free ones and reads the CSV files.
Times are New York time. Practice trades are kept apart from your real trades and don't change your stats.

Good to know:
- **Candles:** every candle ends up exactly like in your price file, but the moves inside a one-minute candle are made up.
- **Stops and targets:** if one candle reaches both, you get the stop. Real trades can get worse prices than this.
- **Contracts:** index futures change to a new contract in March, June, September and December. A dashed line shows where,
  and an open trade is closed just before it.
- **SMT lines** show up 3 candles later, once the high or low is clear. They are a reason to look closer, not a signal.
- **Go to:** the time in the calendar also sets the **Previous** and **Next** buttons above it. Pick 9:00 and they go to
  9:00 instead of the 9:30 open.
- **Drawings:** right-click the chart and pick **Remove all drawings** to clear them. Price alerts stay. Ctrl+Z brings
  the drawings back until you close or reload the page.

| Key | What it does |
|---|---|
| Space | play or pause |
| → and ← | next candle, back one candle |
| Delete | remove the selected drawing |
| Ctrl+Z | undo |
| Esc | stop drawing |
| Alt+R | reset the chart view |
| Alt+A | add an alert |

**Help** at the top of the replay explains the rest.

## Terminal version
`py trading_journal.py` asks for your trades in the terminal and uses the same `trades.json`. It first asks if you want to
reset your journal. Answering yes there deletes all your trades for good, so make a backup first.

## Keep it on your own computer
This is built for one person on their own computer. It has no logins, so do not put it online as it is.

## License
Free to use, change and share under the [MIT License](LICENSE).

## How it was built
I wrote the stats functions (`functions.py`) and the terminal version (`trading_journal.py`) with AI guidance. The web app was built mostly by AI (Claude).
