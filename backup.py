# One zip file with everything in your journal, and putting such a file back
import io
import json
import math
import re
import zipfile

from backtest import CONTRACTS, SESSIONS_FILE, account_balance, add_sessions, load_sessions, session_results
from journal_data import (DEFAULT_NAME, NOTES_FILE, RULES_FILE, SCREENSHOT_NAME, SCREENSHOTS_FOLDER, SETTINGS_FILE,
                          TRADES_FILE, load_name, load_notes, load_rules, load_trades, parse_date, picture_type,
                          save_name, save_rules, save_trades, screenshot_names, write_json)

FILES = (TRADES_FILE, NOTES_FILE, SETTINGS_FILE, RULES_FILE, SESSIONS_FILE)
BIGGEST_BACKUP = 500 * 1024 * 1024  # 500 MB, enough for thousands of screenshots
AN_ID = re.compile(r"[0-9a-f]{32}")


class BackupProblem(Exception):  # Its text is shown on the Settings page
    pass


def make_backup():  # Price files are left out, because they are big and you can get them again
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as file:
        for path in FILES:
            if path.exists():
                file.write(path, path.name)
        for name in sorted(set(screenshot_names(load_trades()))):
            if SCREENSHOT_NAME.fullmatch(name) and (SCREENSHOTS_FOLDER / name).exists():
                file.write(SCREENSHOTS_FOLDER / name, f"screenshots/{name}", zipfile.ZIP_STORED)
    packed.seek(0)
    return packed


# ---------- Checking what is in the file, because it could be damaged or changed ----------

def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def good_trade(trade):
    texts = ("time", "side", "note", "import_key")
    return (isinstance(trade, dict) and AN_ID.fullmatch(str(trade.get("id"))) is not None
            and all(isinstance(trade.get(name), str) for name in ("symbol", "strategy", "date"))
            and parse_date(trade["date"]) is not None and is_number(trade.get("pnl"))
            and all(trade.get(name) is None or isinstance(trade[name], str) for name in texts)
            and all(trade.get(name) is None or is_number(trade[name]) for name in ("size", "entry", "exit", "risk"))
            and all(isinstance(trade.get(name, []), list) and all(isinstance(text, str) for text in trade.get(name, []))
                    for name in ("mistakes", "screenshots"))
            and (trade.get("import") is None or isinstance(trade["import"], dict)
                 and all(isinstance(trade["import"].get(name), str) for name in ("id", "file", "when"))))


def good_session(session):
    try:
        session_results(session), account_balance(session)
        return (AN_ID.fullmatch(session["id"]) is not None and session["contract"] in CONTRACTS
                and all(isinstance(session[name], str) for name in ("name", "started"))
                and all(is_number(session[name]) for name in ("size", "fees", "now")))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def good_rules(rules):
    return (isinstance(rules, dict) and isinstance(rules.get("rules"), list) and isinstance(rules.get("days"), dict)
            and all(isinstance(rule, str) for rule in rules["rules"])
            and all(rules.get(name) is None or is_number(rules[name]) and rules[name] > 0 for name in ("max_loss", "max_trades"))
            and (rules.get("since") is None or parse_date(rules["since"]) is not None)
            and all(parse_date(day) and isinstance(checks, dict) and all(isinstance(kept, bool) for kept in checks.values())
                    for day, checks in rules["days"].items()))


# ---------- Putting it back ----------

def restore_backup(stream):  # Adds what is missing and never changes or deletes what you already have
    try:
        with zipfile.ZipFile(stream) as file:
            sizes = {item.filename: item.file_size for item in file.infolist()}
            if sum(sizes.values()) > BIGGEST_BACKUP:
                raise BackupProblem("That file is too big to be a backup of this journal.")
            if TRADES_FILE.name not in sizes and SESSIONS_FILE.name not in sizes:
                raise BackupProblem("That isn't a backup of this journal. Choose the zip file you got from “Download backup”.")
            found = {path: json.loads(file.read(path.name)) if path.name in sizes else None for path in FILES}
            trades = [trade for trade in found[TRADES_FILE] or [] if good_trade(trade)]
            pictures = {}
            for name in set(screenshot_names(trades)):
                if SCREENSHOT_NAME.fullmatch(name) and f"screenshots/{name}" in sizes and not (SCREENSHOTS_FOLDER / name).exists():
                    data = file.read(f"screenshots/{name}")
                    if picture_type(data) == name.split(".")[1]:
                        pictures[name] = data
    except (zipfile.BadZipFile, ValueError, TypeError, RuntimeError, NotImplementedError):
        raise BackupProblem("That file can't be read. It may be damaged, or not a zip file.") from None

    mine = load_trades()
    ids = {trade["id"] for trade in mine}
    keys = {trade["import_key"] for trade in mine if trade.get("import_key")}
    new = []
    for trade in trades:
        if trade["id"] not in ids and trade.get("import_key") not in keys:
            ids.add(trade["id"])
            new.append(trade)

    SCREENSHOTS_FOLDER.mkdir(exist_ok=True)
    for name in set(screenshot_names(new)) & set(pictures):
        (SCREENSHOTS_FOLDER / name).write_bytes(pictures[name])
    for trade in new:  # Leave out pictures that aren't in the backup
        trade["screenshots"] = [name for name in trade.get("screenshots", [])
                                if SCREENSHOT_NAME.fullmatch(name) and (SCREENSHOTS_FOLDER / name).exists()]
    save_trades(new + mine)

    notes, old = load_notes(), found[NOTES_FILE] if isinstance(found[NOTES_FILE], dict) else {}
    old = {day: text for day, text in old.items() if parse_date(day) and isinstance(text, str) and day not in notes}
    write_json(NOTES_FILE, {**old, **notes})

    if good_rules(found[RULES_FILE]):
        rules, old_rules = load_rules(), found[RULES_FILE]
        if not rules["since"]:
            rules.update({name: old_rules.get(name) for name in ("rules", "max_loss", "max_trades", "since")})
        rules["days"] = {**old_rules["days"], **rules["days"]}
        save_rules(rules)

    settings = found[SETTINGS_FILE]
    if isinstance(settings, dict) and isinstance(settings.get("name"), str) and load_name() == DEFAULT_NAME:
        save_name(settings["name"])

    known = {session["id"] for session in load_sessions()}
    sessions = found[SESSIONS_FILE] if isinstance(found[SESSIONS_FILE], list) else []
    sessions = [session for session in sessions if good_session(session) and session["id"] not in known]
    add_sessions(sessions)
    return {"trades": len(new), "notes": len(old), "sessions": len(sessions)}
