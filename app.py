import json
import math
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from flask import Flask, abort, redirect, render_template, request, send_from_directory, url_for

from importer import (BIGGEST, KNOWN_NAMES, FileProblem, build_trades, guess_columns, import_kind, past_imports,
                      read_files, split_known)
from journal_data import (SCREENSHOT_NAME, SCREENSHOTS_FOLDER, build_calendar, build_chart, clear_journal,
                          delete_screenshots, find_trade, forget_deleted, get_period, load_deleted, load_name,
                          load_notes, load_trades, new_id, newest_first, parse_date, picture_type,
                          restore_deleted, save_name, save_note, save_screenshot, save_trades,
                          screenshot_names, search_trades, trades_between)
from stats import GROUPINGS, breakdown, dashboard_numbers, get_stats, journal_score, r_multiple

app = Flask(__name__)

# Files can be 10 MB together, which is far more than years of trades. The preview page
# sends back a bit more than that, so the limit for a whole page is higher
app.config["MAX_CONTENT_LENGTH"] = 4 * BIGGEST
app.config["MAX_FORM_MEMORY_SIZE"] = app.config["MAX_CONTENT_LENGTH"]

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
    trades_list = trades_in(period)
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
        month=month_calendar(load_trades(), shown),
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
    return render_template("reports.html", view=view, period=period, grouping=grouping,
                           groupings=GROUPINGS, rows=breakdown(trades_in(period), grouping))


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
                           stats=get_stats(found), all_count=len(everything), deleted=load_deleted())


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


def go_back():  # Returns to the page a button was on, but only ever to a page of this journal
    back = request.form.get("back", "")
    return redirect(back if back.startswith(("/trades", "/day/")) else url_for("trade_log"))


def show_trade_form(trade, errors, trades_list, editing, screenshots=()):
    # Offer the common mistakes and any you have used before
    choices = list(COMMON_MISTAKES)
    used = [name for old in trades_list for name in old.get("mistakes", [])]
    for name in used + trade.get("mistakes", []):
        if name.lower() not in [choice.lower() for choice in choices]:
            choices.append(name)
    ticked = [name.lower() for name in trade.get("mistakes", [])]
    return render_template(
        "trade_form.html", trade=trade, errors=errors, editing=editing,
        choices=choices, ticked=ticked, screenshots=screenshots,
        strategies=[row["name"] for row in breakdown(trades_list, "strategy")],
    )


@app.route("/add", methods=["GET", "POST"])  # GET shows the form, POST saves it
def add_trade():
    trades_list = load_trades()
    day = parse_date(request.args.get("date", "")) or date.today()
    trade, errors = {"date": day.isoformat()}, []

    if request.method == "POST":
        trade, errors = read_trade_form()
        pictures, picture_errors = read_screenshots()
        errors += picture_errors
        if not errors:
            trade["screenshots"] = [save_screenshot(data) for data in pictures]
            trades_list.append({"id": new_id(), **trade})
            save_trades(trades_list)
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
        if not errors:
            removed = [name for name in saved_trade.get("screenshots", [])
                       if name in request.form.getlist("remove_screenshots")]
            kept = [name for name in saved_trade.get("screenshots", []) if name not in removed]
            saved_trade.update(trade)
            saved_trade["screenshots"] = kept + [save_screenshot(data) for data in pictures]
            save_trades(trades_list)
            delete_screenshots(removed)
            return redirect(url_for("trade_log"))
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


@app.errorhandler(413)
def file_too_big(error):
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
        total=sum(trade["pnl"] for trade in fresh), checked=checked, changed=wants_import,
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


@app.route("/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        save_name(request.form.get("name", ""))
        return redirect(url_for("dashboard"))
    return render_template("settings.html", trade_count=len(load_trades()), note_count=len(load_notes()),
                           deleted=load_deleted())


if __name__ == "__main__":
    app.run(debug=False)  # Set to True only while you are changing the code
