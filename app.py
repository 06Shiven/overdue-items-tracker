"""Local web server for the Outstanding Items Chaser. Start it with: python app.py"""
from __future__ import annotations

import base64
import io
import json
import logging
import os
import secrets
import socket
import sys
import threading
import time
from contextlib import suppress
from dataclasses import asdict
from datetime import date
from functools import wraps
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.serving import make_server

import ai
import rules
from checks import check_email, pretty
from tests import planted

ROOT = Path(__file__).parent
app = Flask(__name__, static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]    # a website that points its own name here gets nothing
app.config["AUTOSAVE"] = None      # set when the tool is started, so tests never touch your saved work
lock = threading.RLock()


class State:
    book: rules.Book | None = None
    filename = ""
    work = ""                      # changes with every file, so the page knows if unsaved typing still belongs
    drafts: dict[str, dict] = {}   # keyed by the recipient's address
    log: list[dict] = []
    skipped: set[str] = set()      # people the manager chose not to chase this time
    undo: list[str] = []           # how things were before each of the last 20 decisions
    save_failed = False
    answers = 0                    # numbers every answer, so the page can ignore one that arrives late
    version = 0                    # goes up with every new file, so late AI answers can't land in the wrong one


state = State()


class Problem(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.message, self.code = message, code


@app.errorhandler(Problem)
def on_problem(error):
    return jsonify(error=error.message), error.code


@app.errorhandler(rules.BadFile)
def on_bad_file(error):
    return jsonify(error=str(error)), 400


@app.errorhandler(413)
def on_too_big(_):
    return jsonify(error="That file is over 10 MB. This tool expects a small register."), 413


@app.errorhandler(HTTPException)
def on_other_problem(error):
    return jsonify(error=f"The tool couldn't do that ({error.code} {error.name})."), error.code


@app.before_request
def same_page_only():
    """Other websites open in the same browser must not be able to press buttons here."""
    if request.method == "POST" and request.headers.get("X-Chaser") != "1":
        raise Problem("This request didn't come from the tool's own page.", 403)


def sent() -> dict:
    """The JSON the page sent, or a clear error."""
    data = request.get_json(force=True, silent=True)
    if not isinstance(data, dict):
        raise Problem("That request couldn't be read.")
    return {k: rules.UNSAFE.sub("", v) if isinstance(v, str) else v for k, v in data.items()}


def book() -> rules.Book:
    if state.book is None:
        raise Problem("Load an Excel file first.", 409)
    return state.book


def signature(plan: dict) -> str:
    """Changes whenever the facts behind an email change, so an old draft can't be approved."""
    return repr((plan["stage"], plan["from_name"], plan["cc"], plan["to_email"],
                 [(i["id"], i["title"], i["due"], i["stage"], i["notes"]) for i in plan["items"]]))


def names_and_titles(b: rules.Book) -> tuple[set[str], set[str]]:
    people = set(b.contacts) | {c.escalation_name for c in b.contacts.values()}
    people |= {i.requested_by for i in b.items} | {i.owed_by for i in b.items}
    return people - {""}, {i.title for i in b.items if i.title}


def find_plan(email: str) -> dict:
    plan = next((p for p in rules.plan_emails(book()) if p["to_email"].lower() == email.lower()), None)
    if plan is None:
        raise Problem("This person has nothing that needs a reminder right now.", 409)
    return plan


DATES = ("requested", "due", "received", "last_reminder")


def pack() -> str:
    """Everything that can change, as text. Used for autosave and for undo."""
    b = state.book
    return json.dumps({
        "filename": state.filename, "work": state.work, "warnings": b.warnings, "items": [asdict(i) for i in b.items],
        "contacts": [asdict(c) for c in b.contacts.values()], "settings": asdict(b.settings),
        "drafts": state.drafts, "log": state.log, "skipped": sorted(state.skipped)}, default=lambda d: d.isoformat())


def unpack(text: str, raw: bytes) -> None:
    old = json.loads(text)
    items = [rules.Item(**{**i, **{k: date.fromisoformat(i[k]) if i[k] else None for k in DATES}}) for i in old["items"]]
    contacts = {c["name"]: rules.Contact(**c) for c in old["contacts"]}
    settings_then = rules.Settings(**{**old["settings"], "today": date.fromisoformat(old["settings"]["today"])})
    restored = rules.Book(items, contacts, settings_then, raw, old["warnings"])
    filename, drafts, log, skipped = old["filename"], dict(old["drafts"]), list(old["log"]), set(old["skipped"])
    state.book, state.filename, state.drafts, state.log, state.skipped = restored, filename, drafts, log, skipped
    state.work = old.get("work", "")


def save() -> None:
    """Keeps the work on this computer, so closing the tool loses nothing."""
    path = app.config["AUTOSAVE"]
    if path is None or state.book is None:
        return
    try:
        draft = path.with_suffix(".tmp")
        draft.write_text(json.dumps({"raw": base64.b64encode(state.book.raw).decode(), "work": pack()}), encoding="utf-8")
        os.replace(draft, path)    # all or nothing, so a crash can't leave half a file
        state.save_failed = False
    except OSError:
        state.save_failed = True


def damaged_copy() -> Path:
    return app.config["AUTOSAVE"].with_suffix(".damaged.json")


def restore() -> bool:
    path = app.config["AUTOSAVE"]
    if path is None or not path.exists():
        return False
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        unpack(saved["work"], base64.b64decode(saved["raw"]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        with suppress(OSError):    # start empty, but don't let the next save replace work that might be rescued
            os.replace(path, damaged_copy())
        return False
    return True


def undoable(action):
    """Remembers how things were before a decision, so a wrong click can be taken back."""
    @wraps(action)
    def run():
        with lock:
            book()
            before, entries = pack(), len(state.log)
            answer = action()
            if len(state.log) > entries:
                state.undo = [*state.undo[-19:], before]
                answer = snapshot()
            return answer
    return run


def snapshot():
    state.answers = max(state.answers + 1, time.time_ns() // 1_000_000)
    if state.book is None:
        return jsonify(loaded=False, answer=state.answers)
    data = rules.describe(state.book)
    current = {p["to_email"].lower(): signature(p) for p in data["plans"]}
    for key in [k for k, d in state.drafts.items() if current.get(k) != d["signature"]]:
        del state.drafts[key]      # the facts changed, so the draft is out of date
    if request.method == "POST":
        save()
    return jsonify(loaded=True, answer=state.answers, work=state.work, filename=state.filename, drafts=state.drafts, log=state.log, skipped=sorted(state.skipped),
                   ai_off=bool(ai.switched_off), ai_key=ai.has_key(), can_undo=undo_label(), autosaved=app.config["AUTOSAVE"] is not None and not state.save_failed, **data)


def undo_label() -> str:
    if not state.undo or not state.log:
        return ""
    last = state.log[-1]
    return last["action"] + (f" ({', '.join(last['items'])})" if last["items"] else "")


def record(action: str, items: list[str], detail: str) -> None:
    state.log.append({"action": action, "items": items, "detail": detail})


@app.get("/")
def home():
    return send_from_directory("static", "index.html")


@app.get("/api/state")
def get_state():
    with lock:
        return snapshot()


@app.post("/api/load")
def load():
    if request.args.get("sample"):
        name, raw = "Project 1 sample data.xlsx", (ROOT / "data" / "sample.xlsx").read_bytes()
    else:
        upload = request.files.get("file")
        if upload is None:
            raise Problem("No file was chosen.")
        name, raw = upload.filename or "register.xlsx", upload.read()
    new = rules.load(raw)
    rules.describe(new)            # work everything out before the open file is replaced
    with lock:
        state.work = secrets.token_hex(4)
        state.book, state.filename, state.drafts, state.log, state.skipped = new, name, {}, [], set()
        state.undo = []
        state.version += 1
        return snapshot()


@app.post("/api/reset")
def reset():
    """Start over: forget the open file and the saved copy of it."""
    with lock:
        if app.config["AUTOSAVE"]:
            try:
                app.config["AUTOSAVE"].unlink(missing_ok=True)
                damaged_copy().unlink(missing_ok=True)
            except OSError:
                raise Problem("The saved work couldn't be deleted. Try again.", 500) from None
        state.book, state.filename, state.drafts, state.log, state.skipped = None, "", {}, [], set()
        state.undo = []
        state.version += 1
        return snapshot()


@app.get("/api/results")
def results():
    """Runs the planted-mistake tests now, and returns the saved live AI results as they were written."""
    sample = rules.load((ROOT / "data" / "sample.xlsx").read_bytes())
    folder = ROOT / "docs" / "ai-test-results"
    saved = [(folder / f"{n}.md").read_text(encoding="utf-8") for n in ("emails", "gemini", "groq") if (folder / f"{n}.md").exists()]
    return jsonify(checks=planted.run(sample, *names_and_titles(sample)), saved=saved)


@app.post("/api/settings")
@undoable
def settings():
    data = sent()
    values = {}
    for name, (low, high) in rules.LIMITS.items():
        if name in data:
            try:
                values[name] = int(str(data[name]))
            except ValueError:
                raise Problem("Settings must be whole numbers.") from None
            if not low <= values[name] <= high:
                raise Problem(f"That setting must be between {low} and {high}.")
    with lock:
        rules_now = book().settings
        if any(getattr(rules_now, name) != value for name, value in values.items()):
            for name, value in values.items():
                setattr(rules_now, name, value)
            record("Rules changed", [], f"{rules_now.gap_days} days between reminders, {rules_now.escalate_after} reminders before "
                                        f"escalation, {rules_now.heads_up_days}-day heads-up.")
        return snapshot()


@app.post("/api/ai")
def ai_switch():
    off = bool(sent().get("off"))
    with lock:
        ai.switched_off.clear()
        if off:
            ai.switched_off.update({"gemini", "groq"})
        return snapshot()


@app.post("/api/draft")
def draft():
    email = str(sent().get("email", ""))
    with lock:
        plan, version = find_plan(email), state.version
        people, titles = names_and_titles(book())
        state.skipped.discard(email.lower())
    result = ai.write_email(plan, people, titles)
    review = (ai.review_email(result["subject"], result["body"], plan, result["model"]) if result["ai"]
              else {"ran": False, "model": None, "unsupported": []})
    with lock:
        if state.version != version:
            raise Problem("A new file was loaded while this was being written.", 409)
        if email.lower() in state.skipped:
            return snapshot()          # skipped while this was being written, and the person decides
        state.drafts[email.lower()] = {**result, "problems": [], "review": review, "edited": False,
                                       "signature": signature(plan)}
        return snapshot()


@app.post("/api/draft/edit")
def edit_draft():
    data = sent()
    email = str(data.get("email", "")).lower()
    with lock:
        plan, current = find_plan(email), state.drafts.get(email)
        if current is None:
            raise Problem("There's no draft to edit yet.", 409)
        subject, body = str(data.get("subject", "")).strip(), str(data.get("body", "")).strip()
        if len(subject) > 300 or len(body) > 20000:
            raise Problem("That email is too long. Keep the subject under 300 characters and the message under 20,000.")
        if (subject, body) != (current["subject"], current["body"]):
            people, titles = names_and_titles(book())
            current.update(subject=subject, body=body, edited=True,
                           problems=check_email(subject, body, plan, people, titles),
                           review={"ran": False, "model": None, "unsupported": []})
        return snapshot()


@app.post("/api/approve")
@undoable
def approve():
    data = sent()
    email = str(data.get("email", "")).lower()
    with lock:
        plan, current = find_plan(email), state.drafts.get(email)
        if current is None or current["signature"] != signature(plan):
            raise Problem("The facts changed since this was written. Draft it again.", 409)
        if (data.get("subject"), data.get("body")) != (current["subject"], current["body"]):
            raise Problem("The text changed after it was checked. Check it again first.", 409)
        if current["problems"] and not data.get("override"):
            raise Problem("This email still has problems. Fix them, or confirm that you want to approve it anyway.", 409)
        ids = [i["id"] for i in plan["items"]]
        for item_id in ids:
            item = book().item(item_id)
            item.reminders += 1
            item.last_reminder = book().settings.today
        detail = (f"{plan['stage']} from {plan['from_name']} to {plan['to_name']} <{plan['to_email']}>"
                  + (f", copy to {plan['cc']['name']}" if plan["cc"] else "")
                  + (". Approved with open warnings" if current["problems"] else "")
                  + ". Written by: " + current["model"] + (", edited by a person" if current["edited"] else "")
                  + ". Logged only, not sent.")
        state.log.append({"action": "Email approved", "items": ids, "detail": detail,
                          "email": {"to": plan["to_email"], "cc": plan["cc"]["email"] if plan["cc"] else "",
                                    "subject": current["subject"], "body": current["body"]}})
        state.drafts.pop(email, None)
        return snapshot()


@app.post("/api/undo")
def undo():
    with lock:
        if not state.undo:
            raise Problem("There's nothing to undo.", 409)
        newer = state.drafts
        unpack(state.undo.pop(), book().raw)
        state.drafts = {**state.drafts, **newer}    # keep drafts written since then, if their facts still match
        return snapshot()


@app.post("/api/draft/review")
def review_draft():
    """Asks the second AI again, for an edited email or one it was too busy to read."""
    email = str(sent().get("email", "")).lower()
    with lock:
        plan, current = find_plan(email), state.drafts.get(email)
        if current is None:
            raise Problem("There's no draft to check yet.", 409)
        subject, body, model = current["subject"], current["body"], current["model"]
    review = ai.review_email(subject, body, plan, model)
    if not review["ran"]:
        raise Problem("The second AI is still busy. Try again in a minute.", 503)
    with lock:
        current = state.drafts.get(email)
        if current is None or (current["subject"], current["body"]) != (subject, body):
            raise Problem("The email changed while it was being checked.", 409)
        current["review"] = review
        return snapshot()


@app.post("/api/skip")
@undoable
def skip():
    email = str(sent().get("email", "")).lower()
    with lock:
        plan = find_plan(email)
        state.drafts.pop(email, None)
        state.skipped.add(email)
        record("Email skipped", [i["id"] for i in plan["items"]], f"No reminder to {plan['to_name']} this time.")
        return snapshot()


def open_item(item_id: str) -> rules.Item:
    item = book().item(item_id)
    if item is None:
        raise Problem(f"{item_id} isn't in this file.", 404)
    if not rules.is_open(item):
        raise Problem(f"{item_id} is already {item.status.lower()}.", 409)
    return item


@app.post("/api/received")
@undoable
def received():
    item_id = str(sent().get("id", ""))
    with lock:
        item = open_item(item_id)
        item.status, item.received = "Received", book().settings.today
        record("Marked received", [item.id], f"{item.title}, from {item.owed_by}.")
        return snapshot()


@app.post("/api/fix")
@undoable
def fix():
    """A person fills in a missing or wrong detail."""
    data = sent()
    with lock:
        item = open_item(str(data.get("id", "")))
        done = []
        if data.get("due"):
            try:
                due = date.fromisoformat(str(data["due"]))
            except ValueError:
                raise Problem("Enter the due date as a full date.") from None
            if due.year not in rules.YEARS:
                raise Problem("Check the year in that due date.")
            if due == item.due:
                item.due_confirmed = True
                done.append(f"due date {pretty(due)} confirmed as right")
            else:
                done.append(f"due date set to {pretty(due)}" + (f" (was {pretty(item.due)})" if item.due else ""))
                item.due = due
                item.due_confirmed = False
                item.problems = [p for p in item.problems if not p.startswith("Date due")]
        if data.get("email"):
            email = str(data["email"]).strip()
            if not rules.EMAIL_RE.match(email) or len(email) > 254:
                raise Problem("That isn't a full email address.")
            for other in book().items:
                if other.owed_by == item.owed_by:
                    other.email = email
            if item.owed_by in book().contacts:
                book().contacts[item.owed_by].email = email
            done.append(f"email for {item.owed_by} set to {email}")
        if not done:
            raise Problem("Nothing was changed.")
        detail = "; ".join(done)
        record("Detail fixed by a person", [item.id], detail[0].upper() + detail[1:] + ".")
        return snapshot()


@app.post("/api/escalation")
@undoable
def escalation():
    data = sent()
    person, name, email = (str(data.get(k, "")).strip() for k in ("person", "name", "email"))
    if not name or not rules.EMAIL_RE.match(email) or len(email) > 254:
        raise Problem("Enter a name and a full email address.")
    if len(name) > 100:
        raise Problem("That name is too long. Use 100 characters or fewer.")
    with lock:
        contact = book().contacts.get(person)
        if contact is None:
            raise Problem(f"{person} isn't in the Contacts tab.", 404)
        if name.lower() == person.lower() or email.lower() == contact.email.lower():
            raise Problem(f"{person} can't be their own escalation contact.")
        contact.escalation_name, contact.escalation_email = name, email
        record("Detail fixed by a person", [], f"Escalation contact for {person} set to {name} <{email}>.")
        return snapshot()


@app.post("/api/reply")
def read_reply():
    data = sent()
    person, text = str(data.get("person", "")), str(data.get("text", "")).strip()
    if len(text) < 5:
        raise Problem("Paste the reply first.")
    if len(text) > 6000:
        raise Problem("That reply is too long. Paste only the new part, under 6,000 characters.")
    with lock:
        items = [i for i in rules.describe(book())["items"] if i["owed_by"] == person and i["status"].lower() == "open"]
        today = book().settings.today
    if not items:
        raise Problem("This person has no open items.", 409)
    return jsonify(ai.read_reply(text, items, today))


@app.post("/api/reply/apply")
@undoable
def apply_reply():
    data = sent()
    kind, quote = str(data.get("kind", "")), str(data.get("quote", ""))[:300]
    if kind not in ("received", "promised", "question", "other"):
        raise Problem("That isn't a type of update the tool knows.")
    with lock:
        item, today = open_item(str(data.get("id", ""))), book().settings.today
        if kind == "received":
            item.status, item.received = "Received", today
            record("Marked received", [item.id], f"From a reply by {item.owed_by}: “{quote}”")
        else:
            if kind == "promised" and data.get("date"):
                try:
                    note = f"Promised for {pretty(date.fromisoformat(str(data['date'])))}"
                except ValueError:
                    raise Problem("That promised date can't be read.") from None
            else:
                note = f"Reply on {pretty(today)}: “{quote}”"
            item.notes = f"{item.notes}; {note}" if item.notes else note
            record("Note added from a reply", [item.id], f"{note}. The due date was not changed.")
        return snapshot()


@app.get("/api/export")
def export():
    with lock:
        content = rules.export(book(), state.log)
    return send_file(io.BytesIO(content), as_attachment=True, download_name="register-updated.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def port_in_use(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def main() -> None:
    try:
        port = int(os.environ.get("PORT") or 5000)
    except ValueError:
        sys.exit("\n  PORT must be a number, such as 5001.\n")
    # Windows lets two programs share a port, and two copies would overwrite each other's saved work.
    if port_in_use(port):
        sys.exit(f"\n  Something is already running at http://127.0.0.1:{port}\n"
                 "  If it's this tool, just open that address. If not, set PORT to another number, such as 5001, and start again.\n")
    app.config["AUTOSAVE"] = ROOT / "autosave.json"
    if restore():
        print("\n  Picked up where you left off. Use Start over on the page to clear it.")
    elif damaged_copy().exists():
        print(f"\n  Your saved work couldn't be read, so the tool starts empty. The file was kept as {damaged_copy().name}.")
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = make_server("127.0.0.1", port, app, threaded=True)
    print(f"\n  Outstanding Items Chaser is running. Open http://127.0.0.1:{port} in your browser.")
    if not ai.has_key():
        print("  No AI key found, so emails will use a plain template. Add a key to the .env file to turn AI on.")
    print("  Press Ctrl+C to stop.\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("  Stopped. Your work is saved.")


if __name__ == "__main__":
    main()
