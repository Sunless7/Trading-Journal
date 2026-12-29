# Reads the CSV file your broker gives you and turns its rows into journal trades.
# Nothing in here saves anything: app.py does that after you have seen the preview.
import csv
import io
import math
import re
import zipfile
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


# TradingView files that can't hold finished trades, and what to say about them
NO_RESULTS = {
    "positions": "Open positions have no result yet. They show up here once you close them.",
    "orders": "These orders are still waiting, so there is no result yet.",
    "activity-log": "The activity log has no profit or loss in it.",
}
# When several files show the same trades, the first of these is used
BEST_FIRST = ["TradingView Balance history", "TradingView Trade history", "TradingView Strategy Tester",
              "CSV file", "TradingView Order history"]
BIGGEST = 10 * 1024 * 1024  # 10 MB


class FileProblem(Exception):  # Something is wrong with the file, explained in plain words
    pass


# ---------- Opening the file ----------

def unpack(uploads):  # Takes (name, data) pairs and opens any zip files among them
    files = []
    for name, data in uploads:
        if not data.startswith(b"PK"):
            files.append((name, data))
            continue
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as folder:
                inside = [item for item in folder.infolist() if not item.is_dir()]
                if any(item.filename.startswith("xl/") for item in inside):
                    files.append((name, data))  # An Excel file. decode_file explains what to do
                    continue
                inside = [item for item in inside if item.filename.lower().endswith((".csv", ".txt", ".tsv"))]
                if len(inside) > 50 or sum(item.file_size for item in inside) > BIGGEST:
                    raise FileProblem(f"{name} is too big. Import fewer files at a time.")
                if not inside:
                    raise FileProblem(f"There are no CSV files in {name}.")
                for item in inside:
                    files.append((item.filename.split("/")[-1], folder.read(item)))
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError):
            raise FileProblem(f"{name} can't be opened. Unzip it yourself and choose the CSV files in it.")
    return files


def tradingview_tab(name):  # "paper-trading-order-history-2026....csv" -> "order-history"
    match = re.search(r"(positions|order-history|orders|balance-history|activity-log|trade-history)", name.lower())
    return match[1] if match and "trading" in name.lower() else None


def read_files(uploads):
    # Reads everything you picked, uses the best file, and says what happened with each of them.
    # Returns the column names, the rows, the kind of file, notes, and a list of {name, result}
    tables, results = [], []
    for name, data in unpack(uploads):
        result = {"name": name[:100], "result": "", "used": False}
        results.append(result)
        tab = tradingview_tab(name)
        if tab in NO_RESULTS:
            result["result"] = NO_RESULTS[tab]
            if not data.strip():
                result["result"] = f"Empty, because there was nothing in {tab.replace('-', ' ').capitalize()}."
            continue
        if tab and not data.strip():
            result["result"] = f"Empty, because there was nothing in {tab.replace('-', ' ').capitalize()}."
            continue
        try:
            headers, rows, kind, notes = read_table(decode_file(data))
            tables.append({"headers": headers, "rows": rows, "kind": kind, "notes": notes, "result": result})
        except FileProblem as problem:
            result["result"] = str(problem)

    if not tables:
        if len(results) == 1:
            raise FileProblem(results[0]["result"])
        raise FileProblem("None of those files has finished trades in it. "
                          + " ".join(f"{item['name']}: {item['result']}" for item in results))

    best = min(tables, key=lambda table: BEST_FIRST.index(table["kind"]))
    same = [table for table in tables if table["kind"] == best["kind"] and table["headers"] == best["headers"]]
    for table in tables:
        if table in same:
            table["result"].update(result="Used for your trades.", used=True)
        elif best["kind"].startswith("TradingView") and table["kind"].startswith("TradingView"):
            table["result"]["result"] = f"Not needed. {best['kind'].replace('TradingView ', '')} already has these trades."
        else:
            table["result"]["result"] = "Not used. Its columns are different, so import it by itself."

    # Two exports of the same kind can overlap, so a row that is in both is only used once
    rows, counts = [], {}
    for table in same:
        here = {}
        for line, row in table["rows"]:
            here[tuple(row)] = here.get(tuple(row), 0) + 1
            if here[tuple(row)] > counts.get(tuple(row), 0):
                rows.append((line, row))
        for row, count in here.items():
            counts[row] = max(count, counts.get(row, 0))
    notes = list(dict.fromkeys(note for table in same for note in table["notes"]))
    return best["headers"], rows, best["kind"], notes, results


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
    if "%" in name:  # "P&L %" is not the same thing as "P&L"
        name += " percent"
    name = re.sub(r"\(.*?\)", "", name.lower())
    name = re.sub(r"[^a-z0-9]", "", name)
    return re.sub(r"(?<=.)(usdt|usd|eur|gbp)$", "", name)


def read_table(text):  # Returns the column names, the rows below them, the kind of file, and any notes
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
    if "type" in names and any(re.match(r"exit\b", row[names.index("type")], re.IGNORECASE) for _, row in body):
        return read_entries_and_exits(headers, names, body)
    if guess_columns(headers)["pnl"] is None:
        if find_column(names, "unrealizedpnl", "unrealizedpl") is not None:
            raise FileProblem(NO_RESULTS["positions"])
        if "status" in names and find_column(names, "fillprice", "avgfillprice") is not None:
            return read_order_history(names, body)
        if len(names) <= 3 and find_column(names, "text", "message") is not None:
            raise FileProblem(NO_RESULTS["activity-log"])
    return (*add_buy_sell_columns(headers, body), "CSV file", [])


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
    return headers, table, "TradingView Balance history", []


def find_column(names, *wanted):  # The place of the first of these names that is in the file, or None
    return next((names.index(name) for name in wanted if name in names), None)


def read_entries_and_exits(headers, names, rows):
    # Trade history and the Strategy Tester use two rows per trade: one for the entry and one for the exit
    type_at = names.index("type")
    price_at = find_column(names, "price", "fillprice", "avgprice")
    symbol_at = find_column(names, "symbol")
    numbered = names[0] in ("trade", "tradenumber", "tradeno")

    def is_exit(row):
        return row[type_at].lower().startswith("exit")

    # Find the two rows that belong together: by trade number, or else because they are next to each other
    pairs, waiting = [], {}
    for line, row in rows:
        if not row[type_at].lower().startswith(("exit", "entry")):
            continue
        group = row[0] if numbered else "next"
        partner = waiting.pop(group, None)
        if partner and is_exit(partner[1]) != is_exit(row) and (
                symbol_at is None or not row[symbol_at] or not partner[1][symbol_at]
                or row[symbol_at] == partner[1][symbol_at]):
            pairs.append(((line, row), partner) if is_exit(row) else (partner, (line, row)))
        else:
            if partner:
                pairs.append((partner, None) if is_exit(partner[1]) else (None, partner))
            waiting[group] = (line, row)
    for left in waiting.values():
        pairs.append((left, None) if is_exit(left[1]) else (None, left))

    dates = [i for i, name in enumerate(names) if "date" in name or "time" in name]
    table, still_open = [], 0
    for leaving, entering in pairs:
        if leaving is None:
            still_open += 1
            continue
        line, row = leaving
        other = entering[1] if entering else [""] * len(row)
        # Some cells are only filled in on one of the two rows
        cells = [cell or (other[i] if i not in dates and i != price_at else "") for i, cell in enumerate(row)]
        table.append((line, cells + [other[price_at] if price_at is not None else "",
                                     row[price_at] if price_at is not None else ""]))
    if not table:
        raise FileProblem("No closed trades found in that file.")
    notes = [f"{still_open} trade{'s are' if still_open != 1 else ' is'} still open, so not imported yet."] if still_open else []
    return (headers + ["Entry price", "Exit price"], table,
            "TradingView Strategy Tester" if symbol_at is None else "TradingView Trade history", notes)


# What a move of 1 point is worth for one futures contract, in dollars
POINT_VALUES = {
    "ES": 50, "MES": 5, "NQ": 20, "MNQ": 2, "YM": 5, "MYM": 0.5, "RTY": 50, "M2K": 5,
    "CL": 1000, "MCL": 100, "QM": 500, "NG": 10000, "GC": 100, "MGC": 10, "SI": 5000, "SIL": 1000,
    "HG": 25000, "MHG": 2500, "6E": 125000, "6B": 62500, "6J": 12500000, "6A": 100000, "6C": 100000,
    "6S": 125000, "ZB": 1000, "ZN": 1000, "ZF": 1000, "ZT": 2000, "ZC": 50, "ZS": 50, "ZW": 50,
    "BTC": 5, "MBT": 0.1, "ETH": 50, "MET": 0.1,
}
FUTURES_EXCHANGES = {"CME", "CME_MINI", "CBOT", "CBOT_MINI", "NYMEX", "NYMEX_MINI", "COMEX", "COMEX_MINI",
                     "EUREX", "ICEUS", "ICEEUR"}
CURRENCIES = {"USD", "EUR", "GBP", "JPY", "CHF", "AUD", "NZD", "CAD", "SEK", "NOK", "DKK", "SGD", "HKD",
              "MXN", "ZAR", "TRY", "PLN", "CZK", "HUF", "CNH"}


def dollars_per_point(symbol, price):  # None when it can't be known from the symbol
    exchange, _, name = symbol.upper().rpartition(":")
    if exchange in FUTURES_EXCHANGES or name.endswith("!"):
        root = re.sub(r"(\d!|[FGHJKMNQUVXZ]\d{1,4})$", "", name)
        return POINT_VALUES.get(root)
    if len(name) == 6 and name[:3] in CURRENCIES and name[3:] in CURRENCIES:
        if name.endswith("USD"):
            return 1
        return 1 / price if name.startswith("USD") else None
    return 1


def read_order_history(names, rows):
    # Order history only lists what was bought and sold, so the trades have to be worked out:
    # keep track of the position in each symbol, and every order that makes it smaller closes a trade
    places = {
        "symbol": find_column(names, "symbol"), "side": find_column(names, "side"),
        "size": find_column(names, "qty", "quantity", "size"),
        "price": find_column(names, "fillprice", "avgfillprice"),
        "when": find_column(names, "closingtime", "filltime", "dateandtime", "time", "placingtime"),
    }
    if None in places.values():
        raise FileProblem("Some columns are missing from that Order history. It needs Symbol, Side, Qty, "
                          "Fill price and Closing time. Balance history or Trade history also works.")
    status_at, cost_at, id_at = names.index("status"), find_column(names, "commission"), find_column(names, "orderid")
    number_places = [places["size"], places["price"]] + ([cost_at] if cost_at is not None else [])
    decimal_comma = uses_decimal_comma([row[i] for _, row in rows for i in number_places])
    date_order = find_date_order([row[places["when"]] for _, row in rows])[0]

    fills = []
    for line, row in rows:
        if row[status_at].lower() != "filled":
            continue
        size, price = (read_number(row[places[name]], decimal_comma) for name in ("size", "price"))
        when, side = read_date(row[places["when"]], date_order), read_side(row[places["side"]])
        if size and price is not None and when and side:
            cost = abs(read_number(row[cost_at], decimal_comma) or 0) if cost_at is not None else 0
            order_id = int(row[id_at]) if id_at is not None and row[id_at].isdecimal() else 0
            fills.append((when, order_id, line, row, abs(size) * (1 if side == "Long" else -1), price, cost))
    # Oldest first. TradingView puts the newest at the top, so with equal times the lower line came first
    newest_on_top = bool(fills) and fills[0][0] > fills[-1][0]
    fills.sort(key=lambda fill: (fill[0], fill[1], -fill[2] if newest_on_top else fill[2]))

    positions, table, unknown = {}, [], set()
    for when, _, line, row, amount, price, cost in fills:
        symbol = row[places["symbol"]]
        held, average, costs = positions.get(symbol, (0, 0, 0))
        closing = min(abs(held), abs(amount)) if held * amount < 0 else 0
        opening = abs(amount) - closing
        if closing:
            share = closing / abs(held)  # Closing half the position takes half of what it cost to get in
            paid = costs * share + cost * closing / abs(amount)
            value = dollars_per_point(symbol, price)
            if value is None:
                unknown.add(symbol.split(":")[-1])
            direction = 1 if held > 0 else -1
            pnl = "" if value is None else f"{(price - average) * direction * closing * value:.8f}"
            table.append((line, [symbol, "Long" if held > 0 else "Short", f"{closing:.10g}", f"{average:.10g}",
                                 f"{price:.10g}", row[places["when"]], pnl, f"{paid:.8f}"]))
            held, costs = held - closing * direction, costs * (1 - share)
            if abs(held) < 1e-9:
                held = costs = 0
        if opening > 1e-9:
            average = (average * abs(held) + price * opening) / (abs(held) + opening)
            held += opening if amount > 0 else -opening
            costs += cost * opening / abs(amount)
        positions[symbol] = (held, average, costs)
    if not table:
        raise FileProblem("No closed trades found in that Order history.")

    notes = ["Order history has no P&L in it, so it was worked out from your buys and sells. Check it against "
             "TradingView. If the file doesn't go back to when you had no open trades, results can be wrong."]
    if unknown:
        notes.append(f"P&L can't be worked out for {', '.join(sorted(unknown))}. Use Balance history or Trade history for those.")
    headers = ["Symbol", "Side", "Size", "Entry price", "Exit price", "Exit time", "P&L", "Commission"]
    return headers, table, "TradingView Order history", notes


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


def import_kind(trade):  # Which kind of file a saved trade came from
    info = trade.get("import") or {}
    return info.get("kind") or ("TradingView Balance history" if "balance-history" in info.get("file", "") else "")


def key_facts(trade):  # What the broker said about a trade, even if you edited it later
    symbol, when, pnl, size, entry, leave = trade["import_key"].rsplit("#", 1)[0].rsplit("|", 5)
    numbers = [None if text == "None" else float(text) for text in (pnl, size, leave)]
    return symbol, datetime.fromisoformat(when), *numbers


def is_same_trade(new, old):  # Compares trades from two kinds of file. Some leave out the seconds
    _, new_when, new_pnl, new_size, new_exit = new
    _, old_when, old_pnl, old_size, old_exit = old
    if abs((new_when - old_when).total_seconds()) > 60:
        return False
    if new_size and old_size and not math.isclose(abs(new_size), abs(old_size), rel_tol=1e-6):
        return False
    if new_exit is not None and old_exit is not None:
        return math.isclose(new_exit, old_exit, rel_tol=1e-7)
    return abs(new_pnl - old_pnl) < 0.011


def split_known(new_trades, trades_list, kind=""):  # Separates new trades from the ones already in your journal
    keys = {trade["import_key"] for trade in trades_list if trade.get("import_key")}

    # Trades you typed in yourself have no key, so compare the date, symbol and P&L
    typed = [(trade["date"], trade["symbol"].upper(), round(trade["pnl"], 2))
             for trade in trades_list if not trade.get("import_key")]
    # Trades that came from another kind of file, like Trade history when this is Balance history
    others = {}
    for trade in trades_list:
        if trade.get("import_key") and import_kind(trade) != kind:
            facts = key_facts(trade)
            others.setdefault(facts[0], []).append(facts)

    fresh, known = [], []
    for trade in new_trades:
        facts = key_facts(trade)
        twin = next((old for old in others.get(facts[0], []) if is_same_trade(facts, old)), None)
        same = (trade["date"], trade["symbol"], trade["pnl"])
        if trade["import_key"] in keys:
            known.append(trade)
        elif twin:
            others[facts[0]].remove(twin)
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
