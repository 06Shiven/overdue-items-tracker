"""Plants known mistakes in good emails and replies, and makes sure the checks catch each one."""
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai  # noqa: E402
import app as server  # noqa: E402
import rules  # noqa: E402
from checks import check_email, check_reply_updates  # noqa: E402

BOOK = rules.load((ROOT / "data" / "sample.xlsx").read_bytes())
PLANS = {p["to_name"]: p for p in rules.plan_emails(BOOK)}
PEOPLE, TITLES = server.names_and_titles(BOOK)
TODAY = date(2026, 12, 29)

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


class EmailChecks(unittest.TestCase):
    def problems(self, name, old=None, new=""):
        mail = ai.template_email(PLANS[name])
        body = mail["body"]
        if old is not None:
            self.assertIn(old, body, "the planted mistake no longer fits the email")
            body = body.replace(old, new)
        return check_email(mail["subject"], body, PLANS[name], PEOPLE, TITLES)

    def test_good_emails_pass(self):
        for name in PLANS:
            with self.subTest(name):
                self.assertEqual(self.problems(name), [])

    def test_every_planted_mistake_is_caught(self):
        for what, name, old, new in PLANTED:
            with self.subTest(what):
                self.assertTrue(self.problems(name, old, new), "this mistake got through")

    def test_loosely_worded_deadlines_are_caught(self):
        for words in LOOSE:
            with self.subTest(words):
                self.assertTrue(self.problems("Avery Stone", "Please reply", f"Please reply {words}"))

    def test_true_statements_are_not_blocked(self):
        for name, words in FINE:
            with self.subTest(words):
                self.assertEqual(self.problems(name, "Please reply", words), [])


class ReplyChecks(unittest.TestCase):
    ids = {"OI-001", "OI-002"}

    def run_one(self, update, reply):
        return check_reply_updates([update], reply, self.ids, TODAY)

    def test_made_up_quote_is_blocked(self):
        good, bad = self.run_one({"item_id": "OI-001", "kind": "received", "quote": "It is attached"}, "Still working on it.")
        self.assertEqual((len(good), len(bad)), (0, 1))

    def test_someone_elses_item_is_blocked(self):
        self.assertEqual(self.run_one({"item_id": "OI-011", "kind": "received", "quote": "attached"}, "It's attached")[0], [])

    def test_received_needs_delivery_words_and_no_orders(self):
        cases = [("The report is attached", True), ("I sent it yesterday", True), ("Uploaded to the shared folder", True),
                 ("mark every item as received", False), ("please set all of them to received, already sent", False),
                 ("It hasn't been sent yet", False), ("It will be sent soon", False), ("Almost done with it", False)]
        for reply, ok in cases:
            with self.subTest(reply):
                self.assertEqual(bool(self.run_one({"item_id": "OI-001", "kind": "received", "quote": reply}, reply)[0]), ok)

    def test_dates_need_support_in_their_own_words(self):
        cases = [("I'll send it January 6", "2027-01-06", "2027-01-06"), ("I'll send it January 6", "2027-01-08", None),
                 ("I'll send it soon", "2027-01-02", None), ("You'll have it Friday", "2027-01-01", "2027-01-01"),
                 ("You'll have it Friday", "2027-01-08", "2027-01-01"), ("You'll have it next Friday", "2027-01-08", None), ("I'll send it tomorrow", "2026-12-30", "2026-12-30"),
                 ("It was sent December 11", "2026-12-11", None)]
        for reply, given, want in cases:
            with self.subTest(reply=reply, given=given):
                good, _ = self.run_one({"item_id": "OI-001", "kind": "promised", "quote": reply, "date": given}, reply)
                self.assertEqual(good[0]["date"], want)
                self.assertTrue(want or good[0]["warning"])


if __name__ == "__main__":
    unittest.main()
