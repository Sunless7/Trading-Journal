# The newer stats. They build on the calculations in your own functions.py.
import math

from functions import (calculate_average_loss, calculate_average_win, calculate_profit_factor,
                       calculate_total_pnl, calculate_win_rate, count_trades)
from journal_data import parse_date, pnl_by_day

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# The ways the Reports page can group your trades
GROUPINGS = {
    "strategy": "Strategy",
    "symbol": "Symbol",
    "weekday": "Weekday",
    "hour": "Time of day",
    "side": "Long or short",
    "mistake": "Mistake",
}


def r_multiple(trade):  # Profit compared to what you risked: 2 means you made twice your risk
    if trade.get("risk"):
        return trade["pnl"] / trade["risk"]
    return None


def average_r(trades_list):  # Only counts trades where you filled in the risk
    values = [r_multiple(trade) for trade in trades_list if trade.get("risk")]
    return sum(values) / len(values) if values else None


def max_drawdown(trades_list):  # The biggest fall of your running total from a high point, day by day
    days = pnl_by_day(trades_list)
    total = peak = worst = 0
    for day in sorted(days):
        total += days[day]["pnl"]
        peak = max(peak, total)
        worst = min(worst, total - peak)
    return worst


def profit_factor_text(trades_list):
    profit_factor = calculate_profit_factor(trades_list)
    if profit_factor is None:
        return "N/A"
    if math.isinf(profit_factor):
        return "∞"
    return f"{profit_factor:.2f}"


def get_stats(trades_list):
    winning_trades, losing_trades = count_trades(trades_list)
    total_trades = len(trades_list)
    total_pnl = calculate_total_pnl(trades_list)
    days = pnl_by_day(trades_list)
    winning_days = sum(1 for info in days.values() if info["pnl"] > 0)

    return {
        "total_trades": total_trades,
        "winning_trades": winning_trades,
        "losing_trades": losing_trades,
        "win_rate": calculate_win_rate(winning_trades, total_trades),
        "total_pnl": total_pnl,
        "average_win": calculate_average_win(trades_list),
        "average_loss": calculate_average_loss(trades_list),
        "average_trade": total_pnl / total_trades if total_trades else 0,
        "profit_factor": profit_factor_text(trades_list),
        "average_r": average_r(trades_list),
        "max_drawdown": max_drawdown(trades_list),
        "winning_days": winning_days,
        "total_days": len(days),
        "day_win_rate": calculate_win_rate(winning_days, len(days)),
    }


def group_names(trade, grouping):  # Which group (or groups) a trade belongs to
    if grouping == "weekday":
        day = parse_date(trade["date"])
        return [WEEKDAYS[day.weekday()]] if day else []
    if grouping == "hour":
        hour = (trade.get("time") or "")[:2]
        return [f"{hour}:00 – {hour}:59"] if hour else []
    if grouping == "mistake":
        return trade.get("mistakes", [])
    name = (trade.get(grouping) or "").strip()
    return [name] if name else []


def breakdown(trades_list, grouping):  # Stats for each strategy, symbol, weekday and so on
    groups = {}
    for trade in trades_list:
        for name in group_names(trade, grouping):
            key = name.lower()  # Capital letters are ignored
            if key not in groups:
                groups[key] = {"name": name, "trades": []}
            groups[key]["trades"].append(trade)

    rows = []
    for group in groups.values():
        stats = get_stats(group["trades"])
        stats["name"] = group["name"]
        rows.append(stats)

    # Days and hours read best in order, everything else from best to worst
    if grouping == "weekday":
        rows.sort(key=lambda row: WEEKDAYS.index(row["name"]))
    elif grouping == "hour":
        rows.sort(key=lambda row: row["name"])
    else:
        rows.sort(key=lambda row: row["total_pnl"], reverse=True)

    # How long each bar on the Reports page is, compared to the biggest one
    biggest = max((abs(row["total_pnl"]) for row in rows), default=0) or 1
    for row in rows:
        row["bar"] = round(abs(row["total_pnl"]) / biggest * 100, 1)
    return rows
