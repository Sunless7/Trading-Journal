import json
import math
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from flask import Flask, abort, redirect, render_template, request, url_for

from importer import (KNOWN_NAMES, FileProblem, build_trades, decode_file, guess_columns, past_imports,
                      read_table, split_known)
from journal_data import (build_calendar, build_chart, find_trade, get_period, load_name, load_notes,
                          load_trades, new_id, newest_first, parse_date, save_name, save_note,
                          save_trades, search_trades, trades_between)
from stats import GROUPINGS, breakdown, get_stats, r_multiple

app = Flask(__name__)

# The biggest file you can import: 10 MB, which is far more than years of trades
app.config["MAX_CONTENT_LENGTH"] = app.config["MAX_FORM_MEMORY_SIZE"] = 10 * 1024 * 1024

# Shown on the trade form, together with any others you have used before
COMMON_MISTAKES = ["Chased entry", "No stop loss", "Moved stop loss", "Too much size",
                   "Exited too early", "Held too long", "Revenge trade", "Not in my plan"]


# ---------- Things every page can use ----------

@app.before_request  # Stops other websites from quietly sending changes to your journal
def only_from_this_site():
    origin = request.headers.get("Origin")
    if request.method == "POST" and origin and urlsplit(origin).netloc != request.host:
        abort(403)


@app.context_processor  # Makes journal_name available on every page
def add_journal_name():
    return {"journal_name": load_name()}


@app.template_filter("money")
def money(value):  # 290 -> +$290.00, -10 -> -$10.00, 0 -> $0.00
    if value > 0:
        return f"+${value:,.2f}"
    if value < 0:
        return f"-${abs(value):,.2f}"
    return "$0.00"


@app.template_filter("tone")
def tone(value):  # Which colour class to use in style.css
    if value > 0:
        return "win"
    if value < 0:
        return "loss"
    return ""


@app.template_filter("r")
def r_text(value):  # 2 -> +2.00R, None -> –
    return "–" if value is None else f"{value:+.2f}R"


@app.template_filter("nice_date")
def nice_date(day):  # 2026-12-29 -> Tue, Dec 29 2026
    day = parse_date(day)
    return f"{day.strftime('%a, %b')} {day.day} {day.year}" if day else ""


app.jinja_env.filters["r_multiple"] = r_multiple


def chosen_period():  # Reads the week, month or year from the address. No period means every trade
    view = request.args.get("view", "total")
    if view not in ("week", "month", "year"):
        return "total", None
    day = parse_date(request.args.get("day", ""))
    if day is None or not 2000 <= day.year <= 2100:
        day = date.today()
    return view, get_period(view, day)


def trades_in(period):
    trades_list = load_trades()
    if period:
        return trades_between(trades_list, period["first"], period["last"])
    return trades_list


# ---------- Pages for looking back ----------

@app.route("/")
def dashboard():
    view, period = chosen_period()
    trades_list = trades_in(period)
    mistakes = breakdown(trades_list, "mistake")
    return render_template(
        "dashboard.html",
        view=view,
        period=period,
        stats=get_stats(trades_list),
        chart=build_chart(trades_list),
        strategies=breakdown(trades_list, "strategy")[:6],
        mistakes=mistakes[::-1][:6],  # Most expensive first
        recent=newest_first(trades_list)[:6],
    )


@app.route("/reports")
def reports():
    view, period = chosen_period()
    grouping = request.args.get("by", "strategy")
    if grouping not in GROUPINGS:
        grouping = "strategy"
    return render_template("reports.html", view=view, period=period, grouping=grouping,
                           groupings=GROUPINGS, rows=breakdown(trades_in(period), grouping))


@app.route("/calendar")
def calendar_page():
    trades_list = load_trades()

    # Open on the month of your newest trade, unless the address asks for another one
    dates = [d for d in (parse_date(t["date"]) for t in trades_list) if d]
    shown = max(dates) if dates else date.today()
    asked = parse_date(request.args.get("month", "") + "-01")
    if asked and 2000 <= asked.year <= 2100:
        shown = asked

    weeks, month_total = build_calendar(trades_list, load_notes(), shown.year, shown.month)
    month = get_period("month", shown)
    return render_template(
        "calendar.html",
        title=month["title"],
        weeks=weeks,
        month_total=month_total,
        previous=month["previous"].strftime("%Y-%m"),
        following=month["following"].strftime("%Y-%m"),
    )


@app.route("/day/<text>", methods=["GET", "POST"])
def day_page(text):
    day = parse_date(text)
    if day is None or not 1900 <= day.year <= 2200:
        abort(404)
    if request.method == "POST":
        save_note(day, request.form.get("note", ""))
        return redirect(url_for("day_page", text=day.isoformat(), saved=1))

    trades_list = trades_between(load_trades(), day, day)
    return render_template(
        "day.html",
        day=day,
        previous=day - timedelta(days=1),
        following=day + timedelta(days=1),
        trades=newest_first(trades_list),
        stats=get_stats(trades_list),
        note=load_notes().get(day.isoformat(), ""),
        saved="saved" in request.args,
    )


# ---------- Trades ----------

@app.route("/trades")
def trade_log():
    search = request.args.get("search", "")
    everything = load_trades()
    found = search_trades(everything, search)
    return render_template("trades.html", trades=newest_first(found), search=search,
                           stats=get_stats(found), any_trades=bool(everything))


def read_trade_form():  # Checks what was typed. Returns the trade and a list of problems
    typed = {name: request.form.get(name, "").strip()
             for name in ("symbol", "pnl", "strategy", "date", "time", "side",
                          "size", "entry", "exit", "risk", "note")}
    errors = []

    def number(name, label, required=False, above_zero=False):
        if not typed[name] and not required:
            return None
        try:
            value = float(typed[name])
        except ValueError:
            value = math.nan
        if not math.isfinite(value):
            errors.append(f"{label} must be a number, like 100 or 25.5")
            return None
        if above_zero and value <= 0:
            errors.append(f"{label} must be more than 0.")
            return None
        return value

    if not typed["symbol"]:
        errors.append("Enter a symbol.")
    if not typed["strategy"]:
        errors.append("Enter a strategy.")
    pnl = number("pnl", "P&L", required=True)

    day = parse_date(typed["date"])
    if day is None:
        errors.append("Pick a valid date.")

    if typed["time"]:
        try:
            typed["time"] = datetime.strptime(typed["time"][:5], "%H:%M").strftime("%H:%M")
        except ValueError:
            errors.append("Time must look like 09:30.")

    # Ticked mistakes plus the ones typed by hand, without repeats
    mistakes = []
    for name in request.form.getlist("mistakes") + request.form.get("other_mistakes", "").split(","):
        name = name.strip()
        if name and name.lower() not in [mistake.lower() for mistake in mistakes]:
            mistakes.append(name)

    trade = {
        "symbol": typed["symbol"].upper(),
        "pnl": pnl,
        "strategy": typed["strategy"],
        "date": day.isoformat() if day else typed["date"],
        "time": typed["time"],
        "side": typed["side"] if typed["side"] in ("Long", "Short") else "",
        "size": number("size", "Size", above_zero=True),
        "entry": number("entry", "Entry price"),
        "exit": number("exit", "Exit price"),
        "risk": number("risk", "Risk", above_zero=True),
        "mistakes": mistakes,
        "note": typed["note"],
    }
    if errors:  # Put back exactly what was typed, so nothing has to be entered again
        return {**typed, "mistakes": mistakes}, errors
    return trade, errors


def show_trade_form(trade, errors, trades_list, editing):
    # Offer the common mistakes and any you have used before
    choices = list(COMMON_MISTAKES)
    used = [name for old in trades_list for name in old.get("mistakes", [])]
    for name in used + trade.get("mistakes", []):
        if name.lower() not in [choice.lower() for choice in choices]:
            choices.append(name)
    ticked = [name.lower() for name in trade.get("mistakes", [])]
    return render_template(
        "trade_form.html", trade=trade, errors=errors, editing=editing,
        choices=choices, ticked=ticked,
        strategies=[row["name"] for row in breakdown(trades_list, "strategy")],
    )


@app.route("/add", methods=["GET", "POST"])  # GET shows the form, POST saves it
def add_trade():
    trades_list = load_trades()
    day = parse_date(request.args.get("date", "")) or date.today()
    trade, errors = {"date": day.isoformat()}, []

    if request.method == "POST":
        trade, errors = read_trade_form()
        if not errors:
            trades_list.append({"id": new_id(), **trade})
            save_trades(trades_list)
            return redirect(url_for("trade_log"))
    return show_trade_form(trade, errors, trades_list, editing=None)


@app.route("/trade/<trade_id>", methods=["GET", "POST"])
def edit_trade(trade_id):
    trades_list = load_trades()
    saved_trade = find_trade(trades_list, trade_id)
    if saved_trade is None:
        abort(404)
    trade, errors = saved_trade, []

    if request.method == "POST":
        trade, errors = read_trade_form()
        if not errors:
            saved_trade.update(trade)
            save_trades(trades_list)
            return redirect(url_for("trade_log"))
    return show_trade_form(trade, errors, trades_list, editing=trade_id)


@app.route("/trade/<trade_id>/delete", methods=["POST"])
def delete_trade(trade_id):
    trades_list = load_trades()
    trade = find_trade(trades_list, trade_id)
    if trade is None:
        abort(404)
    trades_list.remove(trade)
    save_trades(trades_list)
    return redirect(url_for("trade_log"))


# ---------- Importing from a broker ----------

COLUMN_LABELS = {"symbol": "Symbol", "pnl": "P&L", "date": "Date closed", "time": "Time", "side": "Side",
                 "size": "Size", "entry": "Entry price", "exit": "Exit price", "fees": "Fees",
                 "commission": "Commission", "swap": "Swap or funding", "strategy": "Strategy"}


def show_import_start(error=None, code=200):
    return render_template("import.html", error=error, imports=past_imports(load_trades()),
                           done=request.args.get("done")), code


@app.errorhandler(413)
def file_too_big(error):
    return show_import_start("That file is bigger than 10 MB. Export a shorter time and try again.", 413)


@app.route("/import", methods=["GET", "POST"])
def import_page():  # First you pick a file, then you check the preview, then the trades are saved
    if request.method == "GET":
        return show_import_start()

    # The first time the file is uploaded. After that the preview page sends its text back
    first_time = "text" not in request.form
    try:
        if first_time:
            upload = request.files.get("file")
            if not upload or not upload.filename:
                raise FileProblem("Choose a CSV file first.")
            text, file_name = decode_file(upload.read()), upload.filename[:80]
        else:
            text, file_name = request.form["text"], request.form.get("file_name", "")[:80]
        headers, rows, kind = read_table(text)
    except FileProblem as problem:
        return show_import_start(str(problem))

    if first_time:
        columns = guess_columns(headers, rows)
    else:
        columns = {}
        for field in KNOWN_NAMES:
            picked = request.form.get(f"column_{field}", "")
            columns[field] = int(picked) if picked.isdecimal() and int(picked) < len(headers) else None
    order = request.form.get("order", "")
    if order not in ("month", "day"):
        order = ""
    strategy = request.form.get("strategy", "").strip()
    symbol = request.form.get("symbol", "").strip()
    skip_zero = "skip_zero" in request.form

    missing = [COLUMN_LABELS[field] for field in ("symbol", "pnl", "date")
               if columns[field] is None and not (field == "symbol" and symbol)]
    trades_list = load_trades()
    result, fresh, known = None, [], []
    if not missing:
        result = build_trades(headers, rows, columns, order or None, strategy, symbol, skip_zero)
        fresh, known = split_known(result["trades"], trades_list)

    # Only save exactly what the preview showed. If you changed something, show the preview again
    checked = json.dumps([columns, order, strategy, symbol, skip_zero])
    wants_import = request.form.get("action") == "import"
    if wants_import and fresh and request.form.get("checked") == checked:
        info = {"id": new_id(), "file": file_name, "when": datetime.now().isoformat(sep=" ", timespec="seconds")}
        for trade in fresh:
            trade["import"] = info
        save_trades(trades_list + fresh)
        return redirect(url_for("import_page", done=info["id"]))

    return render_template(
        "import_preview.html", text=text, file_name=file_name, kind=kind, headers=headers, columns=columns,
        labels=COLUMN_LABELS, order=order, strategy=strategy, symbol=symbol, skip_zero=skip_zero,
        missing=missing, result=result, fresh=newest_first(fresh), known=known,
        total=sum(trade["pnl"] for trade in fresh), checked=checked, changed=wants_import,
    )


@app.route("/import/<import_id>/undo", methods=["POST"])
def undo_import(import_id):  # Removes every trade that came from one import
    trades_list = load_trades()
    kept = [trade for trade in trades_list if (trade.get("import") or {}).get("id") != import_id]
    if len(kept) == len(trades_list):
        abort(404)
    save_trades(kept)
    return redirect(url_for("import_page"))


@app.route("/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        save_name(request.form.get("name", ""))
        return redirect(url_for("dashboard"))
    return render_template("settings.html")


if __name__ == "__main__":
    app.run(debug=False)  # Set to True only while you are changing the code
