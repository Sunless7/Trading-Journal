# Your own rules: what you tick off each day, your limits, and how often you kept them
import math
from datetime import date, timedelta

from journal_data import load_rules, parse_date, pnl_by_day, save_rules

IDEAS = ["Checked the news calendar", "Marked my levels before the open", "Waited for my setup",
         "Used a stop loss on every trade", "Did not move my stop loss", "Took a break after two losses"]
MOST_RULES = 12
WEEKS_SHOWN = 26


def day_checks(saved, day):  # The rules of one day and which ones you ticked, as {"rule": True or False}
    ticked = saved["days"].get(day.isoformat())
    if ticked is not None and day < date.today():
        return ticked  # An older day keeps the rules you had back then
    return {rule: (ticked or {}).get(rule, False) for rule in saved["rules"]}


def limit_checks(saved, info):  # The limits are checked for you. "info" is that day in pnl_by_day, or None
    checks = {}
    if saved["max_loss"]:
        amount = f"{saved['max_loss']:,.2f}".removesuffix(".00")
        checks[f"Lose no more than ${amount} in a day"] = not info or info["pnl"] >= -saved["max_loss"]
    if saved["max_trades"]:
        most = saved["max_trades"]
        checks[f"Take no more than {most} trade{'s' if most != 1 else ''} in a day"] = not info or info["count"] <= most
    return checks


def square_level(share):  # The colour of a day, from 0 to 4. Only a day with every rule kept gets a 4
    return max(1, math.floor(share * 4)) if share else 0


def day_rules(day, trades_list, saved=None):  # Everything the checklist of one day needs
    saved = saved or load_rules()
    own, limits = day_checks(saved, day), limit_checks(saved, pnl_by_day(trades_list).get(day))
    return {"day": day, "is_today": day == date.today(), "own": own, "limits": limits, "total": len(own) + len(limits),
            "kept": sum(own.values()) + sum(limits.values())}


def tick_rules(day, ticked):  # Saves which rules you kept on a day
    saved = load_rules()
    checks = {rule: rule in ticked for rule in day_checks(saved, day)}
    if any(checks.values()):
        saved["days"][day.isoformat()] = checks
    else:  # Nothing ticked is the same as not filled in
        saved["days"].pop(day.isoformat(), None)
    save_rules(saved)


def change_rules(text, max_loss, max_trades):  # One rule per line. Repeats and empty lines are left out
    saved = load_rules()
    rules = []
    for line in text.splitlines():
        rule = " ".join(line.split())[:100]
        if rule and rule.lower() not in [other.lower() for other in rules]:
            rules.append(rule)
    saved.update(rules=rules[:MOST_RULES], max_loss=max_loss, max_trades=max_trades)
    if not (rules or max_loss or max_trades):
        saved["since"] = None
    elif not saved["since"]:  # Days before you had rules don't count against you
        saved["since"] = date.today().isoformat()
    save_rules(saved)


def progress(trades_list, saved=None):  # Streaks, the squares for each day, and whether keeping your rules pays off
    saved = saved or load_rules()
    today = date.today()
    traded = pnl_by_day(trades_list)
    since = parse_date(saved["since"]) or date.max
    ticked_days = {parse_date(day) for day in saved["days"]}

    # A day counts when you ticked something, or when you traded after you made your rules
    shares, each = {}, {}
    for day in ticked_days | {day for day in traded if day >= since}:
        checks = {**day_checks(saved, day), **limit_checks(saved, traded.get(day))}
        if day > today or not checks:
            continue
        shares[day] = sum(checks.values()) / len(checks)
        for rule, kept in checks.items():
            count = each.setdefault(rule, [0, 0])
            count[0] += kept
            count[1] += 1

    streak = best = run = 0
    for day in sorted(shares):
        if shares[day] == 1:
            run += 1
        elif day != today:  # Today isn't over yet, so it doesn't end your streak
            run = 0
        best = max(best, run)
    streak = run

    first = today - timedelta(days=today.weekday() + 7 * (WEEKS_SHOWN - 1))
    weeks = [[{"day": day, "share": shares.get(day), "future": day > today,
               "level": square_level(shares[day]) if day in shares else None}
              for day in (first + timedelta(days=7 * week + number) for number in range(7))]
             for week in range(WEEKS_SHOWN)]

    def average(days):
        days = [traded[day]["pnl"] for day in days if day in traded]
        return {"days": len(days), "pnl": sum(days) / len(days) if days else 0}

    return {
        "streak": streak, "best": best, "days": len(shares), "weeks": weeks,
        "full_days": sum(share == 1 for share in shares.values()),
        "kept": average(day for day, share in shares.items() if share == 1),
        "broken": average(day for day, share in shares.items() if share < 1),
        "rules": sorted(({"name": rule, "kept": kept, "days": days, "share": kept / days * 100}
                         for rule, (kept, days) in each.items()), key=lambda row: row["share"]),
    }
