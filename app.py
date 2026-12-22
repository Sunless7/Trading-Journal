import math
from datetime import date

from flask import Flask, abort, redirect, render_template, request, url_for

from functions import (calculate_average_loss, calculate_average_win, calculate_profit_factor,
                       calculate_total_pnl, calculate_win_rate, count_trades)
from journal_data import (build_calendar, build_chart, load_name, load_trades, newest_first,
                          parse_date, save_name, save_trades, strategy_summary)

app = Flask(__name__)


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


def get_stats(trades_list):
    winning_trades, losing_trades = count_trades(trades_list)
    profit_factor = calculate_profit_factor(trades_list)

    if profit_factor is None:
        profit_factor_text = "N/A"
    elif math.isinf(profit_factor):
        profit_factor_text = "∞"
    else:
        profit_factor_text = f"{profit_factor:.2f}"

    return {
        "total_trades": len(trades_list),
        "winning_trades": winning_trades,
        "losing_trades": losing_trades,
        "win_rate": calculate_win_rate(winning_trades, len(trades_list)),
        "total_pnl": calculate_total_pnl(trades_list),
        "average_win": calculate_average_win(trades_list),
        "average_loss": calculate_average_loss(trades_list),
        "profit_factor": profit_factor_text,
    }


@app.route("/")
def dashboard():
    trades_list = load_trades()
    return render_template(
        "dashboard.html",
        stats=get_stats(trades_list),
        chart=build_chart(trades_list),
        strategies=strategy_summary(trades_list),
        recent=newest_first(trades_list)[:5],
    )


@app.route("/trades")
def trade_log():
    return render_template("trades.html", trades=newest_first(load_trades()))


@app.route("/add", methods=["GET", "POST"])  # GET shows the form, POST saves it
def add_trade():
    trades_list = load_trades()
    form = {"symbol": "", "pnl": "", "strategy": "", "date": date.today().isoformat()}
    errors = []

    if request.method == "POST":
        for name in form:
            form[name] = request.form.get(name, "").strip()

        if not form["symbol"]:
            errors.append("Enter a symbol.")
        if not form["strategy"]:
            errors.append("Enter a strategy.")

        try:
            pnl = float(form["pnl"])
            if not math.isfinite(pnl):
                raise ValueError
        except ValueError:
            errors.append("P&L must be a number, like 100 or -25.5")

        day = parse_date(form["date"])
        if day is None:
            errors.append("Pick a valid date.")

        if not errors:
            trades_list.append({
                "symbol": form["symbol"].upper(),
                "pnl": pnl,
                "strategy": form["strategy"],
                "date": day.isoformat(),
            })
            save_trades(trades_list)
            return redirect(url_for("trade_log"))

    return render_template("add.html", form=form, errors=errors,
                           strategies=[group["name"] for group in strategy_summary(trades_list)])


@app.route("/delete/<int:position>", methods=["POST"])
def delete_trade(position):
    trades_list = load_trades()
    # Only delete if the trade in that position is still the one you clicked
    if position >= len(trades_list) or request.form.get("check") != str(trades_list[position]):
        abort(409, "The trade list changed. Go back, refresh and try again.")
    trades_list.pop(position)
    save_trades(trades_list)
    return redirect(url_for("trade_log"))


@app.route("/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        save_name(request.form.get("name", ""))
        return redirect(url_for("dashboard"))
    return render_template("settings.html")


@app.route("/calendar")
def calendar_page():
    trades_list = load_trades()

    # Open on the month of your newest trade, unless the address asks for another one
    dates = [d for d in (parse_date(t["date"]) for t in trades_list) if d]
    shown = max(dates) if dates else date.today()
    asked = parse_date(request.args.get("month", "") + "-01")
    if asked and 2000 <= asked.year <= 2100:
        shown = asked

    weeks, month_total = build_calendar(trades_list, shown.year, shown.month)
    previous = (shown.year - 1, 12) if shown.month == 1 else (shown.year, shown.month - 1)
    following = (shown.year + 1, 1) if shown.month == 12 else (shown.year, shown.month + 1)

    return render_template(
        "calendar.html",
        title=shown.strftime("%B %Y"),
        weeks=weeks,
        month_total=month_total,
        previous=f"{previous[0]}-{previous[1]:02d}",
        following=f"{following[0]}-{following[1]:02d}",
    )


if __name__ == "__main__":
    app.run(debug=False)  # Set to True only while you are changing the code
