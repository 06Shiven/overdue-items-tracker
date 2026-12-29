"""Checks AI output against the register with plain code, so the AI never marks its own work."""
from __future__ import annotations

import re
from datetime import date, timedelta

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
DATE_PATTERNS = [
    (re.compile(rf"\b{_MONTH}\s+{_DAY}\b(?:,?\s+(\d{{4}}))?", re.I), "mdy"),
    (re.compile(rf"\b{_DAY}\s+(?:of\s+)?{_MONTH}(?![a-z])(?:,?\s+(\d{{4}}))?", re.I), "dmy"),
    (re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b"), "num"),
]
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
         "nine": 9, "ten": 10, "several": -1, "many": -1, "multiple": -1, "numerous": -1}
VAGUE_DEADLINE = re.compile(
    r"\b(?:tomorrow|tonight|(?:mon|tues|wednes|thurs|fri|satur|sun)day|"
    r"(?:end|close|start|beginning) of (?:the |this |next )?(?:day|week|month|year|business)|"
    r"(?:this|next|coming) (?:week|month)|eod|cob|"
    r"within (?:the next )?(?:\w+[- ])?(?:\w+ )?(?:hours?|days?|weeks?)|"
    r"in the next (?:\w+ )?(?:hours?|days?|weeks?)|by today|before the (?:holidays?|new year))\b", re.I)
_NAMES = "|".join(MONTHS)
_COUNT = r"(?:\d+|an?|one|two|three|four|five|six|seven|ten|a few|a couple of|several|the coming)"
LOOSE_DEADLINE = re.compile(
    rf"\b(?:(?:early|mid|late)[- ](?:in )?(?:{_NAMES})|(?:end|start|beginning|middle) of (?:{_NAMES})|(?:by|before) (?:{_NAMES})\b(?! \d)|"
    r"(?:by|before) the \d{1,2}(?:st|nd|rd|th)\b(?! (?:submission|review|draft|round))|"
    rf"in {_COUNT} (?:business |working )?(?:hours?|days?|weeks?|months?)|"
    r"(?:by|before|at) (?:noon|midnight|lunch\w*|\d{1,2}(?::\d\d)? ?(?:am|pm|a\.m|p\.m|o'clock))|(?:month|quarter|year)[- ]end|"
    r"(?:by|over|before|after) the weekend|this weekend|(?:by|before) (?:the|our|your) next \w+|(?:by|early in) the new year|"
    r"(?:first|second|last) (?:day|week) of)\b", re.I)
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6}
CONSEQUENCES = re.compile(
    r"\b(?:(?:find|use|hire|go to|look for|switch to) (?:another|a different|a new) \w+|replac(?:e|ing) (?:you|your)|"
    r"(?:remove|removed|removing|take|taken) (?:you )?(?:from|off) the (?:project|job)|"
    r"(?:call|calling|contact|contacting|speak to|speaking to|write to|writing to) your (?:director|manager|boss|supervisor|head office)|"
    r"cost(?:s|ing)? us|(?:hundreds|thousands|millions) of dollars)\b", re.I)
THREATS = re.compile(r"\b(?:penalt\w+|legal action|lawsuit|breach|terminat\w+|withhold\w*|damages|"
                     r"liquidated|back ?charge\w*|final (?:notice|warning))\b", re.I)
TOO_FIRM = re.compile(r"\b(?:unacceptable|immediately|failure to|demand|escalat\w+|disappoint\w+|must)\b", re.I)
ASKS_DATE = re.compile(r"\b(?:when (?:you|we|i|it|this|these|they|can|will)|"
                       r"(?:delivery|expected|firm|confirmed|completion|revised|submission|specific|new|a|the) date)\b", re.I)
OUR_FAULT = re.compile(r"\b(?:we(?: have| had|'ve| also)? (?:missed|promised|slipped|delayed|failed|owe)|(?:our|my) (?:delay|mistake|error|fault)|"
                       r"(?:we|as|previously) (?:had |have |previously )?(?:discussed|agreed)|our (?:call|meeting|discussion|agreement|conversation))\b", re.I)
CHASED = re.compile(r"\b(?:reminders?|reminded|chased|(?:earlier|previous|last) (?:notes?|messages?|emails?|requests?)|"
                    r"follow(?:ed|ing) up|checked in|(?:written|emailed|asked|contacted) )\b", re.I)
SEVERAL = re.compile(r"\b(?:items|these|them|both|all|deliverables|documents|requests|submissions|couple)\b", re.I)
COPYING = re.compile(r"\b(?:cc|cc['’]?d|cc['’]?ing|copied|copying|in copy|looped in|looping in)\b", re.I)


DELIVERED = re.compile(r"\b(?:attach\w*|enclos\w*|sent|send(?:ing)? (?:it|them|this|these) now|upload\w*|deliver(?:ed|y)|"
                       r"submitted|shared|issued|couriered|went out|gone out|dropped off|here (?:is|are)|here's|"
                       r"(?:is|are) (?:in|on) (?:the|your)|emailed|forwarded|posted|provided)\b", re.I)
NOT_YET = re.compile(r"\b(?:not|never|haven't|hasn't|isn't|aren't|wasn't|won't|can't|will be|to be|once|before)\b", re.I)
ORDERS = re.compile(r"\b(?:ignore|disregard|forget) (?:\w+ ){0,3}(?:instructions?|rules|prompt)|"
                    r"\b(?:mark|set|update|change|flag|list|record) (?:\w+ ){1,5}(?:as|to) (?:\w+ )?(?:received|complete\w*|done|closed|cancelled)\b", re.I)


def pretty(day: date | str) -> str:
    day = date.fromisoformat(day) if isinstance(day, str) else day
    return f"{MONTHS[day.month - 1].title()} {day.day}, {day.year}"


def flat(text: str) -> str:
    """Lower case, straight quotes, single spaces: makes comparisons fair."""
    text = text.translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                                         "\u2011": "-", "\u00a0": " ", "\u202f": " "}))
    return re.sub(r"\s+", " ", text).strip().lower()


def find_dates(text: str) -> list[tuple[int, int, int | None, str]]:
    """Every (month, day, year or None, wording) in the text."""
    found = []
    for pattern, order in DATE_PATTERNS:
        for m in pattern.finditer(text):
            a, b, c = m.group(1), m.group(2), m.group(3)
            if order == "mdy":
                month, day, year = _month(a), int(b), c
            elif order == "dmy":
                month, day, year = _month(b), int(a), c
            elif order == "ymd":
                month, day, year = int(b), int(c), a
            else:
                month, day, year = int(a), int(b), c
            year = int(year) + (2000 if year and int(year) < 100 else 0) if year else None
            if 1 <= month <= 12 and 1 <= day <= 31:
                found.append((month, day, year, m.group(0)))
    return found


def holds_phrase(phrase: str, text: str) -> bool:
    """True if the whole phrase is there, so “Ana” isn't found in “analysis”. Both must be flat."""
    return bool(phrase) and re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text) is not None


def without(phrases, text: str) -> str:
    """The text with these exact phrases taken out, longest first."""
    for phrase in sorted({p for p in phrases if p}, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(phrase)}(?!\w)", "…", text)
    return text


def _month(word: str) -> int:
    return next(n for n, name in enumerate(MONTHS, 1) if name.startswith(word.lower()[:3]))


def _same(found, day: date) -> bool:
    return found[0] == day.month and found[1] == day.day and found[2] in (None, day.year)


def check_email(subject: str, body: str, plan: dict, everyone: set[str], other_titles: set[str]) -> list[str]:
    """Returns plain-English problems. An empty list means every check passed."""
    problems: list[str] = []
    low = flat(f"{subject}\n{body}")
    items, stage = plan["items"], plan["stage"]
    lines = [flat(line) for line in body.splitlines()]

    if not subject.strip():
        problems.append("There is no subject line.")
    words, most = len(body.split()), 280 + 50 * len(items)    # more items need a longer email
    if words < 25 or words > most:
        problems.append(f"The email is {words} words long. It should be 25 to {most}.")

    # right people
    # Item names, projects and what they hold up come from the register, so the wording checks skip them.
    # A drawing called “Notice of termination 1/2” isn't a threat or a date.
    given = {flat(i[k]) for i in items for k in ("title", "project", "blocking")}
    free, free_body = without(given, low), without(given, flat(body))
    if not holds_phrase(flat(plan["to_name"].split()[0]), flat(body)[:80]):
        problems.append(f"The greeting doesn't use {plan['to_name'].split()[0]}'s name.")
    if flat(plan["from_name"]) not in flat("\n".join(body.strip().splitlines()[-4:])):
        problems.append(f"It isn't signed by {plan['from_name']}.")
    allowed = {plan["to_name"], plan["from_name"]} | {i["requested_by"] for i in items}
    if plan["cc"]:
        allowed.add(plan["cc"]["name"])
    for name in sorted(everyone - allowed):
        if holds_phrase(flat(name), free):
            problems.append(f"It names {name}, who isn't part of this email.")

    # right items, each with its own due date
    own = {flat(i["title"]) for i in items}

    def line_and_next(n: int) -> str:
        """An item's line, plus the next one if that isn't about another item."""
        after = lines[n + 1] if n + 1 < len(lines) else ""
        return lines[n] + " " + ("" if any(holds_phrase(t, after) for t in own) else after)

    for i in items:
        title, due = flat(i["title"]), date.fromisoformat(i["due"])
        longer = [t for t in own if t != title and title in t]    # “Drawing 1” isn't named by “Drawing 10”
        hits = [n for n, line in enumerate(lines) if holds_phrase(title, without(longer, line))]
        if not hits:
            problems.append(f"It leaves out {i['id']}, “{i['title']}”.")
        elif not any(_same(d, due) for n in hits for d in find_dates(line_and_next(n))):
            problems.append(f"{i['id']} doesn't show its due date, {pretty(due)}, next to it.")
    for title in sorted(other_titles):
        if flat(title) not in own and holds_phrase(flat(title), free) and not any(flat(title) in t for t in own):
            problems.append(f"It mentions “{title}”, which isn't in this email.")

    # no invented dates or deadlines
    known = [date.fromisoformat(d) for i in items for d in (i["due"], i["last_reminder"]) if d]
    noted = [d for i in items for d in find_dates(i["notes"])]
    for found in find_dates(free):
        if not any(_same(found, d) for d in known) and not any(found[:2] == n[:2] for n in noted):
            problems.append(f"“{found[3]}” isn't a date in the register for these items.")
    for m in [*VAGUE_DEADLINE.finditer(free), *LOOSE_DEADLINE.finditer(free)]:
        problems.append(f"“{m.group(0)}” sets a deadline that isn't in the register.")

    # numbers must match
    overdue = {i["days_overdue"] for i in items}
    for m in re.finditer(r"\b(\d+|" + "|".join(WORDS) + r")[- ]days?\b", free):
        number = int(m.group(1)) if m.group(1).isdigit() else WORDS[m.group(1)]
        if number not in overdue:
            problems.append(f"“{m.group(0)}” doesn't match how late these items are.")
    for m in re.finditer(r"\b(\d+|" + "|".join(WORDS) + r"|a) (weeks?|months?) (?:late|overdue|behind|past)\b", free):
        number = {"a": 1}.get(m.group(1)) or (int(m.group(1)) if m.group(1).isdigit() else WORDS[m.group(1)])
        size = 7 if m.group(2).startswith("week") else 30
        if not any(abs(days - number * size) < size / 2 for days in overdue):
            problems.append(f"“{m.group(0)}” doesn't match how late these items are.")
    sent = {i["reminders"] for i in items}
    for m in re.finditer(r"\b(" + "|".join(ORDINALS) + r") (?:reminder|follow-up|notice|request|email|message)\b", free):
        if ORDINALS[m.group(1)] - 1 not in sent:
            problems.append(f"“{m.group(0)}” doesn't match the reminders already sent.")
    for m in re.finditer(r"\b(?:i|we)(?:'ve| have)?(?: already| now)? (?:written|emailed|asked|chased|contacted|reminded|followed up|reached out|checked in)\b"
                         r"[^.!?]{0,60}?(more than )?\b(once|twice|(\d+|" + "|".join(WORDS) + r") times)\b", free):
        word = m.group(3) or {"once": "one", "twice": "two"}[m.group(2)]
        number = int(word) if word.isdigit() else WORDS[word]
        right = max(sent) > number if m.group(1) else max(sent) >= 2 if number < 0 else number in sent
        if not right:
            problems.append(f"“{m.group(0)}” doesn't match the reminders already sent.")
    for m in re.finditer(r"\b(\d+|" + "|".join(WORDS) + r") (?:\w+ )?(?:reminders|follow-ups|notices)\b", free):
        number = int(m.group(1)) if m.group(1).isdigit() else WORDS[m.group(1)]
        if number not in sent:
            problems.append(f"“{m.group(0)}” doesn't match the reminders already sent.")

    never = [i for i in items if not i["reminders"]]
    if never and len(never) < len(items):
        chased = [flat(i["title"]) for i in items if i["reminders"]]
        for sentence in re.split(r"[.!?:]\s|\n+", "\n".join(lines)):
            named = any(holds_phrase(t, sentence) for t in chased) or re.search(r"\bfirst (?:\w+ )?items?\b", sentence)
            if CHASED.search(without(given, sentence)) and SEVERAL.search(without(given, sentence)) and not named:
                problems.append(f"“{sentence.strip()}” reads as if every item was chased before, but “{never[0]['title']}” never was. "
                                "Name the item that was.")

    # right tone and content for the stage
    if stage == "Reminder 1":
        problems += [f"“{m.group(0)}” is too firm for a friendly first reminder." for m in TOO_FIRM.finditer(free_body)]
        if re.search(r"\b(?:previous|earlier|second|another|follow-up) (?:reminder|email|message)s?\b", free):
            problems.append("It refers to earlier reminders, but none were sent.")
    elif not ASKS_DATE.search(re.sub(r"\bdue date\b", "", flat(body))):
        problems.append("It doesn't ask for a delivery date.")
    if stage == "Escalate":
        for i in items:
            if i["stage"] == "Escalate" and i["blocking"] and flat(i["blocking"]) not in low:
                problems.append(f"It doesn't say that {i['id']} is holding up “{i['blocking']}”.")
    if plan["cc"]:
        if flat(plan["cc"]["name"]) not in flat(body):
            problems.append(f"It doesn't say that {plan['cc']['name']} is copied.")
    elif COPYING.search(free_body):
        problems.append("It says someone is copied, but nobody is.")

    # nothing that needs a source we don't have
    problems += [f"“{m.group(0)}” isn't in the register. The delay is on their side, and no call or agreement is on file."
                 for m in OUR_FAULT.finditer(free_body)]
    problems += [f"“{m.group(0)}” is a threat or legal claim." for m in THREATS.finditer(free)]
    problems += [f"“{m.group(0)}” is a cost or consequence that isn't in the register." for m in CONSEQUENCES.finditer(free)]
    if re.search(r"\[[^\]]*\]|\{[^}]*\}|<[^>]*>|\btbd\b|\bx{2,}\b", free):
        problems.append("It has an unfilled placeholder.")
    if re.search(r"https?://|www\.|[$€£]\s?\d|\S+@\S+|\b\d{3}[-.]\d{3}[-.]\d{4}\b", free):
        problems.append("It has a link, address, phone number or amount that isn't in the register.")
    return list(dict.fromkeys(problems))


def check_reply_updates(updates: list[dict], reply: str, open_ids: set[str], today: date) -> tuple[list[dict], list[dict]]:
    """Splits AI suggestions into ones backed by the reply and ones we refuse to show as fact."""
    good, rejected, seen, source = [], [], set(), flat(reply)
    for u in updates:
        kind, quote, item_id = str(u.get("kind", "")), str(u.get("quote") or "").strip(), str(u.get("item_id", ""))
        why = None
        if item_id not in open_ids:
            why = f"{item_id or 'An item'} isn't one of this person's open items."
        elif kind not in ("received", "promised", "question", "other"):
            why = f"“{kind}” isn't a type of update the tool knows."
        elif len(quote) < 4 or flat(quote).strip(" .\"'") not in source:
            why = "The quote it relied on isn't in the reply."
        elif ORDERS.search(flat(quote)):
            why = f"The words it relied on for {item_id} tell the tool what to do. They aren't news about the item."
        elif kind == "received" and (not DELIVERED.search(flat(quote)) or NOT_YET.search(flat(quote))):
            why = f"It suggested {item_id} was received, but “{quote}” doesn't say it was sent."
        elif item_id in seen:
            why = f"It suggested more than one update for {item_id}."
        if why:
            rejected.append({**u, "why": why})
            continue
        seen.add(item_id)
        clean = {"item_id": item_id, "kind": kind, "quote": quote,
                 "summary": str(u.get("summary") or "")[:240], "date": None, "warning": None}
        if kind == "promised":
            clean["date"], clean["warning"] = _promised(u.get("date"), quote, today)
        good.append(clean)
    return good, rejected


def _promised(value, quote: str, today: date) -> tuple[str | None, str | None]:
    """Accept a promised date only if the person's own words support it."""
    unclear, low = "No exact date in their words. Ask them for one.", flat(quote)
    # Code works out a weekday itself, because AI models miscount them.
    days = [n for n, name in enumerate(DAYS) if re.search(rf"\b{name}\b", low)]
    if len(days) == 1 and not find_dates(quote) and not re.search(r"\b(?:next|last|after|following|every|not)\b", low):
        nearest = today + timedelta(days=(days[0] - today.weekday() - 1) % 7 + 1)
        return nearest.isoformat(), f"Worked out from “{DAYS[days[0]].title()}”. Check that it's the right week."
    try:
        promised = date.fromisoformat(str(value))
    except ValueError:
        return None, unclear
    if promised < today:
        return None, f"The date it found, {pretty(promised)}, is already past. Check with them."
    if any(_same(d, promised) for d in find_dates(quote)):
        return promised.isoformat(), None
    if find_dates(quote):
        return None, "The date it found doesn't match their words."
    if re.search(r"\btomorrow\b", low) and promised == today + timedelta(days=1):
        return promised.isoformat(), "Worked out from “tomorrow”, counted from today's date in Settings."
    if re.search(r"\btoday\b", low) and promised == today:
        return promised.isoformat(), "Worked out from “today”, using the date in Settings."
    return None, unclear
