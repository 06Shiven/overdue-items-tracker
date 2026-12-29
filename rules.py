"""Reads the Excel register and decides who gets chased, with plain rules and no AI."""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta

import openpyxl
from openpyxl.styles.numbers import is_date_format

REGISTER_COLUMNS = [
    "Item ID", "Project", "Item", "Type", "Owed by", "Organisation", "Party type", "Email",
    "Requested by", "Date requested", "Date due", "Status", "Date received", "Reminders sent",
    "Last reminder", "Priority", "Blocking", "Notes",
]
CONTACT_COLUMNS = ["Name", "Organisation", "Party type", "Email", "Escalation contact", "Escalation email"]

FRIENDLY, FIRM, ESCALATE = "Reminder 1", "Reminder 2", "Escalate"
WAIT, NEEDS_FIX = "Wait", "Needs a person"
RANK = {FRIENDLY: 1, FIRM: 2, ESCALATE: 3}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
UNSAFE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")    # invisible characters that Excel refuses to save
YEARS = range(2000, 2101)
LIMITS = {"gap_days": (0, 90), "escalate_after": (1, 10), "heads_up_days": (0, 60)}
MAX_TITLE = 300


class BadFile(ValueError):
    """The workbook can't be used. The message is shown to the user as it is."""


@dataclass
class Item:
    id: str
    project: str
    title: str
    type: str
    owed_by: str
    organisation: str
    party_type: str
    email: str
    requested_by: str
    requested: date | None
    due: date | None
    status: str
    received: date | None
    reminders: int
    last_reminder: date | None
    priority: str
    blocking: str
    notes: str
    row: int
    problems: list[str] = field(default_factory=list)   # cells that could not be read
    due_confirmed: bool = False                          # a person said an odd due date is right


@dataclass
class Contact:
    name: str
    organisation: str
    party_type: str
    email: str
    escalation_name: str
    escalation_email: str


@dataclass
class Settings:
    today: date
    gap_days: int = 7
    escalate_after: int = 2
    heads_up_days: int = 3


@dataclass
class Book:
    items: list[Item]
    contacts: dict[str, Contact]
    settings: Settings
    raw: bytes
    warnings: list[str] = field(default_factory=list)

    def item(self, item_id: str) -> Item | None:
        return next((i for i in self.items if i.id == item_id), None)


# ---------- reading the file ----------

def _text(value) -> str:
    return "" if value is None else re.sub(r"\s+", " ", UNSAFE.sub("", str(value))).strip()


def _date(value, label: str, problems: list[str]) -> date | None:
    if value is None or _text(value) == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    # Only formats with one possible meaning. 03/04/2026 could be March or April, so a person decides.
    for style in ("%Y-%m-%d", "%Y/%m/%d", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(_text(value), style).date()
        except ValueError:
            continue
    else:
        problems.append(f"{label} can't be read as a date: “{_text(value)}”")
        return None


def _count(value, label: str, problems: list[str]) -> int:
    if value is None or _text(value) == "":
        return 0
    try:
        number = float(value)
        if number < 0 or number != int(number):
            raise ValueError
        return int(number)
    except (TypeError, ValueError):
        problems.append(f"{label} isn't a whole number: “{_text(value)}”")
        return 0


def _table(sheet, needed: list[str]):
    rows = sheet.iter_rows(values_only=True)
    header = [_text(c) for c in next(rows, [])]
    missing = [c for c in needed if c not in header]
    if missing:
        raise BadFile(f"The {sheet.title} tab is missing these columns: {', '.join(missing)}.")
    index = {c: header.index(c) for c in needed}
    for number, row in enumerate(rows, start=2):
        if any(_text(c) for c in row):
            yield number, {c: row[i] if i < len(row) else None for c, i in index.items()}


def load(raw: bytes) -> Book:
    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
    except (zipfile.BadZipFile, KeyError, OSError, ValueError) as error:
        raise BadFile("That isn't an Excel .xlsx file this tool can open.") from error
    for tab in ("Register", "Contacts", "Settings"):
        if tab not in wb.sheetnames:
            raise BadFile(f"The file has no {tab} tab. It needs Register, Contacts and Settings.")

    values = {_text(r[0]): r[1] for r in wb["Settings"].iter_rows(values_only=True) if len(r) > 1}
    trouble: list[str] = []
    today = _date(values.get("Today"), "Today", trouble)
    if today is None:
        raise BadFile("The Settings tab has no usable Today date, so nothing can be called overdue.")
    warnings: list[str] = []

    def setting(name: str, field_name: str, default: int) -> int:
        bad: list[str] = []
        number = _count(values.get(name), name, bad)
        low, high = LIMITS[field_name]
        if not bad and values.get(name) is not None and not low <= number <= high:
            warnings.append(f"Settings: “{name}” is {number}, but it must be between {low} and {high}, so {default} is used.")
            return default
        if bad or values.get(name) is None:
            warnings.append(f"Settings: “{name}” is missing or unreadable, so {default} is used.")
            return default
        return number

    settings = Settings(today, setting("Days between reminders", "gap_days", 7),
                        setting("Reminders before escalation", "escalate_after", 2),
                        setting("Heads-up window (days)", "heads_up_days", 3))

    contacts: dict[str, Contact] = {}
    for _, r in _table(wb["Contacts"], CONTACT_COLUMNS):
        contact = Contact(*(_text(r[c]) for c in CONTACT_COLUMNS))
        if contact.name in contacts and contact != contacts[contact.name]:
            warnings.append(f"Contacts lists {contact.name} more than once with different details. The first one is used.")
        contacts.setdefault(contact.name, contact)

    items: list[Item] = []
    seen: set[str] = set()
    for number, r in _table(wb["Register"], REGISTER_COLUMNS):
        problems: list[str] = []
        item_id = _text(r["Item ID"]) or f"Row {number}"
        if item_id in seen:
            problems.append(f"Item ID {item_id} is used more than once")
            item_id = f"{item_id} (row {number})"
        seen.add(item_id)
        items.append(Item(
            id=item_id, project=_text(r["Project"]) or "No project", title=_text(r["Item"]),
            type=_text(r["Type"]), owed_by=_text(r["Owed by"]), organisation=_text(r["Organisation"]),
            party_type=_text(r["Party type"]), email=_text(r["Email"]), requested_by=_text(r["Requested by"]),
            requested=_date(r["Date requested"], "Date requested", problems),
            due=_date(r["Date due"], "Date due", problems), status=_text(r["Status"]),
            received=_date(r["Date received"], "Date received", problems),
            reminders=_count(r["Reminders sent"], "Reminders sent", problems),
            last_reminder=_date(r["Last reminder"], "Last reminder", problems),
            priority=_text(r["Priority"]), blocking=_text(r["Blocking"]), notes=_text(r["Notes"]),
            row=number, problems=problems))
    if not items:
        raise BadFile("The Register tab has no items in it.")
    return Book(items, contacts, settings, raw, warnings)


# ---------- deciding what happens to each item ----------

def is_open(item: Item) -> bool:
    return item.status.lower() == "open"


def is_overdue(item: Item, s: Settings) -> bool:
    return is_open(item) and item.due is not None and item.due < s.today


def address(item: Item, book: Book) -> str:
    contact = book.contacts.get(item.owed_by)
    return item.email or (contact.email if contact else "")


def holds(item: Item, book: Book) -> list[dict]:
    """Reasons this item must not go into an email until a person has looked at it."""
    found = [{"kind": "unreadable", "text": p + "."} for p in item.problems]
    if item.status.lower() not in ("open", "received", "cancelled"):
        found.append({"kind": "status", "text": f"Status “{item.status or 'blank'}” isn't one the tool knows."})
    if not is_open(item):
        return found
    if item.received:
        found.append({"kind": "status", "text": "Marked open, but it also has a received date."})
    if not item.owed_by:
        found.append({"kind": "owner", "text": "Nobody is listed as owing this item."})
    if not item.title:
        found.append({"kind": "blank", "text": "The item has no name, so an email couldn't say what's missing."})
    if len(item.title) > MAX_TITLE:
        found.append({"kind": "blank", "text": f"The item's name is {len(item.title):,} characters long. Shorten it to {MAX_TITLE} or fewer."})
    if not item.requested_by:
        found.append({"kind": "blank", "text": "Nobody is listed as requesting this, so there's no one to send from."})
    if item.due is None:
        if not any("Date due" in p for p in item.problems):
            found.append({"kind": "due", "text": "No due date, so it can't be called overdue. Please add one."})
    elif item.due.year not in YEARS:
        found.append({"kind": "due", "text": f"Due {item.due}. The year looks wrong, so please check it."})
    elif item.requested and item.due < item.requested and not item.due_confirmed:
        found.append({"kind": "due", "text": f"Due {item.due} but only requested {item.requested}. "
                                              "The due date looks wrong, so it's held out of the emails."})
    if is_overdue(item, book.settings):
        if not address(item, book):
            hint = f" Note on file: “{item.notes}”." if item.notes else ""
            found.append({"kind": "email", "text": f"No email address for {item.owed_by or 'this person'}.{hint}"})
        elif not EMAIL_RE.match(address(item, book)):
            found.append({"kind": "email", "text": f"“{address(item, book)}” isn't a valid email address."})
        contact = book.contacts.get(item.owed_by)
        if contact and item.email and contact.email and item.email.lower() != contact.email.lower():
            found.append({"kind": "email", "text": f"Two different addresses for {item.owed_by}: "
                                                   f"{item.email} and {contact.email}."})
        if item.reminders and item.last_reminder is None:
            found.append({"kind": "reminder", "text": "Reminders were sent, but the last reminder has no date."})
        if item.last_reminder and not item.reminders and not any("Reminders sent" in p for p in item.problems):
            found.append({"kind": "reminder", "text": f"The last reminder is dated {item.last_reminder}, but the number of reminders sent is blank or 0."})
        if item.last_reminder and item.last_reminder > book.settings.today:
            found.append({"kind": "reminder", "text": "The last reminder is dated in the future."})
    return found


def due_stage(item: Item, s: Settings) -> str | None:
    """The stage from the Settings tab, ignoring data problems. None if it isn't overdue."""
    if not is_overdue(item, s):
        return None
    if item.reminders and item.last_reminder and (s.today - item.last_reminder).days < s.gap_days:
        return WAIT
    if item.reminders >= s.escalate_after:
        return ESCALATE
    return FIRM if item.reminders else FRIENDLY


def stage(item: Item, book: Book) -> str | None:
    base = due_stage(item, book.settings)
    return NEEDS_FIX if base and holds(item, book) else base


def next_reminder(item: Item, s: Settings) -> date | None:
    return item.last_reminder + timedelta(days=s.gap_days) if item.last_reminder and item.last_reminder.year in YEARS else None


def plan_emails(book: Book) -> list[dict]:
    """One email per person, listing every item that needs a reminder now, at the highest stage."""
    groups: dict[str, list[Item]] = {}
    for item in book.items:
        if stage(item, book) in RANK:
            groups.setdefault(address(item, book).lower(), []).append(item)
    plans = []
    for group in groups.values():
        group.sort(key=lambda i: (-RANK[stage(i, book)], i.due, i.id))
        lead, top = group[0], stage(group[0], book)
        contact = book.contacts.get(lead.owed_by)
        flags, cc = [], None
        if top == ESCALATE:
            if not contact or not contact.escalation_name:
                flags.append(f"Nobody to escalate to for {lead.owed_by}. The email is firm but copies no one. "
                             "Add a contact, or phone instead.")
            elif not EMAIL_RE.match(contact.escalation_email):
                flags.append(f"{contact.escalation_name} has no usable email address, so no one is copied.")
            elif contact.escalation_name == lead.owed_by or contact.escalation_email.lower() == address(lead, book).lower():
                flags.append(f"The file lists {lead.owed_by} as their own escalation contact, so no one is copied. Correct it in the Contacts tab.")
            elif contact.escalation_name == lead.requested_by:
                flags.append(f"The escalation contact, {contact.escalation_name}, is also the sender, so no one is copied.")
            else:
                cc = {"name": contact.escalation_name, "email": contact.escalation_email}
        stages = {stage(i, book) for i in group}
        if len(stages) > 1:
            flags.append(f"Items are at different stages, so the email uses the highest: {top}.")
        others = sorted({i.requested_by for i in group} - {lead.requested_by})
        if others:
            flags.append(f"Also covers items requested by {', '.join(others)}, who should agree before it goes.")
        sharing = sorted({i.owed_by for i in group} - {lead.owed_by})
        if sharing:
            flags.append(f"This address is also used by {', '.join(sharing)}, whose items are included. Check who should get this.")
        plans.append({
            "to_name": lead.owed_by, "to_email": address(lead, book), "organisation": lead.organisation,
            "internal": lead.party_type.lower() == "internal", "stage": top, "from_name": lead.requested_by,
            "cc": cc, "flags": flags,
            "items": [{
                "id": i.id, "title": i.title, "project": i.project, "due": i.due.isoformat(),
                "days_overdue": (book.settings.today - i.due).days, "stage": stage(i, book),
                "reminders": i.reminders, "last_reminder": i.last_reminder.isoformat() if i.last_reminder else None,
                "blocking": i.blocking, "notes": i.notes, "requested_by": i.requested_by, "priority": i.priority,
            } for i in group],
        })
    plans.sort(key=lambda p: (-RANK[p["stage"]], p["items"][0]["due"], p["to_name"]))
    return plans


def describe(book: Book) -> dict:
    """Everything the web page needs, worked out fresh every time."""
    s, rows = book.settings, []
    for i in book.items:
        row = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in asdict(i).items()}
        row.update(stage=stage(i, book), rule_stage=due_stage(i, s), overdue=is_overdue(i, s),
                   days_overdue=(s.today - i.due).days if is_overdue(i, s) else 0,
                   holds=holds(i, book), address=address(i, book))
        upcoming = next_reminder(i, s)
        row["next_reminder"] = upcoming.isoformat() if row["stage"] == WAIT and upcoming else None
        row["due_soon"] = bool(is_open(i) and i.due and s.today <= i.due <= s.today + timedelta(days=s.heads_up_days))
        rows.append(row)
    overdue = [r for r in rows if r["overdue"]]
    return {
        "settings": {**asdict(s), "today": s.today.isoformat()}, "warnings": book.warnings,
        "items": rows, "plans": plan_emails(book),
        "contacts": {n: asdict(c) for n, c in book.contacts.items()},
        "counts": {"total": len(rows), "open": sum(is_open(i) for i in book.items), "overdue": len(overdue),
                   "waiting": sum(r["stage"] == WAIT for r in rows),
                   "needs_person": sum(bool(r["holds"]) for r in rows),
                   "due_soon": sum(r["due_soon"] for r in rows)},
    }


# ---------- saving ----------

def _columns(sheet) -> dict[str, int]:
    """Column numbers by heading. If a heading is repeated, the first one counts, as it does when reading."""
    found: dict[str, int] = {}
    for cell in sheet[1]:
        found.setdefault(_text(cell.value), cell.column)
    return found


def _put(cell, value) -> None:
    cell.value = None if value == "" else value
    if isinstance(value, str) and value:
        cell.data_type = "s"        # typed text stays text, even if it starts with =


def export(book: Book, log: list[dict]) -> bytes:
    """A copy of the original workbook with today's changes, plus a tab listing them."""
    wb = openpyxl.load_workbook(io.BytesIO(book.raw))
    sheet = wb["Register"]
    header, before = _columns(sheet), load(book.raw)
    fields = {"Status": "status", "Date received": "received", "Reminders sent": "reminders", "Last reminder": "last_reminder",
              "Notes": "notes", "Date due": "due", "Email": "email"}
    for i, was in zip(book.items, before.items):
        for name, attribute in fields.items():
            value = getattr(i, attribute)
            if value == getattr(was, attribute):
                continue  # only touch cells that changed, so formulas and unreadable text stay as they were
            cell = sheet.cell(i.row, header[name])
            _put(cell, value)
            if isinstance(value, date) and not is_date_format(cell.number_format):
                cell.number_format = "yyyy-mm-dd"
    sheet = wb["Contacts"]
    header = _columns(sheet)
    for row in range(2, sheet.max_row + 1):
        contact = book.contacts.get(_text(sheet.cell(row, header["Name"]).value))
        was = before.contacts.get(contact.name) if contact else None
        if was:
            for name, attribute in (("Email", "email"), ("Escalation contact", "escalation_name"), ("Escalation email", "escalation_email")):
                if getattr(contact, attribute) != getattr(was, attribute):
                    _put(sheet.cell(row, header[name]), getattr(contact, attribute))
    sheet = wb["Settings"]
    for name, value in (("Days between reminders", book.settings.gap_days), ("Reminders before escalation", book.settings.escalate_after),
                        ("Heads-up window (days)", book.settings.heads_up_days)):
        cell = next((row[0] for row in sheet.iter_rows() if _text(row[0].value) == name), None)
        sheet.cell(cell.row if cell else sheet.max_row + 1, 1, name)
        sheet.cell(cell.row if cell else sheet.max_row, 2, value)
    if "Change log" in wb.sheetnames:
        sheet = wb["Change log"]        # from an earlier save, so add to it
    else:
        sheet = wb.create_sheet("Change log")
        sheet.append(["What happened", "Items", "Details"])
    for entry in log:
        sheet.append([_safe(entry["action"]), _safe(", ".join(entry["items"])), _safe(entry["detail"])])
    for column, width in (("A", 26), ("B", 30), ("C", 90)):
        sheet.column_dimensions[column].width = width
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _safe(text: str) -> str:
    """Stops pasted text that starts like a formula from running in Excel."""
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text
