import csv
import io
import json
import math
import os
import socket
import sys
import threading
import webbrowser
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from flask import Flask, Response, abort, redirect, render_template, request, send_file, send_from_directory, url_for

import rules
from backtest import (ACCOUNTS, BIGGEST_PRICES, CONTRACTS, MARKETS, SECOND_CHART, SIZES, STARTS, PriceProblem,
                      account_balance, clean_account, delete_practice_trade, delete_prices, delete_session, find_session, list_prices, load_prices,
                      load_sessions, new_session, read_price_uploads, save_drawings, save_progress,
                      session_results, smallest_size, start_account)
from backup import BIGGEST_BACKUP, BackupProblem, make_backup, restore_backup
from importer import (BIGGEST, KNOWN_NAMES, FileProblem, build_trades, guess_columns, import_kind, past_imports,
                      read_files, split_known)
from journal_data import (DamagedFile, SCREENSHOT_NAME, SCREENSHOTS_FOLDER, build_calendar, build_chart, clear_journal,
                          delete_screenshots, find_trade, forget_deleted, get_period, load_deleted, load_name,
                          load_notes, load_rules, load_trades, new_id, newest_first, parse_date, picture_type,
                          restore_deleted, save_name, save_note, save_screenshot, save_trades,
                          screenshot_names, search_trades, tidy, trades_between)
from stats import (GROUPINGS, breakdown, dashboard_numbers, filter_trades, get_stats, journal_score, r_multiple,
                   stand_outs)

app = Flask(__name__)

# Files can be 10 MB together, which is far more than years of trades. The preview page
# sends back a bit more than that, so the limit for a whole page is higher
app.config["MAX_CONTENT_LENGTH"] = 4 * BIGGEST
app.config["MAX_FORM_MEMORY_SIZE"] = app.config["MAX_CONTENT_LENGTH"]

# Shown on the trade form, together with any others you have used before
COMMON_MISTAKES = ["Chased entry", "No stop loss", "Moved stop loss", "Too much size",
                   "Exited too early", "Held too long", "Revenge trade", "Not in my plan"]


# What one point is worth for one contract, so the trade form can work out your P&L
POINTS = {**{symbol: contract["point"] for symbol, contract in CONTRACTS.items()}, "GC": 100, "MGC": 10, "CL": 1000, "MCL": 100}


# ---------- Things every page can use ----------

@app.before_request  # Stops other websites from quietly sending changes to your journal
def only_from_this_site():
    origin = request.headers.get("Origin")
    if request.method == "POST" and origin and urlsplit(origin).netloc != request.host:
        abort(403)


@app.url_defaults  # Adds the time a file was last changed, so your browser never keeps an old look or script
def add_version(endpoint, values):
    if endpoint == "static" and "filename" in values:
        try:
            values["v"] = int(os.path.getmtime(os.path.join(app.static_folder, values["filename"])))
        except OSError:
            pass


@app.context_processor  # Makes journal_name available on every page
def add_journal_name():
    return {"journal_name": load_name()}


@app.template_filter("money")
def money(value):  # 290 -> +$290.00, -10 -> -$10.00, 0 -> $0.00
    value = round(value, 2)
    if value > 0:
        return f"+${value:,.2f}"
    if value < 0:
        return f"-${abs(value):,.2f}"
    return "$0.00"


@app.template_filter("short_money")
def short_money(value):  # For small spaces: 188.63 -> +$189, -37.5 -> -$37.50, 1050 -> +$1.05K
    size = abs(round(value, 2))
    for limit, letter in ((999_995, "M"), (999.5, "K")):
        if size >= limit:
            text = f"{size / (1_000_000 if letter == 'M' else 1_000):.2f}".rstrip("0").rstrip(".") + letter
            break
    else:
        text = f"{size:.0f}" if size >= 100 else f"{size:.2f}".removesuffix(".00")
    sign = "+" if value > 0 else "-" if value < 0 else ""
    return f"{sign if size else ''}${text}"


@app.template_filter("tone")
def tone(value):  # Which colour class to use in style.css
    value = round(value, 2)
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


def asked_month():  # The month in the address, like ?month=2026-12, or None
    day = parse_date(request.args.get("month", "") + "-01")
    return day if day and 2000 <= day.year <= 2100 else None


def newest_day(trades_list):  # The day of your newest trade, or today if there are none
    return max((d for d in (parse_date(t["date"]) for t in trades_list) if d), default=date.today())


def month_calendar(trades_list, day):  # Everything the calendar of one month needs
    weeks, total = build_calendar(trades_list, load_notes(), day.year, day.month)
    month = get_period("month", day)
    return {"title": month["title"], "weeks": weeks, "total": total,
            "active": sum(week["active"] for week in weeks),
            "previous": month["previous"], "following": month["following"]}


# ---------- Pages for looking back ----------

@app.route("/")
def dashboard():
    view, period = chosen_period()
    everything = load_trades()
    if not everything:
        return render_template("welcome.html")
    trades_list = trades_in(period)
    today = rules.day_rules(date.today(), everything)
    mistakes = breakdown(trades_list, "mistake")

    # The calendar always shows a whole month: the one you picked, or the newest one with trades
    if view == "month":
        shown = period["first"]
    elif period and not trades_list:
        shown = period["first"]
    else:
        shown = newest_day(trades_list)
    shown = asked_month() or shown

    return render_template(
        "dashboard.html",
        view=view,
        period=period,
        stats=get_stats(trades_list),
        numbers=dashboard_numbers(trades_list),
        score=journal_score(trades_list),
        month=month_calendar(everything, shown),
        today=today,
        rule_streak=rules.progress(everything)["streak"] if today["total"] else 0,
        chart=build_chart(trades_list),
        weekdays=breakdown(trades_list, "weekday"),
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
    trades_list = trades_in(period)
    return render_template("reports.html", view=view, period=period, grouping=grouping, groupings=GROUPINGS,
                           rows=breakdown(trades_list, grouping), stand_outs=stand_outs(trades_list))


@app.route("/calendar")
def calendar_page():
    trades_list = load_trades()
    return render_template("calendar.html", month=month_calendar(trades_list, asked_month() or newest_day(trades_list)))


@app.route("/day/<text>", methods=["GET", "POST"])
def day_page(text):
    day = parse_date(text)
    if day is None or not 1900 <= day.year <= 2200:
        abort(404)
    if request.method == "POST":
        save_note(day, request.form.get("note", ""))
        return redirect(url_for("day_page", text=day.isoformat(), saved=1))

    everything = load_trades()
    trades_list = trades_between(everything, day, day)
    return render_template(
        "day.html",
        day=day,
        previous=day - timedelta(days=1),
        following=day + timedelta(days=1),
        trades=newest_first(trades_list),
        stats=get_stats(trades_list),
        note=load_notes().get(day.isoformat(), ""),
        saved="saved" in request.args,
        checklist=rules.day_rules(day, everything) if day <= date.today() else None,
    )


# ---------- Rules ----------

@app.route("/rules", methods=["GET", "POST"])
def rules_page():
    errors, trades_list = [], load_trades()
    typed = load_rules()
    typed["text"] = "\n".join(typed["rules"])
    if request.method == "POST":
        typed = {name: request.form.get(name, "").strip() for name in ("text", "max_loss", "max_trades")}
        limits = {}
        for name, label in (("max_loss", "The most you want to lose"), ("max_trades", "The most trades")):
            try:
                limits[name] = abs(float(typed[name].replace(",", "").replace("$", ""))) or None if typed[name] else None
            except ValueError:
                limits[name] = math.nan
            if limits[name] and not limits[name] < 1e12:
                errors.append(f"{label} must be a number, like 3.")
        if not errors:
            if limits["max_trades"]:
                limits["max_trades"] = max(1, round(limits["max_trades"]))
            rules.change_rules(typed["text"], **limits)
            return redirect(url_for("rules_page"))
    return render_template("rules.html", checklist=rules.day_rules(date.today(), trades_list), typed=typed, errors=errors,
                           progress=rules.progress(trades_list), ideas=rules.IDEAS, most=rules.MOST_RULES)


@app.route("/rules/<text>", methods=["POST"])
def tick_rules(text):  # Saves the checklist of one day. The page sends this each time you tick something
    day = parse_date(text)
    if day is None or not date(2000, 1, 1) <= day <= date.today():
        abort(404)
    rules.tick_rules(day, request.form.getlist("kept"))
    if request.headers.get("X-Quiet"):  # Sent in the background, so the page stays where it is
        trades_list = load_trades()
        checklist = rules.day_rules(day, trades_list)
        return {"kept": checklist["kept"], "total": checklist["total"], "streak": rules.progress(trades_list)["streak"]}
    return redirect(url_for("day_page", text=day.isoformat()))


# ---------- Trades ----------

RESULTS = {"win": lambda pnl: pnl > 0, "loss": lambda pnl: pnl < 0, "even": lambda pnl: pnl == 0}


def find_trades(everything):  # The trades that match the search and filters in the address, and those filters
    chosen = {name: request.args.get(name, "").strip() for name in ("search", "result", "first", "last", *GROUPINGS)}
    found = filter_trades(everything, {name: chosen[name] for name in GROUPINGS})
    found = search_trades(found, chosen["search"])
    if chosen["result"] in RESULTS:
        found = [trade for trade in found if RESULTS[chosen["result"]](trade["pnl"])]
    first, last = parse_date(chosen["first"]), parse_date(chosen["last"])
    if first or last:
        found = trades_between(found, first or date.min, last or date.max)
    return newest_first(found), {name: value for name, value in chosen.items() if value}


@app.route("/trades")
def trade_log():
    everything = load_trades()
    found, chosen = find_trades(everything)
    options = {name: sorted((row["name"] for row in breakdown(everything, name)), key=str.lower)
               for name in ("symbol", "strategy", "side", "mistake")}
    return render_template("trades.html", trades=found, chosen=chosen, options=options, groupings=GROUPINGS,
                           stats=get_stats(found), all_count=len(everything), deleted=load_deleted(),
                           mistakes=mistake_choices(everything), here=url_for("trade_log", **chosen))


@app.route("/trades/change", methods=["POST"])
def change_trades():  # The bar that shows up when you tick trades in the list
    everything = load_trades()
    ids = set(request.form.get("ids", "").split(","))
    picked = [trade for trade in everything if trade["id"] in ids]
    action, value = request.form.get("action"), request.form.get(request.form.get("action", ""), "").strip()
    if action == "delete" and picked:
        save_trades([trade for trade in everything if trade["id"] not in ids])
        delete_screenshots(screenshot_names(picked))
    elif action == "strategy" and value:
        for trade in picked:
            trade["strategy"] = value
        save_trades(everything)
    elif action == "mistake" and value:
        for trade in picked:
            if value.lower() not in [name.lower() for name in trade.get("mistakes", [])]:
                trade["mistakes"] = trade.get("mistakes", []) + [value]
        save_trades(everything)
    return go_back()


@app.route("/trades.csv")
def trades_file():  # Your trades for Excel or Google Sheets
    def cell(value):  # Text that starts like a formula gets a ' in front, so a spreadsheet doesn't run it
        return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value

    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow(["Date", "Time", "Symbol", "Side", "Size", "Entry", "Exit", "Risk", "P&L", "Strategy", "Mistakes", "Note"])
    for trade in newest_first(load_trades()):
        row = [trade.get(name) for name in ("date", "time", "symbol", "side", "size", "entry", "exit", "risk", "pnl", "strategy")]
        writer.writerow([cell(value) for value in (*row, ", ".join(trade.get("mistakes", [])), trade.get("note"))])
    return Response("\ufeff" + text.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=trades-{date.today()}.csv"})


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
        errors.append("Pick a valid date, with a year like 2026.")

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


def read_screenshots():  # The pictures that were sent with a form, and a list of problems
    pictures, errors = [], []
    for file in request.files.getlist("screenshots"):
        data = file.read()
        if not data:
            continue
        if len(data) > BIGGEST:
            errors.append(f"{file.filename} is bigger than 10 MB.")
        elif picture_type(data) is None:
            errors.append(f"{file.filename} isn't a picture that works here. Use PNG, JPG, WebP or GIF.")
        else:
            pictures.append(data)
    return pictures, errors


def page_before():  # The page you came from, but only ever a page of this journal
    back = request.values.get("back", "")
    return back if back.startswith(("/trades", "/day/")) else url_for("trade_log")


def go_back():
    return redirect(page_before())


def mistake_choices(trades_list):  # The common mistakes and any you have used before
    choices = list(COMMON_MISTAKES)
    for name in [name for trade in trades_list for name in trade.get("mistakes", [])]:
        if name.lower() not in [choice.lower() for choice in choices]:
            choices.append(name)
    return choices


def show_trade_form(trade, errors, trades_list, editing, screenshots=()):
    choices = mistake_choices(trades_list + [trade])
    ticked = [name.lower() for name in trade.get("mistakes", [])]
    return render_template(
        "trade_form.html", trade=trade, errors=errors, editing=editing, back=page_before(),
        choices=choices, ticked=ticked, screenshots=screenshots, points=POINTS, added="added" in request.args,
        symbols=[row["name"] for row in breakdown(trades_list, "symbol")],
        strategies=[row["name"] for row in breakdown(trades_list, "strategy")],
    )


@app.route("/add", methods=["GET", "POST"])  # GET shows the form, POST saves it
def add_trade():
    trades_list = load_trades()
    day = parse_date(request.args.get("date", "")) or date.today()
    # "Save and add another" keeps the symbol and strategy, so you only type what is different
    trade, errors = {"date": day.isoformat(), "symbol": request.args.get("symbol", ""), "strategy": request.args.get("strategy", "")}, []

    if request.method == "POST":
        trade, errors = read_trade_form()
        pictures, picture_errors = read_screenshots()
        errors += picture_errors
        if not errors:
            trade["screenshots"] = [save_screenshot(data) for data in pictures]
            trades_list.append({"id": new_id(), **trade})
            save_trades(trades_list)
            if request.form.get("again"):
                return redirect(url_for("add_trade", date=trade["date"], symbol=trade["symbol"], strategy=trade["strategy"], added=1))
            return redirect(url_for("trade_log"))
        if pictures:
            errors.append("Add your screenshots again before you save.")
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
        pictures, picture_errors = read_screenshots()
        errors += picture_errors
        if not errors:  # Saves the changes and returns to the list you came from
            removed = [name for name in saved_trade.get("screenshots", [])
                       if name in request.form.getlist("remove_screenshots")]
            kept = [name for name in saved_trade.get("screenshots", []) if name not in removed]
            saved_trade.update(trade)
            saved_trade["screenshots"] = kept + [save_screenshot(data) for data in pictures]
            save_trades(trades_list)
            delete_screenshots(removed)
            return go_back()
        if pictures:
            errors.append("Add your screenshots again before you save.")
    return show_trade_form(trade, errors, trades_list, editing=trade_id,
                           screenshots=saved_trade.get("screenshots", []))


@app.route("/trade/<trade_id>/screenshots", methods=["POST"])
def change_screenshots(trade_id):  # "Add chart", "Replace" and "Remove" in the list of trades
    trades_list = load_trades()
    trade = find_trade(trades_list, trade_id)
    if trade is None:
        abort(404)
    pictures, errors = read_screenshots()
    if errors:
        return render_template("problem.html", errors=errors), 400

    names = trade.get("screenshots", [])
    old = request.form.get("remove")
    if pictures:  # An old picture is only replaced when there is a new one to take its place
        old = request.form.get("replace")
    place = names.index(old) if old in names else len(names)
    trade["screenshots"] = names[:place] + [save_screenshot(data) for data in pictures] + names[place + 1:]
    if trade["screenshots"] != names:
        save_trades(trades_list)
        delete_screenshots([name for name in names if name not in trade["screenshots"]])
    return go_back()


@app.route("/screenshots/<name>")
def screenshot(name):
    if not SCREENSHOT_NAME.fullmatch(name):
        abort(404)
    picture = send_from_directory(SCREENSHOTS_FOLDER, name, max_age=31536000)
    picture.headers["X-Content-Type-Options"] = "nosniff"
    return picture


@app.route("/trade/<trade_id>/delete", methods=["POST"])
def delete_trade(trade_id):
    trades_list = load_trades()
    trade = find_trade(trades_list, trade_id)
    if trade is None:
        abort(404)
    trades_list.remove(trade)
    save_trades(trades_list)
    delete_screenshots(trade.get("screenshots", []))
    return go_back()


@app.route("/clear", methods=["POST"])
def clear():  # "Delete all trades" on the Trades page and "Reset journal" in Settings
    everything = request.form.get("what") == "everything"
    clear_journal(everything)
    return redirect(url_for("settings" if everything else "trade_log"))


@app.route("/restore", methods=["POST"])
def restore():
    if request.form.get("action") == "forget":
        forget_deleted()
    else:
        restore_deleted()
    return redirect(url_for("settings" if request.form.get("back") == "settings" else "trade_log"))


# ---------- Importing from a broker ----------

COLUMN_LABELS = {"symbol": "Symbol", "pnl": "P&L", "date": "Date closed", "time": "Time", "side": "Side",
                 "size": "Size", "entry": "Entry price", "exit": "Exit price", "fees": "Fees",
                 "commission": "Commission", "swap": "Swap or funding", "strategy": "Strategy"}


def show_import_start(error=None, code=200):
    return render_template("import.html", error=error, imports=past_imports(load_trades()),
                           done=request.args.get("done")), code


@app.errorhandler(DamagedFile)
def file_is_damaged(problem):
    return render_template("problem.html", errors=[
        f"The file {problem} in your journal folder is damaged, so it can't be read. Nothing in it was changed.",
        "Move that file to another folder. Then open Settings and put back your last backup."]), 500


@app.errorhandler(500)
def something_broke(error):
    return render_template("problem.html", errors=[
        "Something went wrong in the journal. Your saved trades are still there.",
        "Go back and try again. If it keeps happening, the black window of the journal shows what went wrong."]), 500


@app.errorhandler(413)
def file_too_big(error):
    if request.path == "/backup":
        return show_settings("That file is too big to be a backup of this journal."), 413
    if request.path.startswith("/backtest"):
        return show_backtest(errors=["That's more than 200 MB. Add fewer files at a time, or a shorter time."]), 413
    if not request.path.startswith("/import"):
        return render_template("problem.html", errors=["Those pictures are too big together. Add fewer at a time."]), 413
    return show_import_start("That's more than 10 MB. Choose fewer files, or export a shorter time.", 413)


@app.route("/import", methods=["GET", "POST"])
def import_page():  # First you pick your files, then you check the preview, then the trades are saved
    if request.method == "GET":
        return show_import_start()

    # The first time the files are uploaded. After that the preview page sends back what was read
    first_time = "table" not in request.form
    try:
        if first_time:
            uploads = [(file.filename, file.read()) for file in request.files.getlist("file") if file.filename]
            if not uploads:
                raise FileProblem("Choose a CSV file first.")
            if sum(len(data) for _, data in uploads) > BIGGEST:
                raise FileProblem("That's more than 10 MB. Choose fewer files, or export a shorter time.")
            headers, rows, kind, notes, files = read_files(uploads)
            table = json.dumps([headers, rows, kind, notes, files])
        else:
            table = request.form["table"]
            try:
                headers, rows, kind, notes, files = json.loads(table)
            except ValueError:
                raise FileProblem("The preview got lost on the way. Choose your files again.")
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
    result, fresh, known, overlap = None, [], [], []
    if not missing:
        result = build_trades(headers, rows, columns, order or None, strategy, symbol, skip_zero)
        fresh, known = split_known(result["trades"], trades_list, kind)
        # Another kind of file may split trades up differently, so point out days that already have imports
        days = {trade["date"] for trade in fresh}
        overlap = sorted({trade["date"] for trade in trades_list
                          if trade.get("import") and import_kind(trade) != kind and trade["date"] in days})

    # Only save exactly what the preview showed. If you changed something, show the preview again
    checked = json.dumps([columns, order, strategy, symbol, skip_zero])
    wants_import = request.form.get("action") == "import"
    if wants_import and fresh and request.form.get("checked") == checked:
        used = [file["name"] for file in files if file["used"]]
        file_name = used[0] + (f" and {len(used) - 1} more" if len(used) > 1 else "")
        info = {"id": new_id(), "file": file_name, "kind": kind, "when": datetime.now().isoformat(sep=" ", timespec="seconds")}
        for trade in fresh:
            trade["import"] = info
        save_trades(trades_list + fresh)
        return redirect(url_for("import_page", done=info["id"]))

    return render_template(
        "import_preview.html", table=table, files=files, notes=notes, overlap=overlap, kind=kind, headers=headers, columns=columns,
        labels=COLUMN_LABELS, order=order, strategy=strategy, symbol=symbol, skip_zero=skip_zero,
        missing=missing, result=result, fresh=newest_first(fresh), known=known,
        total=tidy(sum(trade["pnl"] for trade in fresh)), checked=checked, changed=wants_import,
    )


@app.route("/import/<import_id>/undo", methods=["POST"])
def undo_import(import_id):  # Removes every trade that came from one import
    trades_list = load_trades()
    kept = [trade for trade in trades_list if (trade.get("import") or {}).get("id") != import_id]
    if len(kept) == len(trades_list):
        abort(404)
    save_trades(kept)
    delete_screenshots(sorted(set(screenshot_names(trades_list)) - set(screenshot_names(kept))))
    return redirect(url_for("import_page"))


# ---------- Backtesting ----------

def show_backtest(saved=(), errors=()):
    prices = list_prices()
    rows = [{**session, "stats": session_results(session), "balance": account_balance(session)} for session in reversed(load_sessions())]
    return render_template("backtest.html", prices=prices, sessions=rows, contracts=CONTRACTS, markets=MARKETS,
                           have={row["market"] for row in prices}, accounts=ACCOUNTS, saved=saved, errors=errors, typed=request.form)


@app.route("/backtest")
def backtest():
    return show_backtest()


@app.route("/backtest/prices", methods=["POST"])
def add_prices():
    request.max_content_length = BIGGEST_PRICES  # Price files are much bigger than anything else you add
    uploads = [(file.filename, file.stream) for file in request.files.getlist("files") if file.filename]
    picked = request.form.get("contract")
    if not uploads:
        return show_backtest(errors=["Choose a price file first."])
    saved, errors = read_price_uploads(uploads, picked if picked in CONTRACTS else None)
    return show_backtest(saved, errors)


@app.route("/backtest/prices/<market>/<int:size>")
def prices(market, size):  # The replay page asks for a few days at a time
    if market not in MARKETS or size not in SIZES:
        abort(404)
    days = {name: parse_date(request.args.get(name, "")) for name in ("until", "after", "before")}
    days = {name: day.isoformat() for name, day in days.items() if day}
    if len(days) != 1:
        abort(400)
    return load_prices(market, size, count=max(1, min(request.args.get("count", 5, int), 60)), **days)


@app.route("/backtest/prices/<market>/<int:size>/delete", methods=["POST"])
def remove_prices(market, size):
    if market not in MARKETS or size not in SIZES:
        abort(404)
    delete_prices(market, size)
    return redirect(url_for("backtest"))


@app.route("/backtest/new", methods=["POST"])
def start_backtest():
    contract, start = request.form.get("contract"), request.form.get("start")
    day = None if request.form.get("day") == "random" else parse_date(request.form.get("date", ""))
    account = request.form.get("account", "")
    errors = []
    if contract not in CONTRACTS or start not in STARTS or account and account not in ACCOUNTS:
        abort(400)
    if day is None and request.form.get("day") != "random":
        errors.append("Pick a day to start on.")
    try:
        fees = float(request.form.get("fees") or 0)
    except ValueError:
        fees = math.nan
    if not 0 <= fees <= 1000:
        errors.append("Fees must be a number, like 1.24")
    if not errors:
        try:
            session = new_session(request.form.get("name", "").strip()[:60], contract, day, start, fees,
                                  clean_account(ACCOUNTS[account]) if account else None)
            return redirect(url_for("replay", session_id=session["id"]))
        except PriceProblem as problem:
            errors.append(str(problem))
    return show_backtest(errors=errors)


@app.route("/backtest/<session_id>")
def replay(session_id):
    session = find_session(session_id)
    if session is None:
        abort(404)
    contract = CONTRACTS[session["contract"]]
    others = [{"market": market, "name": MARKETS[market], "size": smallest_size(market)}
              for market in MARKETS if market != contract["prices"] and smallest_size(market)]
    # Older sessions don't have everything in the first line yet
    setup = {"part": None, "order": None, "drawings": [], "account": None, "account_from": 0, "status": "", **session,
             "per_mini": 10 if session["contract"].startswith("M") else 1,  # 10 micros count as 1 big contract
             "market": contract["prices"], "point": contract["point"], "tick": contract["tick"],
             "others": others, "accounts": ACCOUNTS, "second": SECOND_CHART[contract["prices"]]}
    return render_template("replay.html", session=session, contract=contract, setup=setup, others=others, accounts=ACCOUNTS,
                           stats=session_results(session), trades=session["trades"][::-1])


@app.route("/backtest/<session_id>/save", methods=["POST"])
def save_backtest(session_id):  # Sends back the new results, so the page can show them right away
    try:
        session = save_progress(session_id, request.get_json(silent=True) or {})
    except (ValueError, KeyError, TypeError, OverflowError):
        abort(400)
    if session is None:
        abort(404)
    return render_template("replay_results.html", session=session, stats=session_results(session),
                           trades=session["trades"][::-1])


@app.route("/backtest/<session_id>/drawings", methods=["POST"])
def save_chart_drawings(session_id):
    try:
        session = save_drawings(session_id, request.get_json(silent=True))
    except (ValueError, KeyError, TypeError):
        abort(400)
    if session is None:
        abort(404)
    return "", 204


@app.route("/backtest/<session_id>/account", methods=["POST"])
def new_account(session_id):
    try:
        session = start_account(session_id, (request.get_json(silent=True) or {})["account"])
    except (ValueError, KeyError, TypeError, AttributeError):
        abort(400)
    if session is None:
        abort(404)
    return "", 204


@app.route("/backtest/<session_id>/delete", methods=["POST"])
def remove_backtest(session_id):
    delete_session(session_id)
    return redirect(url_for("backtest"))


@app.route("/backtest/<session_id>/trades/<trade_id>/delete", methods=["POST"])
def remove_practice_trade(session_id, trade_id):
    if delete_practice_trade(session_id, trade_id) is None:
        abort(404)
    return redirect(url_for("replay", session_id=session_id, _anchor="results"))


# ---------- Settings and backup ----------

def show_settings(problem=None):
    done = {name: request.args.get(name, 0, int) for name in ("trades", "notes", "sessions")} if "back" in request.args else None
    return render_template("settings.html", trade_count=len(load_trades()), note_count=len(load_notes()),
                           deleted=load_deleted(), problem=problem, done=done)


@app.route("/backup", methods=["GET", "POST"])  # GET downloads your backup, POST puts one back
def backup():
    if request.method == "GET":
        return send_file(make_backup(), mimetype="application/zip", as_attachment=True, max_age=0,
                         download_name=f"journal-backup-{date.today()}.zip")
    request.max_content_length = BIGGEST_BACKUP
    file = request.files.get("file")
    if not file or not file.filename:
        return show_settings("Choose your backup file first."), 400
    try:
        added = restore_backup(file.stream)
    except BackupProblem as problem:
        return show_settings(str(problem)), 400
    return redirect(url_for("settings", back=1, **added))


@app.route("/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        save_name(request.form.get("name", ""))
        return redirect(url_for("dashboard"))
    return show_settings()


def already_running():  # So a second double-click only opens the page
    with socket.socket() as test:
        test.settimeout(1)
        return test.connect_ex(("127.0.0.1", 5000)) == 0


if __name__ == "__main__":
    if "--open" in sys.argv:  # "Start Journal.bat" uses this to open your browser too
        address = "http://127.0.0.1:5000"
        if already_running():
            webbrowser.open(address)
            sys.exit()
        threading.Timer(1.5, webbrowser.open, [address]).start()
    app.run(debug=False)  # Set to True only while you are changing the code
