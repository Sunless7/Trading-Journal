# Everything about reading, saving and arranging trades for the web pages.
# The maths for the stats still lives in your own functions.py.
import calendar
import json
import os
from datetime import date, datetime
from pathlib import Path

# trades.json sits in the same folder as this file
TRADES_FILE = Path(__file__).parent / "trades.json"
SETTINGS_FILE = Path(__file__).parent / "settings.json"
DEFAULT_NAME = "Journal"


def load_name():  # The journal name chosen on the Settings page
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as file:
            return json.load(file)["name"]
    except (FileNotFoundError, KeyError, ValueError):
        return DEFAULT_NAME


def save_name(name):  # An empty name goes back to the default
    with open(SETTINGS_FILE, "w", encoding="utf-8") as file:
        json.dump({"name": name.strip()[:40] or DEFAULT_NAME}, file, indent=4)


def load_trades():  # Returns the list of saved trades (empty if there is no file yet)
    try:
        with open(TRADES_FILE, "r") as file:
            return json.load(file)
    except FileNotFoundError:
        return []


def save_trades(trades_list):  # Writes to a temporary file first, so a crash cannot leave half a file
    temp_file = TRADES_FILE.with_suffix(".tmp")
    with open(temp_file, "w") as file:
        json.dump(trades_list, file, indent=4)
    os.replace(temp_file, TRADES_FILE)


def parse_date(text):  # Turns "2026-12-06" into a date, or None if it is not a valid date
    try:
        return datetime.strptime(str(text).strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def newest_first(trades_list):  # Returns (position in the file, trade) pairs, newest date first
    numbered = list(enumerate(trades_list))
    numbered.sort(key=lambda pair: (parse_date(pair[1]["date"]) or date.min, pair[0]), reverse=True)
    return numbered


def pnl_by_day(trades_list):  # Adds up the P&L and number of trades for each day
    days = {}
    for trade in trades_list:
        day = parse_date(trade["date"])
        if day is None:
            continue
        if day not in days:
            days[day] = {"pnl": 0, "count": 0}
        days[day]["pnl"] += trade["pnl"]
        days[day]["count"] += 1
    return days


def strategy_summary(trades_list):  # Groups trades by strategy name (capital letters are ignored)
    groups = {}
    for trade in trades_list:
        key = trade["strategy"].strip().lower()
        if key not in groups:
            groups[key] = {"name": trade["strategy"].strip(), "count": 0, "wins": 0, "pnl": 0}
        groups[key]["count"] += 1
        groups[key]["pnl"] += trade["pnl"]
        if trade["pnl"] > 0:
            groups[key]["wins"] += 1
    return sorted(groups.values(), key=lambda group: group["pnl"], reverse=True)


def build_chart(trades_list, width=800, height=240, pad=16):  # Works out the points of the P&L line
    days = pnl_by_day(trades_list)
    if not days:
        return None

    # Running total: start at 0, then add each day in date order
    total = 0
    values = [(None, 0)]
    for day in sorted(days):
        total += days[day]["pnl"]
        values.append((day, total))

    highest = max(value for _, value in values)
    lowest = min(value for _, value in values)
    spread = (highest - lowest) or 1

    def y_of(value):  # In a drawing, y = 0 is the TOP, so bigger numbers need a smaller y
        return round(pad + (highest - value) / spread * (height - 2 * pad), 1)

    step = (width - 2 * pad) / (len(values) - 1)
    points = []
    for index, (day, value) in enumerate(values):
        points.append({"x": round(pad + index * step, 1), "y": y_of(value), "day": day, "value": value})

    return {
        "width": width,
        "height": height,
        "points": points,
        "line": " ".join(f"{p['x']},{p['y']}" for p in points),
        "zero_y": y_of(0),
        "first_day": min(days),
        "last_day": max(days),
        "final": total,
    }


def build_calendar(trades_list, year, month):  # A list of weeks, each with 7 day boxes
    days = pnl_by_day(trades_list)
    weeks = []
    for week in calendar.Calendar(firstweekday=0).monthdatescalendar(year, month):
        boxes = []
        for day in week:
            info = days.get(day)
            boxes.append({
                "number": day.day,
                "in_month": day.month == month,
                "pnl": info["pnl"] if info else None,
                "count": info["count"] if info else 0,
            })
        weeks.append(boxes)

    month_total = sum(info["pnl"] for day, info in days.items() if (day.year, day.month) == (year, month))
    return weeks, month_total
