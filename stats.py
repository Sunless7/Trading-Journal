# The newer stats. They build on the calculations in your own functions.py.
import math
from datetime import datetime

from functions import (calculate_average_loss, calculate_average_win, calculate_profit_factor,
                       calculate_total_pnl, calculate_win_rate, count_trades)
from journal_data import newest_first, parse_date, pnl_by_day, tidy

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# The ways the Reports page can group your trades
GROUPINGS = {
    "strategy": "Strategy",
    "symbol": "Symbol",
    "weekday": "Weekday",
    "hour": "Time of day",
    "side": "Long or short",
    "mistake": "Mistake",
    "place": "Trade of the day",
    "month": "Month",
}
PLACES = ["1st trade", "2nd trade", "3rd trade", "4th trade", "5th trade or later"]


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
        total = tidy(total + days[day]["pnl"])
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
    total_pnl = tidy(calculate_total_pnl(trades_list))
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


# ---------- Extra numbers for the dashboard ----------

def streak(results):  # Newest result first. 3 means three wins in a row, -2 means two losses in a row
    count = 0
    for pnl in results:
        if pnl > 0 and count >= 0:
            count += 1
        elif pnl < 0 and count <= 0:
            count -= 1
        else:
            break
    return count


def dashboard_numbers(trades_list):  # What the cards at the top of the dashboard need
    wins = sum(trade["pnl"] for trade in trades_list if trade["pnl"] > 0)
    losses = -sum(trade["pnl"] for trade in trades_list if trade["pnl"] < 0)
    average_win = calculate_average_win(trades_list)
    average_loss = -calculate_average_loss(trades_list)
    days = pnl_by_day(trades_list)
    results = {day: info["pnl"] for day, info in days.items()}
    return {
        "won_share": wins / (wins + losses) * 100 if wins + losses else 0,
        "ratio": average_win / average_loss if average_win and average_loss else None,
        "ratio_share": average_win / (average_win + average_loss) * 100 if average_win + average_loss else 0,
        "trade_streak": streak([trade["pnl"] for trade in newest_first(trades_list)]),
        "day_streak": streak([results[day] for day in sorted(results, reverse=True)]),
        "best_day": max(results, key=results.get) if results else None,
        "worst_day": min(results, key=results.get) if results else None,
        "results": results,
    }


def out_of_100(value, full):  # 0 when value is 0 or less, 100 when it reaches "full"
    return max(0, min(100, value / full * 100))


def journal_score(trades_list):
    # Six parts that each go from 0 to 100. The score is simply their average.
    # Change the numbers here if you want to make it stricter or easier.
    days = pnl_by_day(trades_list)
    if not days:
        return None
    stats = get_stats(trades_list)
    numbers = dashboard_numbers(trades_list)
    drawdown = -stats["max_drawdown"]

    total = peak = 0
    for day in sorted(days):
        total = tidy(total + days[day]["pnl"])
        peak = max(peak, total)

    # With no losses yet there is nothing to divide by, so a profit counts as full marks
    profit_factor = calculate_profit_factor(trades_list) or 0
    won_only = stats["average_win"] > 0 and not stats["average_loss"]
    recovery = total / drawdown if drawdown else (math.inf if total > 0 else 0)
    good_days = [info["pnl"] for info in days.values() if info["pnl"] > 0]
    best_share = max(good_days) / sum(good_days) * 100 if good_days else 100

    parts = [
        ("Win rate", out_of_100(stats["win_rate"], 60), "Full marks at 60%"),
        ("Profit factor", out_of_100(profit_factor, 2.5), "Full marks at 2.5"),
        ("Win/loss size", 100 if won_only else out_of_100(numbers["ratio"] or 0, 2.5),
         "Full marks when a win is 2.5 times a loss"),
        ("Recovery", out_of_100(recovery, 3.5), "Full marks when your profit is 3.5 times your max drawdown"),
        ("Drawdown", max(0, 100 - drawdown / peak * 100) if peak > 0 else 0,
         "How much of your best total you kept during your worst fall"),
        ("Consistency", out_of_100(100 - best_share, 80), "Full marks when no day makes more than 20% of your winnings"),
    ]

    # Where each part goes in the six-sided drawing
    def spot(index, distance):
        angle = math.radians(index * 60 - 90)
        return round(130 + distance * math.cos(angle), 1), round(92 + distance * math.sin(angle), 1)

    def shape(sizes):
        return " ".join("{},{}".format(*spot(index, 64 * size / 100)) for index, size in enumerate(sizes))

    return {
        "score": sum(points for _, points, _ in parts) / len(parts),
        "parts": [{"name": name, "points": points, "about": about, "corner": spot(index, 64), "label": spot(index, 76),
                   "anchor": ("middle", "start", "start", "middle", "end", "end")[index]}
                  for index, (name, points, about) in enumerate(parts)],
        "shape": shape([points for _, points, _ in parts]),
        "rings": [shape([size] * 6) for size in (25, 50, 75, 100)],
    }


def places_in_day(trades_list):  # Whether a trade was your first, second, third... of its day, as {id: 0, 1, 2...}
    counts, places = {}, {}
    for trade in reversed(newest_first(trades_list)):
        places[trade["id"]] = counts.get(trade["date"], 0)
        counts[trade["date"]] = places[trade["id"]] + 1
    return places


def group_names(trade, grouping, places=None):  # Which group (or groups) a trade belongs to
    if grouping == "place":
        return [PLACES[min(places[trade["id"]], len(PLACES) - 1)]]
    if grouping == "month":
        day = parse_date(trade["date"])
        return [f"{day:%B %Y}"] if day else []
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
    places = places_in_day(trades_list) if grouping == "place" else None
    for trade in trades_list:
        for name in group_names(trade, grouping, places):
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
    elif grouping == "month":
        rows.sort(key=lambda row: datetime.strptime(row["name"], "%B %Y"), reverse=True)
    elif grouping in ("hour", "place"):
        rows.sort(key=lambda row: row["name"])
    else:
        rows.sort(key=lambda row: row["total_pnl"], reverse=True)

    # How long each bar on the Reports page is, compared to the biggest one
    biggest = max((abs(row["total_pnl"]) for row in rows), default=0) or 1
    for row in rows:
        row["bar"] = round(abs(row["total_pnl"]) / biggest * 100, 1)
    return rows


# ---------- What stands out ----------

ENOUGH = 5  # Fewer trades than this is mostly luck, so it isn't mentioned


def filter_trades(trades_list, chosen):  # chosen is like {"symbol": "NQ", "weekday": "Monday"}. Empty ones are ignored
    places = places_in_day(trades_list)  # Counted before anything is left out
    for grouping, name in chosen.items():
        if name:
            trades_list = [trade for trade in trades_list
                           if name.lower() in [other.lower() for other in group_names(trade, grouping, places)]]
    return trades_list


def stand_outs(trades_list):  # Up to two groups that cost you the most and two that made you the most
    good, bad = [], []
    for grouping in GROUPINGS:
        if grouping == "month":
            continue
        rows = [row for row in breakdown(trades_list, grouping) if row["total_trades"] >= ENOUGH]
        if not rows or (len(rows) < 2 and grouping != "mistake"):  # Nothing to compare it with
            continue
        best = max(rows, key=lambda row: row["total_pnl"])
        worst = min(rows, key=lambda row: row["total_pnl"])
        if best["total_pnl"] > 0 and grouping != "mistake":
            good.append({**best, "grouping": grouping})
        if worst["total_pnl"] < 0:
            bad.append({**worst, "grouping": grouping})
    good.sort(key=lambda row: row["total_pnl"], reverse=True)
    bad.sort(key=lambda row: row["total_pnl"])
    return {"good": good[:2], "bad": bad[:2]}
