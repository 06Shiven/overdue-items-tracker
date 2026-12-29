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
from tests.planted import FINE, LOOSE, PLANTED, run  # noqa: E402

BOOK = rules.load((ROOT / "data" / "sample.xlsx").read_bytes())
PLANS = {p["to_name"]: p for p in rules.plan_emails(BOOK)}
PEOPLE, TITLES = server.names_and_titles(BOOK)
TODAY = date(2026, 12, 29)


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

    def renamed(self, *titles):
        first = PLANS["Tara Nguyen"]["items"][0]
        plan = {**PLANS["Tara Nguyen"], "items": [{**first, "id": f"T-{n}", "title": t} for n, t in enumerate(titles)]}
        return plan, ai.template_email(plan)

    def test_odd_item_names_are_not_mistakes(self):
        for title in ("Door schedule 1/2", "Minutes of March 3, 2025 meeting", "Permit [rev 2]", "Notice of termination", "Invoice for $400", "Analysis"):
            with self.subTest(title):
                plan, mail = self.renamed(title)
                self.assertEqual(check_email(mail["subject"], mail["body"], plan, PEOPLE | {"Ana"}, TITLES), [])

    def test_drawing_10_does_not_count_as_drawing_1(self):
        plan, mail = self.renamed("Drawing 1", "Drawing 10")
        body = "\n".join(line for line in mail["body"].splitlines() if not line.startswith("- Drawing 1 "))
        self.assertTrue(any("leaves out" in p for p in check_email(mail["subject"], body, plan, PEOPLE, TITLES)))

    def test_reminders_cannot_be_claimed_for_an_item_never_chased(self):
        # Both false openings were written by the live AI, and both got past the checks at the time.
        for name, item, false in (("Omar Haddad", "Traffic impact study, final", "I have not heard back after sending two reminders regarding our pending items."),
                                  ("Colette Baird", "Consolidated 2nd submission comments", "I am following up on my earlier reminder regarding a couple of pending items.")):
            for opening, fine in ((false, False), (f"I am following up on my earlier reminder about the {item}.", True)):
                with self.subTest(opening):
                    lines = ai.template_email(PLANS[name])["body"].split("\n")
                    lines[2] = opening
                    found = check_email("Update needed", "\n".join(lines), PLANS[name], PEOPLE, TITLES)
                    self.assertEqual(found == [], fine, found)

    def test_small_words_typed_twice_are_fixed(self):
        self.assertEqual(ai.tidy("Offer, due due December 19. I had had it.", {"items": []}), "Offer, due December 19. I had had it.")

    def test_results_tab_shows_the_same_answers(self):
        rows = run(BOOK, PEOPLE, TITLES)
        self.assertEqual(len(rows), len(PLANTED) + len(LOOSE) + len(FINE))
        self.assertEqual([r["what"] for r in rows if not r["right"]], [])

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
