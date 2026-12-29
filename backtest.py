# Backtesting: old futures prices, and the practice trades you take on them.
# Practice trades are saved in backtests.json, so they never mix with your real trades.
import csv
import io
import json
import math
import os
import random
import re
import shutil
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from itertools import chain, islice
from threading import Lock

from journal_data import FOLDER, new_id, parse_date, write_json
from stats import get_stats

PRICES_FOLDER = FOLDER / "prices"
SESSIONS_FILE = FOLDER / "backtests.json"
BIGGEST_PRICES = 200 * 1024 * 1024  # 200 MB, enough for 3 years of 1-minute prices for a few markets

# "prices" is the market whose prices a contract uses: a micro follows the same prices as the big one.
# "point" is how many dollars one point is worth, "tick" is the smallest price step,
# "stop" is only the distance the order box starts with
CONTRACTS = {
    "MNQ": {"name": "Micro Nasdaq-100", "prices": "NQ", "point": 2, "tick": 0.25, "stop": 20},
    "NQ": {"name": "E-mini Nasdaq-100", "prices": "NQ", "point": 20, "tick": 0.25, "stop": 20},
    "MES": {"name": "Micro S&P 500", "prices": "ES", "point": 5, "tick": 0.25, "stop": 5},
    "ES": {"name": "E-mini S&P 500", "prices": "ES", "point": 50, "tick": 0.25, "stop": 5},
    "MYM": {"name": "Micro Dow", "prices": "YM", "point": 0.5, "tick": 1, "stop": 50},
    "YM": {"name": "E-mini Dow", "prices": "YM", "point": 5, "tick": 1, "stop": 50},
    "M2K": {"name": "Micro Russell 2000", "prices": "RTY", "point": 5, "tick": 0.1, "stop": 5},
    "RTY": {"name": "E-mini Russell 2000", "prices": "RTY", "point": 50, "tick": 0.1, "stop": 5},
}
MARKETS = {"NQ": "Nasdaq-100", "ES": "S&P 500", "YM": "Dow", "RTY": "Russell 2000"}
SECOND_CHART = {"NQ": "ES", "ES": "NQ", "YM": "ES", "RTY": "ES"}  # What people compare each market with

# Practice accounts. An empty rule (None) is off.
# target: the profit you need. loss: how much you may lose in total. trail: "day" moves that limit up with your
# balance at the end of each day until it reaches your starting balance, "fixed" never moves it.
# daily: how much you may lose in one day. minis: the most big contracts at once (10 micros count as 1).
# best_day: the most your best day may be, in percent of your profit. min_days: the least days with trades.
# flat: close everything at 16:10 New York time.
# 50K to 150K are Topstep's rules: https://help.topstep.com/en/articles/8284197-what-is-the-trading-combine
# 25K comes from Tradeify's blog: https://tradeify.co/post/best-futures-prop-firm-accounts-for-small-account-traders
# Both were read in December 2026. Firms change their rules often
NO_RULES = {"target": None, "loss": None, "trail": "day", "daily": None, "minis": None, "best_day": None,
            "min_days": None, "flat": False}
ACCOUNTS = {
    "25k": {"name": "25K funded test", **NO_RULES, "balance": 25000, "target": 1500, "loss": 1000, "daily": 600,
            "minis": 1, "flat": True},
    "50k": {"name": "50K funded test", "balance": 50000, "target": 3000, "loss": 2000, "trail": "day", "daily": 1000,
            "minis": 5, "best_day": 55, "min_days": 2, "flat": True},
    "100k": {"name": "100K funded test", "balance": 100000, "target": 6000, "loss": 3000, "trail": "day", "daily": 2000,
             "minis": 10, "best_day": 55, "min_days": 2, "flat": True},
    "150k": {"name": "150K funded test", "balance": 150000, "target": 9000, "loss": 4500, "trail": "day", "daily": 3000,
             "minis": 15, "best_day": 55, "min_days": 2, "flat": True},
    "plain": {"name": "$25,000 without rules", **NO_RULES, "balance": 25000},
}

SIZES = (1, 2, 3, 5, 10, 15, 30, 60)  # Candle sizes in minutes that work
DAY = 24 * 60 * 60
EPOCH = datetime(1970, 1, 1)
STARTS = {"new_york": 9 * 60 + 30, "london": 3 * 60, "day": 18 * 60}  # Minutes after midnight in New York


class PriceProblem(Exception):  # A problem with a price file, in words you can show on the page
    pass


# ---------- Contract months ----------
# Index futures have four contracts a year. Traders move to the next one on the Monday
# before the third Friday of March, June, September and December.

MONTH_CODES = {3: "H", 6: "M", 9: "U", 12: "Z"}


def roll_day(year, month):  # The Monday before the third Friday
    first = date(year, month, 1)
    third_friday = first + timedelta(days=(4 - first.weekday()) % 7 + 14)
    return third_friday - timedelta(days=4)


def quarter_after(year, month):
    return (year, month + 3) if month < 12 else (year + 1, 3)


def contract_month(day, change_day=roll_day):  # The (year, month) of the contract people trade on this day
    year, month = day.year, (day.month + 2) // 3 * 3
    if day >= change_day(year, month):
        return quarter_after(year, month)
    return year, month


def contract_label(year, month):  # (2027, 3) -> "H27, March 2027"
    return f"{MONTH_CODES[month]}{year % 100:02}, {date(year, month, 1):%B %Y}"


# ---------- Reading price files ----------
# Every time is New York time, saved as the number of seconds since 1970 as if New York were UTC.

def new_york_time(moment):  # Turns a UTC time into New York time, with summer time from March to November
    def sunday(month, number):  # The first or second Sunday of a month
        first = datetime(moment.year, month, 1)
        return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (number - 1))

    summer = sunday(3, 2) + timedelta(hours=7) <= moment < sunday(11, 1) + timedelta(hours=6)
    return moment - timedelta(hours=4 if summer else 5)


def read_time(text):  # Returns seconds, or None if it is not a time
    text = text.strip()
    try:
        if text.isdecimal() and len(text) in (10, 13):  # TradingView's own format: seconds since 1970, in UTC
            moment = new_york_time(EPOCH + timedelta(seconds=int(text[:10])))
        else:
            moment = datetime.fromisoformat(text)
            if moment.tzinfo:
                moment = new_york_time(moment.astimezone(timezone.utc).replace(tzinfo=None))
    except (ValueError, OverflowError):
        return None
    return int((moment - EPOCH).total_seconds()) // 60 * 60


def trading_day(seconds):  # A futures day starts at 18:00 the evening before
    return (EPOCH + timedelta(seconds=seconds + 6 * 60 * 60)).date()


TIME_NAMES = ("datetime_et", "time_et", "datetime", "date_time", "timestamp", "date", "time")


def find_columns(row):  # Where the time, open, high, low, close and volume are. None if this isn't a row of names
    names = [cell.strip().strip("<>").lower() for cell in row]
    if not {"open", "high", "low", "close"} <= set(names):
        return None
    times = [names.index(name) for name in TIME_NAMES if name in names]
    if not times:
        return None
    if "date" in names and "time" in names and not set(TIME_NAMES[:5]) & set(names):
        times = [names.index("date"), names.index("time")]
    else:
        times = times[:1]
    return times, [names.index(name) for name in ("open", "high", "low", "close")], \
        names.index("volume") if "volume" in names else None


def read_bars(lines, problems):  # Gives [time, open, high, low, close, volume] for each line of a price file
    first = next(lines, "")
    separator = max(",;\t", key=first.count)
    row = next(csv.reader([first], delimiter=separator), [])
    columns = find_columns(row)
    if columns is None:
        if len(row) < 5 or read_time(row[0]) is None:
            raise PriceProblem("it needs columns for time, open, high, low and close.")
        columns = [0], [1, 2, 3, 4], 5 if len(row) > 5 else None  # No names on top, so use the usual order
        lines = chain([first], lines)
    times, prices, volume = columns

    for row in csv.reader(lines, delimiter=separator):
        try:
            when = read_time(" ".join(row[column].strip() for column in times))
            start, high, low, end = (float(row[column]) for column in prices)
            amount = float(row[volume] or 0) if volume is not None else 0
        except (ValueError, IndexError):
            problems.append(1)
            continue
        good = when is not None and all(map(math.isfinite, (start, high, low, end, amount)))
        if good and high >= max(start, end) and 0 < low <= min(start, end):
            yield [when, start, high, low, end, int(amount)]
        else:
            problems.append(1)


def candle_size(bars):  # The most common number of minutes between two candles
    gaps = Counter((after[0] - before[0]) // 60 for before, after in zip(bars, bars[1:]) if after[0] > before[0])
    return gaps.most_common(1)[0][0] if gaps else None


def folder_of(market, size):
    return PRICES_FOLDER / f"{market}_{size}m"


def save_day(market, size, day, bars):  # Adds candles to one day. A candle you already have is replaced
    folder = folder_of(market, size)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{day}.json"
    together = {bar[0]: bar for bar in (read_day(path) if path.exists() else [])}
    together.update((bar[0], bar) for bar in bars)
    temp_file = path.with_suffix(".tmp")
    temp_file.write_text(json.dumps([together[when] for when in sorted(together)], separators=(",", ":")), "utf-8")
    os.replace(temp_file, path)


def read_day(path):
    return json.loads(path.read_text("utf-8"))


def contract_in_name(name):  # "CME_MINI_MNQ1!, 5.csv" -> "MNQ"
    match = re.search(r"(?<![A-Z])(" + "|".join(CONTRACTS) + r")(?![A-Z])", name.upper())
    return match[1] if match else None


def read_price_file(name, stream, picked=None):  # Saves one CSV file and says what was in it
    contract = picked or contract_in_name(name)
    if contract is None:
        raise PriceProblem("I can't tell which market it is. Pick the market and add the file again.")
    market = CONTRACTS[contract]["prices"]
    problems = []
    try:
        bars = read_bars(iter(io.TextIOWrapper(stream, "utf-8-sig", newline="")), problems)
        start = list(islice(bars, 3000))
        size = candle_size(start)
        if size is None:
            raise PriceProblem("there are no prices in it.")
        if size not in SIZES:
            raise PriceProblem("its candles are too big. Get 1-minute prices, or anything up to 60 minutes.")

        # Save day by day, so even a file with years of prices doesn't fill up the memory
        count, days, today, waiting = 0, set(), None, []
        for bar in chain(start, bars):
            day = trading_day(bar[0])
            if day != today and waiting:
                save_day(market, size, today, waiting)
                waiting = []
            today = day
            days.add(day)
            waiting.append(bar)
            count += 1
        save_day(market, size, today, waiting)
    except (UnicodeDecodeError, csv.Error):
        raise PriceProblem("it isn't a CSV file.")
    return {"name": name, "market": market, "size": size, "count": count, "skipped": len(problems),
            "first": min(days), "last": max(days)}


def read_price_uploads(uploads, picked=None):  # Takes (name, stream) pairs. Returns what was saved and what went wrong
    saved, errors = [], []

    def read(name, stream):
        try:
            saved.append(read_price_file(name, stream, picked))
        except PriceProblem as problem:
            errors.append(f"{name}: {problem}")

    for name, stream in uploads:
        start = stream.read(2)
        stream.seek(0)
        if start != b"PK":
            read(name, stream)
            continue
        try:
            with zipfile.ZipFile(stream) as folder:
                inside = [item for item in folder.infolist() if item.filename.lower().endswith(".csv")
                          and not re.search(r"1day|daily", item.filename.lower())]  # Whole days are too big to replay
                if not inside or len(inside) > 50 or sum(item.file_size for item in inside) > 3 * BIGGEST_PRICES:
                    errors.append(f"{name}: there are no price files in it, or they are too big.")
                    continue
                for item in inside:
                    with folder.open(item) as file:
                        read(item.filename.split("/")[-1], file)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError):
            errors.append(f"{name}: it can't be opened. Unzip it yourself and choose the CSV files in it.")
    return saved, errors


# ---------- Using the prices you have ----------

def price_days(market, size):  # Every day you have prices for, oldest first
    folder = folder_of(market, size)
    return sorted(path.stem for path in folder.glob("????-??-??.json")) if folder.is_dir() else []


def list_prices():  # For the table on the Backtest page
    rows = []
    for market in MARKETS:
        for size in SIZES:
            days = price_days(market, size)
            if days:
                rows.append({"market": market, "size": size, "first": days[0], "last": days[-1], "days": len(days)})
    return rows


def smallest_size(market, day=""):  # The most detailed prices that reach this day, or None
    for size in SIZES:
        days = price_days(market, size)
        if days and days[-1] >= day:
            return size
    return None


def delete_prices(market, size):
    folder = folder_of(market, size)
    if folder.is_dir():
        shutil.rmtree(folder)


def change_day(market, size, year, month):
    # The day these prices move to the next contract. Files don't all switch on the same day, so look for
    # the jump up between two days around the usual Monday. Without a clear jump, use that Monday
    monday = roll_day(year, month)
    days = [day for day in price_days(market, size)
            if (monday - timedelta(days=5)).isoformat() <= day <= (monday + timedelta(days=5)).isoformat()]
    best, best_jump = monday, 0.004
    folder = folder_of(market, size)
    for before, after in zip(days, days[1:]):
        last, first = read_day(folder / f"{before}.json")[-1][4], read_day(folder / f"{after}.json")[0][1]
        if first / last - 1 > best_jump:
            best, best_jump = parse_date(after), first / last - 1
    return best


def load_prices(market, size, until=None, after=None, before=None, count=5):
    # Some days of candles: the last ones up to "until", the next ones after "after", or older ones before "before"
    days = price_days(market, size)
    if after:
        chosen = [day for day in days if day > after][:count]
    elif before:
        chosen = [day for day in days if day < before][-count:]
    else:
        chosen = [day for day in days if day <= until][-count:]

    known = {}

    def when_it_changes(year, month):
        if (year, month) not in known:
            known[year, month] = change_day(market, size, year, month)
        return known[year, month]

    bars, contracts = [], []
    for day in chosen:
        today = read_day(folder_of(market, size) / f"{day}.json")
        label = contract_label(*contract_month(parse_date(day), when_it_changes))
        contracts.append([today[0][0], label])
        bars += today
    first, last = (chosen[0], chosen[-1]) if chosen else (None, None)
    return {"bars": bars, "contracts": contracts, "first": first, "last": last,
            "older": bool(chosen) and days[0] < first,  # Are there days before and after these?
            "more": days[-1] > last if chosen else bool(days) and bool(until) and days[-1] > until}


# ---------- Practice sessions ----------

lock = Lock()  # Saving happens often while you replay, so only one change at a time


def load_sessions():
    try:
        with open(SESSIONS_FILE, "r", encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        return []


def find_session(session_id, sessions=None):
    return next((s for s in (load_sessions() if sessions is None else sessions) if s["id"] == session_id), None)


def change_session(session_id, change):  # Reads, changes and saves one session. Returns it, or None if it is gone
    with lock:
        sessions = load_sessions()
        session = find_session(session_id, sessions)
        if session:
            change(session)
            write_json(SESSIONS_FILE, sessions)
        return session


def new_session(name, contract, day, start, fees, account=None):  # "day" can be a date or None for a random day
    market = CONTRACTS[contract]["prices"]
    size = smallest_size(market, day.isoformat() if day else "")
    if size is None:
        raise PriceProblem(f"You don't have {market} prices for that day. Add them first, or pick an earlier day.")
    days = price_days(market, size)
    if day is None:  # Leave some days before it to look back at, and some after it to trade
        day = random.choice(days[5:-1] or days)
    else:
        day = next(d for d in days if d >= day.isoformat())

    # Stop just before the opening you picked, so the first new candle is the opening one
    bars = read_day(folder_of(market, size) / f"{day}.json")
    opening = (STARTS[start] - 18 * 60) % (24 * 60) * 60  # Seconds after the futures day starts at 18:00
    day_start = int((datetime.fromisoformat(day) - EPOCH).total_seconds()) - 6 * 60 * 60
    before = [bar[0] for bar in bars if bar[0] < day_start + opening]
    session = {"id": new_id(), "name": name or f"{contract} from {day}", "contract": contract, "size": size,
               "fees": fees, "started": datetime.now().isoformat(sep=" ", timespec="minutes"),
               "now": before[-1] if before else bars[0][0], "part": None, "position": None, "order": None,
               "trades": [], "drawings": [], "account": account, "account_from": 0, "status": ""}
    with lock:
        write_json(SESSIONS_FILE, load_sessions() + [session])
    return session


def add_sessions(sessions):  # Practice sessions from a backup
    if sessions:
        with lock:
            write_json(SESSIONS_FILE, load_sessions() + sessions)


def delete_session(session_id):
    with lock:
        write_json(SESSIONS_FILE, [s for s in load_sessions() if s["id"] != session_id])


REASONS = ("Stop", "Target", "Closed", "Contract change", "Loss limit", "Daily limit", "End of day")


def number(value, empty_ok=False):  # Only real numbers get saved
    if value is None and empty_ok:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError
    return value


def clean_position(sent):
    if sent["side"] not in ("Long", "Short") or number(sent["size"]) != int(sent["size"]) or not 1 <= sent["size"] <= 1000:
        raise ValueError
    return {"side": sent["side"], "size": int(sent["size"]), "entry": number(sent["entry"]),
            "opened": int(number(sent["opened"])), "stop": number(sent.get("stop"), True),
            "target": number(sent.get("target"), True), "first_stop": number(sent.get("first_stop"), True)}


def clean_order(sent):  # A limit or stop order that is still waiting for its price
    if sent["side"] not in ("Long", "Short") or sent["kind"] not in ("Limit", "Stop") or sent["size"] not in range(1, 1001):
        raise ValueError
    return {"side": sent["side"], "kind": sent["kind"], "size": int(sent["size"]), "price": number(sent["price"]),
            "stop": number(sent.get("stop"), True), "target": number(sent.get("target"), True)}


def clean_part(sent):  # How far the candle that is still moving has come
    if sent["way"] not in ("high", "low") or sent["at"] not in range(0, 100):
        raise ValueError
    return {"way": sent["way"], "at": int(sent["at"])}


# How many points each kind of drawing has: at least, at most
DRAWINGS = {"line": (2, 2), "ray": (1, 1), "level": (1, 1), "upright": (1, 1), "box": (2, 2), "fib": (2, 2),
            "long": (3, 3), "short": (3, 3), "brush": (2, 2000), "text": (1, 1), "alert": (1, 1)}


def clean_drawing(sent):
    least, most = DRAWINGS[sent["type"]]
    points = [[number(when), number(price)] for when, price in sent["points"]]
    if not least <= len(points) <= most or sent["on"] not in MARKETS or not re.fullmatch(r"#[0-9a-f]{6}", sent["color"]):
        raise ValueError
    drawing = {"type": sent["type"], "on": sent["on"], "color": sent["color"], "points": points}
    if sent["type"] == "text":
        drawing["text"] = str(sent["text"])[:200]
    return drawing


def save_drawings(session_id, sent):
    drawings = [clean_drawing(drawing) for drawing in sent[:1000]]
    return change_session(session_id, lambda session: session.update(drawings=drawings))


def clean_account(sent):  # The rules of a practice account, or None for no account
    if sent is None:
        return None

    def rule(name, most, whole=False):  # Empty, or a number above 0
        value = number(sent.get(name), True)
        if value is not None and (not 0 < value <= most or whole and value != int(value)):
            raise ValueError
        return value

    balance = rule("balance", 100_000_000)
    if balance is None or sent.get("trail") not in ("day", "fixed"):
        raise ValueError
    return {"balance": balance, "target": rule("target", 100_000_000), "loss": rule("loss", balance), "trail": sent["trail"],
            "daily": rule("daily", balance), "minis": rule("minis", 1000, True), "best_day": rule("best_day", 100),
            "min_days": rule("min_days", 100, True), "flat": bool(sent.get("flat"))}


def start_account(session_id, sent):  # A fresh account. Older trades stay in the list, but don't count for it
    account = clean_account(sent)
    return change_session(session_id, lambda session: session.update(
        account=account, account_from=len(session["trades"]), status=""))


def account_balance(session):  # What is in the practice account now, or None without an account
    if not session.get("account"):
        return None
    return session["account"]["balance"] + sum(trade["pnl"] for trade in session["trades"][session["account_from"]:])


def clean_trade(sent, contract, fees):  # Works out the P&L here, from the prices
    trade = clean_position(sent)
    if sent["reason"] not in REASONS or not re.fullmatch(r"[0-9a-z-]{1,60}", str(sent["id"])):
        raise ValueError
    point = CONTRACTS[contract]["point"]
    way = 1 if trade["side"] == "Long" else -1
    exit_price, closed = number(sent["exit"]), int(number(sent["closed"]))
    first_stop = trade.pop("first_stop")
    risk = (trade["entry"] - first_stop) * way * trade["size"] * point if first_stop is not None else None
    opened = EPOCH + timedelta(seconds=trade["opened"])
    return {**trade, "id": sent["id"], "symbol": contract, "exit": exit_price, "closed": closed,
            "reason": sent["reason"], "date": opened.date().isoformat(), "time": f"{opened:%H:%M}",
            "risk": round(risk, 2) if risk and risk > 0 else None,
            "pnl": round((exit_price - trade["entry"]) * way * trade["size"] * point - fees * trade["size"], 2)}


def save_progress(session_id, sent):  # What the replay page sends while you practice
    def change(session):
        now = int(number(sent["now"]))
        EPOCH + timedelta(seconds=now)  # Fails if it isn't a possible time
        position = clean_position(sent["position"]) if sent["position"] else None
        fresh = [clean_trade(trade, session["contract"], session["fees"]) for trade in sent["trades"]]
        known = {trade["id"] for trade in session["trades"]}  # The page may send a trade twice to be sure
        order = clean_order(sent["order"]) if sent.get("order") else None
        part = clean_part(sent["part"]) if sent.get("part") else None
        status = sent.get("status") or ""  # The page watches the rules of your account while the price moves
        if status not in ("", "passed", "failed"):
            raise ValueError
        session.update(now=now, part=part, position=position, order=order, status=status,
                       trades=session["trades"] + [trade for trade in fresh if trade["id"] not in known])
    return change_session(session_id, change)


def delete_practice_trade(session_id, trade_id):
    def change(session):
        start = session.get("account_from", 0)
        session["account_from"] = start - sum(trade["id"] == trade_id for trade in session["trades"][:start])
        session["trades"] = [trade for trade in session["trades"] if trade["id"] != trade_id]
    return change_session(session_id, change)


def session_results(session):  # The same stats as your real trades, with the drawdown counted trade by trade
    stats = get_stats(session["trades"])
    total = peak = worst = 0
    for trade in sorted(session["trades"], key=lambda trade: trade["closed"]):
        total += trade["pnl"]
        peak = max(peak, total)
        worst = min(worst, total - peak)
    return {**stats, "max_drawdown": worst}
