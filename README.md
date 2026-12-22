# Trading Journal

A small trading journal that runs on your own computer: dashboard, trade log, calendar and P&L chart. Built with Python and Flask.

## Run it
1. Install Python 3.
2. Download this project (**Code → Download ZIP**) and unzip it.
3. Open a terminal in the project folder and install Flask:
   - Windows: `py -m pip install -r requirements.txt`
   - Mac/Linux: `python3 -m pip install -r requirements.txt`
4. Start it with `py app.py` (Mac/Linux: `python3 app.py`).
5. Open http://127.0.0.1:5000

Name your journal on the **Settings** page. Your trades are saved in `trades.json` on your own computer.

There is also a terminal version: `py trading_journal.py`.

This is built for one person on their own computer. It has no logins, so do not put it online as it is.

## How it was built
I wrote the stats functions (`functions.py`) and the terminal version (`trading_journal.py`) with AI guidance. The web app was built mostly by AI (Claude).
