# Everything about reading, saving and arranging trades for the web pages.
# The basic maths lives in your own functions.py, the newer maths in stats.py.
import calendar
import json
import math
import os
import re
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

# These files sit in the same folder as this one
FOLDER = Path(__file__).parent
TRADES_FILE = FOLDER / "trades.json"
SETTINGS_FILE = FOLDER / "settings.json"
NOTES_FILE = FOLDER / "notes.json"
RULES_FILE = FOLDER / "rules.json"
DELETED_FILE = FOLDER / "deleted.json"  # What you last cleared, so you can put it back
SCREENSHOTS_FOLDER = FOLDER / "screenshots"
DEFAULT_NAME = "Journal"


# ---------- Reading and saving ----------

def write_json(path, data):  # Writes to a temporary file first, so a crash cannot leave half a file
    temp_file = path.with_suffix(".tmp")
    with open(temp_file, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4)
    os.replace(temp_file, path)


class DamagedFile(Exception):  # A data file that can't be read. app.py shows a page that says what to do
    pass


def read_json(path, empty):  # What is in the file, or "empty" if there is no file yet
    try:
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        return empty
    except ValueError:  # Half a file, or not JSON at all
        raise DamagedFile(path.name) from None


def load_name():  # The journal name chosen on the Settings page
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as file:
            return json.load(file)["name"]
    except (FileNotFoundError, KeyError, ValueError):
        return DEFAULT_NAME


def save_name(name):  # An empty name goes back to the default
    write_json(SETTINGS_FILE, {"name": name.strip()[:40] or DEFAULT_NAME})


def load_trades():  # Returns the list of saved trades (empty if there is no file yet)
    trades_list = read_json(TRADES_FILE, [])

    # Trades from trading_journal.py or older versions have no id yet, so give them one
    without_id = [trade for trade in trades_list if "id" not in trade]
    if without_id:
        for trade in without_id:
            trade["id"] = new_id()
        save_trades(trades_list)
    return trades_list


def save_trades(trades_list):
    write_json(TRADES_FILE, trades_list)


def new_id():
    return uuid.uuid4().hex


def find_trade(trades_list, trade_id):  # The trade with this id, or None
    for trade in trades_list:
        if trade["id"] == trade_id:
            return trade
    return None


def load_notes():  # Daily notes, stored as {"2026-12-29": "text"}
    return read_json(NOTES_FILE, {})


def save_note(day, text):  # Saving an empty note removes it
    notes = load_notes()
    if text.strip():
        notes[day.isoformat()] = text.strip()
    else:
        notes.pop(day.isoformat(), None)
    write_json(NOTES_FILE, notes)


def load_rules():  # Your daily rules, your limits, and what you ticked on each day. rules.py uses them
    empty = {"rules": [], "max_loss": None, "max_trades": None, "since": None, "days": {}}
    return {**empty, **read_json(RULES_FILE, {})}


def save_rules(rules):
    write_json(RULES_FILE, rules)


# ---------- Chart screenshots ----------
# The pictures are files in the screenshots folder. Each trade keeps a list of its file names.

SCREENSHOT_NAME = re.compile(r"[0-9a-f]{32}\.(png|jpg|webp|gif)")


def picture_type(data):  # Looks at the first bytes, because a file name can say anything. None if not a picture
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    return None


def save_screenshot(data):  # Saves one picture under a new name and returns that name
    SCREENSHOTS_FOLDER.mkdir(exist_ok=True)
    name = f"{new_id()}.{picture_type(data)}"
    (SCREENSHOTS_FOLDER / name).write_bytes(data)
    return name


def screenshot_names(trades_list):
    return [name for trade in trades_list for name in trade.get("screenshots", [])]


def delete_screenshots(names):  # Deletes picture files, except any that a trade still uses
    if not names:
        return
    used = set(screenshot_names(load_trades()) + screenshot_names((load_deleted() or {"trades": []})["trades"]))
    for name in names:
        if name not in used and SCREENSHOT_NAME.fullmatch(name):
            (SCREENSHOTS_FOLDER / name).unlink(missing_ok=True)


# ---------- Clearing the journal ----------

def clear_journal(everything=False):  # Deletes all trades. With everything=True also notes, ticked days and the name
    trades_list, notes = load_trades(), load_notes()
    rules = load_rules()
    name = load_name()
    copy = {"when": datetime.now().isoformat(sep=" ", timespec="minutes"), "trades": trades_list}
    if everything:
        copy["notes"] = notes
        copy["rule_days"] = rules["days"]
        if name != DEFAULT_NAME:
            copy["name"] = name
    if not trades_list and not copy.get("notes") and not copy.get("rule_days") and "name" not in copy:
        return  # Nothing to clear, so keep the copy from last time

    older = load_deleted()
    write_json(DELETED_FILE, copy)  # Save the copy first, and only then delete
    save_trades([])
    if older:  # The copy from the time before is gone now, so its screenshots can go too
        delete_screenshots(screenshot_names(older["trades"]))
    if everything:
        write_json(NOTES_FILE, {})
        if rules["days"]:  # The rules themselves stay
            save_rules({**rules, "days": {}})
        save_name("")


def load_deleted():  # The copy of what you last cleared, or None
    try:
        with open(DELETED_FILE, "r", encoding="utf-8") as file:
            return json.load(file)
    except (FileNotFoundError, ValueError):
        return None


def restore_deleted():  # Puts the copy back, next to anything you added since
    copy = load_deleted()
    if copy is None:
        return
    trades_list = load_trades()
    ids = {trade["id"] for trade in trades_list}
    keys = {trade["import_key"] for trade in trades_list if trade.get("import_key")}
    # Skip trades you have imported again in the meantime
    back = [trade for trade in copy["trades"] if trade["id"] not in ids and trade.get("import_key") not in keys]
    save_trades(back + trades_list)
    if copy.get("notes"):
        write_json(NOTES_FILE, {**copy["notes"], **load_notes()})  # A newer note on the same day wins
    if copy.get("rule_days"):
        rules = load_rules()
        save_rules({**rules, "days": {**copy["rule_days"], **rules["days"]}})
    if "name" in copy and load_name() == DEFAULT_NAME:
        save_name(copy["name"])
    forget_deleted()


def forget_deleted():  # Deletes the copy for good, with the screenshots only it was using
    copy = load_deleted()
    DELETED_FILE.unlink(missing_ok=True)
    if copy:
        delete_screenshots(screenshot_names(copy["trades"]))


# ---------- Dates and periods ----------

def parse_date(text):  # Turns "2026-12-06" into a date, or None if it is not a valid date
    try:
        day = datetime.strptime(str(text).strip(), "%Y-%m-%d").date()
    except ValueError:
        return None
    return day if 1900 <= day.year <= 2200 else None  # A year like 0026 or 9999 is a typing mistake


def get_period(name, day):  # The week, month or year that contains this day (weeks start on Monday)
    if name == "week":
        first = day - timedelta(days=day.weekday())
        last = first + timedelta(days=6)
        title = f"{first.strftime('%b')} {first.day} – {last.strftime('%b')} {last.day}, {last.year}"
    elif name == "month":
        first = day.replace(day=1)
        last = day.replace(day=calendar.monthrange(day.year, day.month)[1])
        title = day.strftime("%B %Y")
    else:
        first = date(day.year, 1, 1)
        last = date(day.year, 12, 31)
        title = str(day.year)

    return {
        "first": first,
        "last": last,
        "title": title,
        "previous": first - timedelta(days=1),  # A day inside the period before
        "following": last + timedelta(days=1),  # A day inside the period after
    }


def trades_between(trades_list, first, last):  # Only the trades from first to last, both days included
    chosen = []
    for trade in trades_list:
        day = parse_date(trade["date"])
        if day is not None and first <= day <= last:
            chosen.append(trade)
    return chosen


# ---------- Arranging trades ----------

def newest_first(trades_list):  # Sorted by date, then time, then the order you added them
    numbered = list(enumerate(trades_list))
    numbered.sort(key=lambda pair: (parse_date(pair[1]["date"]) or date.min,
                                    pair[1].get("time") or "", pair[0]), reverse=True)
    return [trade for _, trade in numbered]


def search_trades(trades_list, text):  # Looks in the symbol, strategy, side, mistakes and note
    text = text.strip().lower()
    if not text:
        return trades_list
    found = []
    for trade in trades_list:
        parts = [trade["symbol"], trade["strategy"], trade.get("side") or "",
                 trade.get("note") or ""] + trade.get("mistakes", [])
        if text in " ".join(parts).lower():
            found.append(trade)
    return found


def tidy(amount):  # Computers make 0.1 + 0.2 - 0.3 a tiny bit more than 0. This takes such leftovers off
    return round(amount, 6)


def pnl_by_day(trades_list):  # Adds up the P&L and number of trades for each day
    days = {}
    for trade in trades_list:
        day = parse_date(trade["date"])
        if day is None:
            continue
        if day not in days:
            days[day] = {"pnl": 0, "count": 0, "wins": 0}
        days[day]["pnl"] = tidy(days[day]["pnl"] + trade["pnl"])
        days[day]["count"] += 1
        if trade["pnl"] > 0:
            days[day]["wins"] += 1
    return days


def round_numbers(lowest, highest):  # A few round numbers between the two, like the prices beside a chart
    spread = highest - lowest
    if not 0 < spread < float("inf"):
        return [0]
    size = 10 ** math.floor(math.log10(spread))
    step = max(0.01, next(size * part for part in (0.2, 0.5, 1, 2) if spread / (size * part) <= 5))
    return [count * step for count in range(math.ceil(lowest / step), math.floor(highest / step) + 1)]


def build_chart(trades_list):
    # Your account as a chart, with one candle per day. It opens at the total you had before that day and
    # closes at the total after it. The thin line shows how far the total went up and down in between.
    dated = [trade for trade in reversed(newest_first(trades_list)) if parse_date(trade["date"])]
    if not dated:
        return None

    points = []
    total = 0
    for trade in dated:
        day = parse_date(trade["date"])
        if not points or points[-1]["day"] != day:
            points.append({"day": day, "pnl": 0, "count": 0, "open": total, "total": total, "high": total, "low": total})
        total = tidy(total + trade["pnl"])
        candle = points[-1]
        candle["pnl"] = tidy(candle["pnl"] + trade["pnl"])
        candle["count"] += 1
        candle["total"] = total
        candle["high"] = max(candle["high"], total)
        candle["low"] = min(candle["low"], total)

    highest = max(candle["high"] for candle in points)
    lowest = min(candle["low"] for candle in points)
    spread = (highest - lowest) or 1

    # Every position is a percentage (0 to 100) of the drawing, so it fits any screen size
    def y_of(value):  # In a drawing, 0 is the TOP, so bigger numbers need a smaller y
        return round(5 + (highest - value) / spread * 90, 2)

    slot = 100 / max(len(points), 12)  # A few candles start on the left, like on a new chart
    for index, candle in enumerate(points):
        candle["x"] = round((index + 0.5) * slot, 3)
        candle["y"] = y_of(candle["total"])
        candle["high_y"] = y_of(candle["high"])
        candle["low_y"] = y_of(candle["low"])
        candle["body_y"] = y_of(max(candle["open"], candle["total"]))
        candle["body_end"] = y_of(min(candle["open"], candle["total"]))

    line = " ".join(f"{candle['x']},{candle['y']}" for candle in points)
    return {
        "points": points,
        "slot": round(slot, 3),
        "zero_y": y_of(0),
        "labels": [{"y": y_of(value), "value": value} for value in round_numbers(lowest, highest)],
        # Too many days for candles? Then the page draws a line instead
        "line": line if len(points) > 160 else None,
        "area": f"{points[0]['x']},{y_of(0)} {line} {points[-1]['x']},{y_of(0)}",
    }


def build_calendar(trades_list, notes, year, month):  # A list of weeks, each with 7 day boxes and a total
    days = pnl_by_day(trades_list)
    this_month = [abs(info["pnl"]) for day, info in days.items() if (day.year, day.month) == (year, month)]
    biggest = max(this_month, default=0) or 1
    weeks = []
    for week in calendar.Calendar(firstweekday=0).monthdatescalendar(year, month):
        boxes = []
        for day in week:
            info = days.get(day)
            boxes.append({
                "date": day,
                "in_month": day.month == month,
                "pnl": info["pnl"] if info else None,
                "count": info["count"] if info else 0,
                "win_rate": info["wins"] / info["count"] * 100 if info else 0,
                # How strong the colour is, in percent: bigger days stand out more
                "strength": round(18 + abs(info["pnl"]) / biggest * 27) if info and day.month == month else 0,
                "note": day.isoformat() in notes,
            })
        shown = [box for box in boxes if box["in_month"] and box["count"]]
        weeks.append({
            "days": boxes,
            "pnl": tidy(sum(box["pnl"] for box in shown)),
            "count": sum(box["count"] for box in shown),
            "active": len(shown),
        })

    month_total = tidy(sum(week["pnl"] for week in weeks))
    return weeks, month_total
