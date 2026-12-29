# Reads the CSV file your broker gives you and turns its rows into journal trades.
# Nothing in here saves anything: app.py does that after you have seen the preview.
import csv
import io
import math
import re
from datetime import datetime

from journal_data import new_id

# What each journal field is often called in broker files. Capitals, spaces and symbols are
# ignored, and names further left are preferred.
KNOWN_NAMES = {
    "symbol": ["symbol", "instrument", "contractname", "contract", "ticker", "market", "pair",
               "product", "underlying"],
    "pnl": ["netpnl", "netpl", "netprofit", "pnl", "pl", "profit", "realizedpnl", "realizedpl",
            "realisedpnl", "realisedpl", "closedpnl", "closedpl", "profitloss", "grosspnl", "grosspl",
            "fifopnlrealized", "gainloss", "realizedprofit"],
    "date": ["exitedat", "exittime", "closetime", "closingtime", "closedat", "exitdatetime",
             "closedatetime", "exitdate", "closedate", "dateclosed", "closed", "datetime",
             "dateandtime", "tradetime", "timestamp", "tradedate", "date", "time", "opentime", "entrytime"],
    "time": ["time", "exittime", "closetime"],
    "side": ["side", "direction", "marketpos", "marketposition", "longshort", "position", "type",
             "buysell", "action"],
    "size": ["size", "qty", "quantity", "volume", "lots", "contracts", "shares", "positionsize",
             "amount", "units"],
    "entry": ["entryprice", "openprice", "avgentryprice", "averageentryprice", "openingprice",
              "priceopen", "entry"],
    "exit": ["exitprice", "closeprice", "avgexitprice", "averageexitprice", "avgcloseprice",
             "closingprice", "priceclose", "exit"],
    "fees": ["fees", "fee", "totalfees", "exchangefees"],
    "commission": ["commission", "commissions", "comm", "ibcommission"],
    "swap": ["swap", "funding", "fundingfee", "rollover"],
    "strategy": ["strategy", "setup", "playbook"],
}
NUMBER_FIELDS = ["pnl", "size", "entry", "exit", "fees", "commission", "swap"]


class FileProblem(Exception):  # Something is wrong with the file, explained in plain words
    pass


# ---------- Opening the file ----------

def decode_file(data):  # Turns the uploaded file into text
    if not data.strip():
        raise FileProblem("That file is empty.")
    if data.startswith((b"PK", b"\xd0\xcf")):
        raise FileProblem("That's an Excel file. Open it, choose Save as, pick CSV and import that one.")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
    if "\0" in text or text.startswith("%PDF"):
        raise FileProblem("That isn't a CSV file. Export your trades as CSV and try again.")
    if text.lstrip()[:200].lower().startswith(("<!doctype", "<html")):
        raise FileProblem("That's a web page, not a CSV file. Export your trades as CSV and try again.")
    return text


def simple(name):  # "Realized P&L (USD)" -> "realizedpl", so names are easy to compare
    name = re.sub(r"\(.*?\)", "", name.lower())
    name = re.sub(r"[^a-z0-9]", "", name)
    return re.sub(r"(?<=.)(usdt|usd|eur|gbp)$", "", name)


def read_table(text):  # Returns the column names, the rows below them, and what kind of file it is
    best = None
    for delimiter in (",", ";", "\t"):
        try:
            rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
        except csv.Error:
            continue
        # Some brokers put account details first, so look for the line with the most known names
        for number, row in enumerate(rows[:40]):
            known = sum(1 for cell in row if any(simple(cell) in names for names in KNOWN_NAMES.values()))
            score = (known, len(row))
            if len(row) > 1 and (best is None or score > best[0]):
                best = (score, number, rows)
    if best is None:
        raise FileProblem("No columns found in that file. Make sure it's a CSV export of your trades.")

    _, number, rows = best
    headers = [cell.strip() for cell in rows[number]]
    # Keep the line number of each row, so problems can point to it
    body = [(line, [cell.strip() for cell in row] + [""] * (len(headers) - len(row)))
            for line, row in enumerate(rows[number + 1:], start=number + 2)
            if any(cell.strip() for cell in row)]
    if not body:
        raise FileProblem("That file has column names but no trades in it.")

    names = [simple(header) for header in headers]
    if "balancebefore" in names and "action" in names:
        return read_tradingview_balance(names, body)
    if "fillprice" in names and "status" in names and guess_columns(headers)["pnl"] is None:
        raise FileProblem("That's TradingView's Order history, which has no profit or loss in it. "
                          "Export Balance history instead and import that file.")
    if names[0].startswith("trade") and "type" in names and any(
            row[names.index("type")].lower().startswith("exit ") for _, row in body):
        return read_tradingview_strategy(headers, names, body)
    return (*add_buy_sell_columns(headers, body), "CSV file")


# ---------- TradingView ----------

NUMBER = r"([\d.,\s]*\d)"
CLOSED = re.compile(r"Close (long|short) position for symbol (\S+) at price " + NUMBER + r" for " + NUMBER
                    + r" units?(?:\. Position AVG Price was " + NUMBER + ")?", re.IGNORECASE)


def read_tradingview_balance(names, rows):
    # Each line is a change to your balance, explained in a sentence, like:
    # "Close long position for symbol NASDAQ:AAPL at price 150 for 10 units. Position AVG Price was 148"
    time_at, action_at = names.index("time"), names.index("action")
    amount_at = next((i for i, name in enumerate(names) if name in ("realizedpl", "realizedpnl")), None)
    if amount_at is None:
        raise FileProblem("The Realized P&L column is missing from that file. Export Balance history again "
                          "with every column.")
    decimal_comma = uses_decimal_comma([row[amount_at] for _, row in rows])

    # TradingView puts the newest line first. Go through them from oldest to newest
    if rows[0][1][time_at] > rows[-1][1][time_at]:
        rows = rows[::-1]

    closed, exit_costs, waiting = [], [], {}
    for line, row in rows:
        action, when = row[action_at], row[time_at]
        match = CLOSED.search(action)
        symbol = match[2] if match else (re.search(r"symbol (\S+)", action) or ["", ""])[1]
        if action.lower().startswith("commission"):
            cost = abs(read_number(row[amount_at], decimal_comma) or 0)
            if re.search(r"\bclose\b", action, re.IGNORECASE):
                exit_costs.append((symbol, when, cost, line))
            else:  # Paid when you got in, so it belongs to the next time this symbol is closed
                costs = waiting.setdefault(symbol, [0, line])
                costs[0] += cost
        elif match:
            entry_cost = waiting.pop(symbol, [0])[0]
            closed.append({"line": line, "symbol": symbol, "when": when, "cost": entry_cost, "cells": [
                symbol, match[1], match[4], match[5] or "", match[3], when, row[amount_at]]})
        else:  # Deposits, resets and so on. Without a symbol it is listed as left out
            closed.append({"line": line, "symbol": "", "when": when, "cost": 0,
                           "cells": ["", action, "", "", "", when, row[amount_at]]})

    # Commission for closing can come just before or after the trade it belongs to
    used = set()
    for symbol, when, cost, line in exit_costs:
        same = [i for i, trade in enumerate(closed) if trade["symbol"] == symbol]
        exact = [i for i in same if closed[i]["when"] == when]
        choices = [i for i in exact if i not in used] or exact or [i for i in same if closed[i]["when"] < when][-1:]
        if choices:
            closed[choices[0]]["cost"] += cost
            used.add(choices[0])
        else:
            waiting.setdefault(symbol, [0, line])[0] += cost

    if not any(trade["symbol"] for trade in closed):
        raise FileProblem("No closed trades found in that Balance history. If you do have closed trades, "
                          "switch TradingView to English and export it again.")
    headers = ["Symbol", "Side", "Size", "Entry price", "Exit price", "Exit time", "P&L", "Commission"]
    mark = "," if decimal_comma else "."
    table = [(trade["line"], trade["cells"] + [f"{trade['cost']:.8f}".replace(".", mark)]) for trade in closed]
    for symbol, (cost, line) in waiting.items():  # Shown as left out, so no cost disappears quietly
        if cost:
            table.append((line, ["", f"Commission for {symbol}, which has no closed trade in this file",
                                 "", "", "", "", "", ""]))
    return headers, table, "TradingView balance history"


def read_tradingview_strategy(headers, names, rows):
    # The Strategy Tester uses two rows per trade: one for the entry and one for the exit with the result
    type_at = names.index("type")
    price_at = names.index("price") if "price" in names else None
    entry_prices = {row[0]: row[price_at] for _, row in rows
                    if price_at is not None and row[type_at].lower().startswith("entry")}
    table = [(line, row + [entry_prices.get(row[0], ""), row[price_at] if price_at is not None else ""])
             for line, row in rows if row[type_at].lower().startswith("exit")]
    return headers + ["Entry price", "Exit price"], table, "TradingView strategy test"


# ---------- Other brokers ----------


def add_buy_sell_columns(headers, rows):
    # Tradovate lists the buy and the sell instead of the entry and the exit.
    # Whichever came first was the entry, so work out the usual columns from that.
    names = [simple(header) for header in headers]
    needed = ["boughttimestamp", "soldtimestamp", "buyprice", "sellprice"]
    if not all(name in names for name in needed):
        return headers, rows

    places = [names.index(name) for name in needed]
    order = find_date_order([row[places[0]] for _, row in rows] + [row[places[1]] for _, row in rows])[0]
    new_rows = []
    for line, row in rows:
        bought, sold, buy_price, sell_price = [row[place] for place in places]
        first, second = read_date(bought, order), read_date(sold, order)
        if first is None or second is None:
            extra = ["", "", "", bought or sold]
        elif first <= second:
            extra = ["Long", buy_price, sell_price, sold]
        else:
            extra = ["Short", sell_price, buy_price, bought]
        new_rows.append((line, row + extra))
    return headers + ["Side", "Entry price", "Exit price", "Exit time"], new_rows


def guess_columns(headers, rows=()):  # Which column belongs to which field, as {"symbol": 0, ...}
    names = [simple(header) for header in headers]
    columns = {}
    for field, known in KNOWN_NAMES.items():
        columns[field] = None
        for name in known:
            if name in names:
                # MetaTrader uses "Time" twice: the second one is when the trade closed
                last = len(names) - 1 - names[::-1].index(name)
                columns[field] = last if field == "date" else names.index(name)
                break

    # "Position" or "Type" can also hold an ID or an order type, so check for a column that says long or short
    for name in KNOWN_NAMES["side"]:
        if name in names and any(read_side(row[names.index(name)]) for _, row in rows):
            columns["side"] = names.index(name)
            break

    # MetaTrader also uses "Price" twice: first the entry, then the exit
    prices = [index for index, name in enumerate(names) if name == "price"]
    if len(prices) == 2 and columns["entry"] is None and columns["exit"] is None:
        columns["entry"], columns["exit"] = prices
    if columns["time"] == columns["date"]:  # The date column already includes the time
        columns["time"] = None
    if columns["date"] is not None and names[columns["date"]] not in ("date", "tradedate", "exitdate", "closedate"):
        columns["time"] = None
    if columns["pnl"] is not None and names[columns["pnl"]].startswith("net"):
        columns["fees"] = columns["commission"] = columns["swap"] = None  # Already taken off
    return columns


# ---------- Reading one cell ----------

def uses_decimal_comma(values):  # True for files that write 1.234,56 instead of 1,234.56
    comma = dot = 0
    for value in values:
        value = re.sub(r"[^\d.,]", "", value)
        if re.search(r"\.\d+,\d+$", value) or re.search(r"^\d+,(\d{1,2}|\d{4,})$", value):
            comma += 1
        elif re.search(r",\d+\.\d+$", value) or re.search(r"^\d+\.(\d{1,2}|\d{4,})$", value):
            dot += 1
    return comma > dot


def read_number(text, decimal_comma=False):  # "$(1,234.50)" -> -1234.5, or None if it isn't a number
    text = text.strip().replace("\u2212", "-")
    if re.fullmatch(r"-?\d+(\.\d+)?[eE][-+]?\d+", text):  # 1.2e-05
        value = float(text)
        return value if math.isfinite(value) else None
    digits = re.sub(r"[^\d.,]", "", text)
    digits = digits.replace(".", "").replace(",", ".") if decimal_comma else digits.replace(",", "")
    if not re.fullmatch(r"\d+\.?\d*|\.\d+", digits):
        return None
    before = re.split(r"\d", text)[0]
    negative = "-" in before or "(" in before or text.endswith("-")
    return -float(digits) if negative else float(digits)


NUMERIC_DATE = re.compile(r"(\d{1,4})([./-])(\d{1,2})\2(\d{2,4})(?!\d)")
CLOCK = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*([AaPp][Mm])?")


def find_date_order(values):
    # Is 03/04/2026 the 4th of March or the 3rd of April? Look for a day above 12 to find out.
    # Returns "month" or "day" (which one comes first), and whether the file leaves it open.
    first_big = second_big = undecided = False
    for value in values:
        match = NUMERIC_DATE.match(value.strip())
        if not match or len(match[1]) == 4:
            continue
        if match[2] == ".":  # 29.12.2026 is always day first
            first_big = True
        elif int(match[1]) > 12:
            first_big = True
        elif int(match[3]) > 12:
            second_big = True
        else:
            undecided = True
    if first_big and not second_big:
        return "day", False
    return "month", undecided and not second_big


def read_date(text, order="month"):  # Returns the date and time, or None if it can't be read
    text = text.strip()
    match = NUMERIC_DATE.match(text)
    try:
        if match:
            a, b, c = int(match[1]), int(match[3]), int(match[4])
            if len(match[1]) == 4:
                year, month, day = a, b, c
            else:
                day, month = (a, b) if order == "day" else (b, a)
                year = c + 2000 if len(match[4]) == 2 else c
            rest = text[match.end():]
        elif re.match(r"\d{8}(?!\d)", text):  # 20261229;093000
            year, month, day = int(text[:4]), int(text[4:6]), int(text[6:8])
            rest = re.sub(r"^\D*(\d{2})(\d{2})(\d{2})$", r"\1:\2:\3", text[8:])
        else:
            words = re.match(r"([A-Za-z]{3})[a-z]*\.? (\d{1,2}),? (\d{4})", text)  # Dec 29, 2026
            if words:
                name, day_text, year_text = words.groups()
            else:
                words = re.match(r"(\d{1,2})[ -]([A-Za-z]{3})[a-z]*\.?[ -](\d{4})", text)  # 29 Dec 2026
                if not words:
                    return None
                day_text, name, year_text = words.groups()
            months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
            year, month, day = int(year_text), months.index(name.lower()) + 1, int(day_text)
            rest = text[words.end():]
        if not 1990 <= year <= 2100:
            return None
        hour, minute, second = read_clock(rest) or (0, 0, 0)
        return datetime(year, month, day, hour, minute, second)
    except ValueError:  # Something like the 31st of February
        return None


def read_clock(text):  # "2:30 PM" -> (14, 30, 0), or None if there is no time in it
    match = CLOCK.search(text)
    if not match:
        return None
    hour, half = int(match[1]), (match[4] or "").lower()
    if half:
        hour = hour % 12 + (12 if half == "pm" else 0)
    return hour, int(match[2]), int(match[3] or 0)


def read_side(text):
    text = text.strip().lower()
    if re.match(r"(exit |close )?(buy|long)|(b|l)$", text):
        return "Long"
    if re.match(r"(exit |close )?(sell|short)|(s|ss)$", text):
        return "Short"
    return ""


# ---------- Turning rows into trades ----------

def build_trades(headers, rows, columns, order=None, strategy="", symbol_for_all="",
                 skip_zero=False):
    # Returns the trades, the rows that were left out and why, and what to tell you about the dates
    def cell(row, field):
        return row[columns[field]] if columns.get(field) is not None else ""

    dates = [cell(row, "date") for _, row in rows]
    found_order, undecided = find_date_order(dates)
    order = order or found_order
    decimal_comma = uses_decimal_comma([cell(row, field) for _, row in rows for field in NUMBER_FIELDS])

    trades, skipped, zeros, seen = [], [], 0, {}
    for line, row in rows:
        def skip(reason):
            skipped.append({"line": line, "reason": reason, "text": ", ".join(c for c in row if c)[:90]})

        numbers = {field: read_number(cell(row, field), decimal_comma) for field in NUMBER_FIELDS}
        when = read_date(cell(row, "date"), order)
        # NASDAQ:AAPL -> AAPL. The name you typed is only used when the file has no symbol column
        symbol = cell(row, "symbol") if columns.get("symbol") is not None else symbol_for_all
        symbol = symbol.strip().upper().split(":")[-1]
        if cell(row, "side").lower().startswith("entry"):  # TradingView lists the entry and exit separately
            skip("Entry only, the result is on the exit row")
            continue
        if not symbol:
            skip("No symbol")
            continue
        if when is None:
            skip("The date can't be read")
            continue
        if numbers["pnl"] is None:
            skip("No profit or loss")
            continue
        unreadable = [field for field in ("fees", "commission", "swap")
                      if numbers[field] is None and re.search(r"\w", cell(row, field))]
        if unreadable:
            skip(f"The {unreadable[0]} can't be read")
            continue
        if numbers["pnl"] == 0:
            zeros += 1
            if skip_zero:
                skip("P&L is $0.00")
                continue

        # Brokers write costs as 2.50 or -2.50, but a cost always takes money away
        pnl = (numbers["pnl"] - abs(numbers["fees"] or 0) - abs(numbers["commission"] or 0)
               + (numbers["swap"] or 0))

        clock = read_clock(cell(row, "time"))
        if clock:
            try:
                when = when.replace(hour=clock[0], minute=clock[1], second=clock[2])
            except ValueError:
                clock = None
        has_time = clock or ":" in cell(row, "date") or re.match(r"\d{8}\D\d{6}$", cell(row, "date"))

        # The key recognises this trade if you import it again, even after you edited it.
        # Two trades that are exactly the same in one file get #1 and #2.
        key = "|".join(str(part) for part in (symbol, when.isoformat(), numbers["pnl"], numbers["size"],
                                              numbers["entry"], numbers["exit"]))
        seen[key] = seen.get(key, 0) + 1

        trades.append({
            "id": new_id(),
            "symbol": symbol,
            "pnl": round(pnl, 2),
            "strategy": cell(row, "strategy") or strategy.strip() or "Imported",
            "date": when.date().isoformat(),
            "time": when.strftime("%H:%M") if has_time else "",
            "side": read_side(cell(row, "side")),
            "size": abs(numbers["size"]) if numbers["size"] else None,
            "entry": numbers["entry"],
            "exit": numbers["exit"],
            "risk": None,
            "mistakes": [],
            "note": "",
            "import_key": f"{key}#{seen[key]}",
        })
    return {"trades": trades, "skipped": skipped, "zeros": zeros, "order": order, "undecided": undecided,
            "has_order": any(NUMERIC_DATE.match(d) and not re.match(r"\d{4}", d) for d in dates)}


def split_known(new_trades, trades_list):  # Separates new trades from the ones already in your journal
    keys = {trade["import_key"] for trade in trades_list if trade.get("import_key")}

    # Trades you typed in yourself have no key, so compare the date, symbol and P&L
    typed = [(trade["date"], trade["symbol"].upper(), round(trade["pnl"], 2))
             for trade in trades_list if not trade.get("import_key")]
    fresh, known = [], []
    for trade in new_trades:
        same = (trade["date"], trade["symbol"], trade["pnl"])
        if trade["import_key"] in keys:
            known.append(trade)
        elif same in typed:
            typed.remove(same)  # One typed trade can only match one row
            known.append(trade)
        else:
            fresh.append(trade)
    return fresh, known


def past_imports(trades_list):  # Every import that still has trades in the journal, newest first
    groups = {}
    for trade in trades_list:
        info = trade.get("import")
        if not info:
            continue
        if info["id"] not in groups:
            groups[info["id"]] = {**info, "count": 0, "pnl": 0}
        groups[info["id"]]["count"] += 1
        groups[info["id"]]["pnl"] += trade["pnl"]
    return sorted(groups.values(), key=lambda group: group["when"], reverse=True)
