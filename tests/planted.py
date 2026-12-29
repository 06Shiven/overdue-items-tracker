"""Mistakes planted in good emails. Used by the offline tests and by the tool's Test results tab."""
import ai
import rules
from checks import check_email

# (what is wrong, whose email, text to replace, replacement)
PLANTED = [
    ("wrong due date", "Avery Stone", "due December 15, 2026", "due December 16, 2026"),
    ("item left out", "Avery Stone", "- Servicing brief update (Project Birch), due December 22, 2026\n", ""),
    ("item swapped for someone else's", "Avery Stone", "Servicing brief update", "Traffic impact study, final"),
    ("two due dates swapped", "Omar Haddad", "due December 23, 2026", "due December 1, 2026"),
    ("invented deadline date", "Avery Stone", "delivery date for each item", "delivery date for each item by January 4, 2027"),
    ("invented weekday deadline", "Bianca Rossi", "when you can", "by Friday"),
    ("invented short deadline", "Avery Stone", "delivery date for each item", "delivery date for each item within 48 hours"),
    ("wrong person named", "Avery Stone", "Renee Okafor is copied", "Hannah Weiss is copied"),
    ("claims a copy that isn't there", "Omar Haddad", "Please reply", "I have copied your manager. Please reply"),
    ("doesn't say who is copied", "Avery Stone", "Renee Okafor is copied on this email.", ""),
    ("wrong lateness", "Avery Stone", "we're still waiting for", "these are 30 days late, and we're still waiting for"),
    ("wrong reminder count", "Avery Stone", "Our earlier reminders", "Our five earlier reminders"),
    ("doesn't say what is held up", "Tomas Lindqvist", ". This is holding up: Foundation permit", ""),
    ("threat", "Margot Leclerc", "Please reply", "We may take legal action. Please reply"),
    ("too harsh for a first reminder", "Tara Nguyen", "Could you send this over when you can", "You must send this immediately"),
    ("mentions reminders never sent", "Tara Nguyen", "A quick note", "Following my earlier reminder, a quick note"),
    ("no delivery date asked for", "Margot Leclerc", "Please reply with a delivery date for each item.", "Please look at this."),
    ("signed by the wrong person", "Bianca Rossi", "Thank you,\nReid Calloway", "Thank you,\nDana Kessler"),
    ("placeholder left in", "Bianca Rossi", "I hope you're well.", "I hope you're well. [add detail]"),
    ("blames our side", "Avery Stone", "Our earlier reminders haven't", "We missed the dates we discussed. Our earlier reminders haven't"),
    ("claims we agreed something", "Avery Stone", "Our earlier reminders haven't", "We've missed our date. Our earlier reminders haven't"),
    ("lateness wrong in weeks", "Avery Stone", "Please reply", "This is now six weeks late. Please reply"),
    ("wrong reminder number", "Avery Stone", "Please reply", "This is our fifth reminder. Please reply"),
    ("wrong count of messages", "Avery Stone", "Please reply", "I have written to you four times. Please reply"),
    ("invented cost", "Avery Stone", "Please reply", "This has cost us thousands. Please reply"),
    ("invented consequence", "Avery Stone", "Please reply", "We will find another supplier. Please reply"),
    ("invented phone number", "Bianca Rossi", "let me know", "call 613-555-0199 or let me know"),
]

# Deadlines nobody gave us, in the many ways people write them
LOOSE = ["by early January", "by the 5th", "by the end of January", "in two weeks", "by noon", "over the weekend", "before our next meeting",
         "by month-end", "by mid-January", "in 48 hours", "by January", "in a few days", "by 3 pm", "early in the new year"]
# True or harmless wording that must not be blocked
FINE = [("Avery Stone", "The first item is three weeks late. Please reply"), ("Avery Stone", "This is our third reminder about the first item. Please reply"),
        ("Avery Stone", "I have followed up twice. Please reply"), ("Avery Stone", "I have chased this more than once. Please reply"),
        ("Avery Stone", "You had mentioned December 11 and then December 18. Please reply"),
        ("Avery Stone", "I understand you're busy, but please reply"), ("Avery Stone", "If the date has changed, tell me why. Please reply")]


def run(book: rules.Book, people: set[str], titles: set[str]) -> list[dict]:
    """Plants every mistake in a correct email, runs the real checks, and reports what they said."""
    plans = {p["to_name"]: p for p in rules.plan_emails(book)}
    cases = [(what, name, old, new, True) for what, name, old, new in PLANTED]
    cases += [("invented deadline: " + words, "Avery Stone", "Please reply", f"Please reply {words}", True) for words in LOOSE]
    cases += [("true statement: " + words.removesuffix(" Please reply").removesuffix(", but please reply"), name, "Please reply", words, False)
              for name, words in FINE]
    rows = []
    for what, name, old, new, wrong in cases:
        mail = ai.template_email(plans[name])
        planted = old in mail["body"]
        said = check_email(mail["subject"], mail["body"].replace(old, new), plans[name], people, titles)
        rows.append({"what": what, "to": name, "mistake": wrong, "said": said, "right": planted and bool(said) == wrong})
    return rows
