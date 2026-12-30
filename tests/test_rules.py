"""Rules, file handling and the web server. No AI and no internet needed."""
import http.client
import io
import sys
import tempfile
import unittest
import urllib.error
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai  # noqa: E402
import app as server  # noqa: E402
import rules  # noqa: E402

SAMPLE = (ROOT / "data" / "sample.xlsx").read_bytes()

# Worked out by hand from the brief and the Settings tab, not copied from the tool's output.
ESCALATE = {"OI-001", "OI-005", "OI-011", "OI-029"}
FIRM = {"OI-002", "OI-007", "OI-015", "OI-021", "OI-024", "OI-033", "OI-039"}
FRIENDLY = {"OI-003", "OI-004", "OI-009", "OI-012", "OI-025", "OI-031", "OI-035"}
WAIT = {"OI-006", "OI-017", "OI-027", "OI-037"}
HELD = {"OI-019", "OI-032"}


def changed(edit) -> bytes:
    wb = openpyxl.load_workbook(io.BytesIO(SAMPLE))
    edit(wb)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


class Rules(unittest.TestCase):
    def setUp(self):
        self.book = rules.load(SAMPLE)
        self.stages = {i.id: rules.stage(i, self.book) for i in self.book.items}

    def test_every_stage_matches_the_hand_worked_answer(self):
        want = {**dict.fromkeys(ESCALATE, "Escalate"), **dict.fromkeys(FIRM, "Reminder 2"), **dict.fromkeys(FRIENDLY, "Reminder 1"),
                **dict.fromkeys(WAIT, "Wait"), **dict.fromkeys(HELD, "Needs a person")}
        self.assertEqual({k: v for k, v in self.stages.items() if v}, want)
        self.assertEqual(len(want), 24)

    def test_due_today_is_not_overdue(self):
        item = self.book.item("OI-008")
        self.assertEqual(item.due, self.book.settings.today)
        self.assertFalse(rules.is_overdue(item, self.book.settings))

    def test_exactly_seven_days_is_long_enough(self):
        self.assertEqual((self.book.settings.today - self.book.item("OI-021").last_reminder).days, 7)
        self.assertEqual(self.stages["OI-021"], "Reminder 2")

    def test_one_email_per_person_at_the_highest_stage(self):
        plans = {p["to_name"]: p for p in rules.plan_emails(self.book)}
        self.assertEqual(len(plans), 13)
        avery = plans["Avery Stone"]
        self.assertEqual(avery["stage"], "Escalate")
        self.assertEqual([i["id"] for i in avery["items"]], ["OI-001", "OI-002", "OI-003", "OI-004"])
        self.assertEqual(avery["cc"]["name"], "Renee Okafor")
        self.assertTrue(any("Reid Calloway" in f for f in avery["flags"]))
        self.assertEqual([i["id"] for i in plans["Tomas Lindqvist"]["items"]], ["OI-005"])   # OI-006 is waiting

    def test_nobody_to_escalate_to_is_flagged_not_guessed(self):
        plans = {p["to_name"]: p for p in rules.plan_emails(self.book)}
        for name in ("Omar Haddad", "Wesley Tan"):
            self.assertIsNone(plans[name]["cc"])
            self.assertIn("Nobody to escalate to", plans[name]["flags"][0])

    def test_missing_details_are_flagged(self):
        why = {i.id: [h["kind"] for h in rules.holds(i, self.book)] for i in self.book.items if rules.holds(i, self.book)}
        self.assertEqual(why, {"OI-019": ["email"], "OI-020": ["due"], "OI-032": ["due"]})

    def test_waiting_ten_days_instead_of_seven(self):
        self.book.settings.gap_days = 10
        waiting = {i.id for i in self.book.items if rules.stage(i, self.book) == "Wait"}
        self.assertEqual(waiting, WAIT | {"OI-005", "OI-007", "OI-021", "OI-033"})

    def test_template_passes_the_checks_whatever_the_rules_are(self):
        people, titles = server.names_and_titles(self.book)
        for after in (1, 2, 3, 5):
            self.book.settings.escalate_after = after
            for plan in rules.plan_emails(self.book):
                with self.subTest(after=after, to=plan["to_name"]):
                    email = ai.template_email(plan)
                    self.assertEqual(server.check_email(email["subject"], email["body"], plan, people, titles), [])


class BadInput(unittest.TestCase):
    def test_not_an_excel_file(self):
        with self.assertRaisesRegex(rules.BadFile, "isn't an Excel"):
            rules.load(b"hello")

    def test_missing_tab_and_column_are_named(self):
        with self.assertRaisesRegex(rules.BadFile, "no Contacts tab"):
            rules.load(changed(lambda wb: wb.remove(wb["Contacts"])))
        with self.assertRaisesRegex(rules.BadFile, "Date due"):
            rules.load(changed(lambda wb: wb["Register"].__setitem__("K1", "Deadline")))

    def test_unreadable_cells_are_held_not_guessed(self):
        def edit(wb):
            wb["Register"]["K4"] = "sometime soon"
            wb["Register"]["N5"] = "a few"
            wb["Register"]["L6"] = "Maybe"
        book = rules.load(changed(edit))
        for item_id in ("OI-003", "OI-004", "OI-005"):
            self.assertTrue(rules.holds(book.item(item_id), book), item_id)
            self.assertNotIn(item_id, [i["id"] for p in rules.plan_emails(book) for i in p["items"]])

    def test_impossible_dates_and_settings_are_flagged_not_fatal(self):
        def edit(wb):
            wb["Register"]["K2"] = datetime(9999, 12, 31)
            wb["Register"]["O3"] = datetime(9999, 12, 31)
            wb["Register"]["C4"] = "x" * 5000
            for row in wb["Settings"].iter_rows():
                if row[0].value == "Heads-up window (days)":
                    row[1].value = 10 ** 9
            wb["Contacts"].append(["Avery Stone", "Other", "External", "someone.else@x.example", None, None])
        book = rules.load(changed(edit))
        rules.describe(book)
        for item_id in ("OI-001", "OI-002", "OI-003"):
            self.assertTrue(rules.holds(book.item(item_id), book), item_id)
        self.assertEqual(book.settings.heads_up_days, 3)
        self.assertEqual(len(book.warnings), 2)
        self.assertEqual(book.contacts["Avery Stone"].email, "avery.stone@corvane.example")

    def test_saving_again_keeps_the_earlier_change_log(self):
        first = rules.export(rules.load(changed(lambda wb: None)), [{"action": "Day one", "items": [], "detail": "x"}])
        second = rules.export(rules.load(first), [{"action": "Day two", "items": [], "detail": "y"}])
        log = openpyxl.load_workbook(io.BytesIO(second))["Change log"]
        self.assertEqual([row[0].value for row in log], ["What happened", "Day one", "Day two"])

    def test_saving_leaves_untouched_cells_alone(self):
        book = rules.load(changed(lambda wb: wb["Register"].__setitem__("K11", "=DATE(2026,12,1)")))
        saved = openpyxl.load_workbook(io.BytesIO(rules.export(book, [])))
        self.assertEqual(saved["Register"]["K11"].value, "=DATE(2026,12,1)")

    def test_nobody_is_copied_on_their_own_escalation(self):
        def edit(wb):
            for row in wb["Contacts"].iter_rows(min_row=2):
                if row[0].value == "Avery Stone":
                    row[4].value, row[5].value = "Avery Stone", row[3].value
        plan = next(p for p in rules.plan_emails(rules.load(changed(edit))) if p["to_name"] == "Avery Stone")
        self.assertIsNone(plan["cc"])

    def test_a_reminder_date_without_a_count_is_held(self):
        def edit(wb):
            wb["Register"]["N2"], wb["Register"]["O2"] = None, datetime(2026, 12, 28)
            wb["Register"]["K2"] = datetime(2026, 12, 20)
        book = rules.load(changed(edit))
        self.assertEqual(rules.stage(book.item("OI-001"), book), rules.NEEDS_FIX)

    def test_duplicate_id_is_flagged(self):
        book = rules.load(changed(lambda wb: wb["Register"].__setitem__("A4", "OI-001")))
        self.assertIsNotNone(book.item("OI-001 (row 4)"))
        self.assertTrue(rules.holds(book.item("OI-001 (row 4)"), book))


class Server(unittest.TestCase):
    """The approval steps, with the AI switched off so the template is used."""

    def setUp(self):
        self.web = server.app.test_client()
        ai.switched_off.update({"gemini", "groq"})
        self.state = self.post("/api/load?sample=1", {}).get_json()

    def tearDown(self):
        ai.switched_off.clear()

    def same(self, one, other):
        """Every answer has its own number. Everything else must match."""
        self.assertEqual({**one, "answer": 0}, {**other, "answer": 0})

    def post(self, path, body):
        return self.web.post(path, json=body, headers={"X-Chaser": "1"})

    def test_fallback_draft_then_approve_then_wait(self):
        email = "avery.stone@corvane.example"
        draft = self.post("/api/draft", {"email": email}).get_json()["drafts"][email]
        self.assertFalse(draft["ai"])
        after = self.post("/api/approve", {"email": email, "subject": draft["subject"], "body": draft["body"]}).get_json()
        item = next(i for i in after["items"] if i["id"] == "OI-001")
        self.assertEqual((item["reminders"], item["last_reminder"], item["stage"]), (3, "2026-12-29", "Wait"))
        self.assertIn("not sent", after["log"][-1]["detail"])
        self.assertEqual(self.post("/api/approve", {"email": email}).status_code, 409)   # can't approve twice

    def test_unchecked_or_failing_text_cannot_be_approved(self):
        email = "bianca.rossi@eastmere-hydro.example"
        draft = self.post("/api/draft", {"email": email}).get_json()["drafts"][email]
        body = draft["body"].replace("December 19", "December 12")
        self.assertEqual(self.post("/api/approve", {"email": email, "subject": draft["subject"], "body": body}).status_code, 409)
        edited = self.post("/api/draft/edit", {"email": email, "subject": draft["subject"], "body": body}).get_json()["drafts"][email]
        self.assertTrue(edited["problems"])
        self.assertEqual(self.post("/api/approve", {"email": email, "subject": draft["subject"], "body": body}).status_code, 409)

    def test_received_leaves_the_list_and_drops_the_old_draft(self):
        email = "avery.stone@corvane.example"
        self.post("/api/draft", {"email": email})
        after = self.post("/api/received", {"id": "OI-001"}).get_json()
        self.assertFalse(next(i for i in after["items"] if i["id"] == "OI-001")["overdue"])
        self.assertNotIn(email, after["drafts"])
        self.assertEqual(next(p for p in after["plans"] if p["to_email"] == email)["stage"], "Reminder 2")

    def test_fixing_details_releases_items(self):
        after = self.post("/api/fix", {"id": "OI-019", "email": "felix@merrowby.example"}).get_json()
        self.assertIn("Felix Arsenault", [p["to_name"] for p in after["plans"]])
        after = self.post("/api/fix", {"id": "OI-032", "due": "2026-12-21"}).get_json()
        bianca = next(p for p in after["plans"] if p["to_name"] == "Bianca Rossi")
        self.assertEqual([i["id"] for i in bianca["items"]], ["OI-031", "OI-032"])

    def test_export_keeps_changes_and_opens_again(self):
        self.post("/api/received", {"id": "OI-001"})
        saved = self.web.get("/api/export").data
        book = rules.load(saved)
        self.assertEqual((book.item("OI-001").status, book.item("OI-001").received), ("Received", date(2026, 12, 29)))
        self.assertIn("Change log", openpyxl.load_workbook(io.BytesIO(saved)).sheetnames)

    def test_odd_requests_get_a_clear_answer_not_a_crash(self):
        cases = [("/api/draft", []), ("/api/fix", {"id": "OI-020", "due": "0001-01-01"}), ("/api/settings", {"gap_days": 7.9}),
                 ("/api/reply/apply", {"id": "OI-001", "kind": "weird", "quote": "x"}),
                 ("/api/escalation", {"person": "Omar Haddad", "name": "Omar Haddad", "email": "someone@else.example"})]
        for path, body in cases:
            with self.subTest(path):
                answer = self.post(path, body)
                self.assertEqual(answer.status_code, 400)
                self.assertTrue(answer.get_json()["error"])

    def test_other_host_names_are_refused(self):
        for host in ("evil.example", "localhost.evil.example"):
            self.assertEqual(self.web.get("/api/state", headers={"Host": host}).status_code, 400)
        for host in ("127.0.0.1:5000", "localhost:5001"):
            self.assertEqual(self.web.get("/api/state", headers={"Host": host}).status_code, 200)

    def test_stage_counts_include_items_on_hold(self):
        count = lambda key, name: sum(i[key] == name for i in self.state["items"])
        self.assertEqual([count("rule_stage", s) for s in ("Reminder 1", "Reminder 2", "Escalate", "Wait")], [9, 7, 4, 4])
        held = [i["id"] for i in self.state["items"] if i["rule_stage"] and i["stage"] == "Needs a person"]
        self.assertEqual(set(held), HELD)
        self.assertTrue(all(i["rule_stage"] == "Reminder 1" for i in self.state["items"] if i["id"] in HELD))

    def test_log_keeps_names_and_rule_changes(self):
        self.post("/api/fix", {"id": "OI-019", "email": "felix@cedar.example"})
        log = self.post("/api/settings", {"gap_days": 10}).get_json()["log"]
        self.assertIn("Felix Arsenault", log[0]["detail"])
        self.assertIn("10 days between reminders", log[1]["detail"])

    def test_work_survives_a_restart_and_start_over_clears_it(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(server.app.config, AUTOSAVE=Path(folder) / "autosave.json"):
            self.post("/api/received", {"id": "OI-011"})
            self.post("/api/fix", {"id": "OI-020", "due": "2026-12-20"})
            before = self.post("/api/draft", {"email": "tara.nguyen@ourcompany.example"}).get_json()
            server.state.book, server.state.drafts, server.state.log = None, {}, []    # as if the tool was closed
            self.assertTrue(server.restore())
            self.same(self.web.get("/api/state").get_json(), before)
            self.assertEqual(self.web.get("/api/export").status_code, 200)
            self.assertFalse(self.post("/api/reset", {}).get_json()["loaded"])
            self.assertFalse(server.restore())
            (Path(folder) / "autosave.json").write_text("{broken", encoding="utf-8")
            self.assertFalse(server.restore())

    def test_a_damaged_autosave_is_kept_until_start_over(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(server.app.config, AUTOSAVE=Path(folder) / "autosave.json"):
            saved, damaged = Path(folder) / "autosave.json", Path(folder) / "autosave.damaged.json"
            saved.write_text("{broken", encoding="utf-8")
            self.assertFalse(server.restore())
            self.post("/api/load?sample=1", {})
            self.assertEqual(damaged.read_text(encoding="utf-8"), "{broken")
            self.assertTrue(server.restore())
            self.post("/api/reset", {})
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_undo_takes_back_each_decision(self):
        mail = "tara.nguyen@ourcompany.example"
        draft = self.post("/api/draft", {"email": mail}).get_json()["drafts"][mail]
        steps = [("/api/approve", {"email": mail, "subject": draft["subject"], "body": draft["body"]}), ("/api/received", {"id": "OI-011"}),
                 ("/api/skip", {"email": "avery.stone@corvane.example"}), ("/api/fix", {"id": "OI-020", "due": "2026-12-20"}),
                 ("/api/settings", {"gap_days": 10}),
                 ("/api/reply/apply", {"id": "OI-001", "kind": "other", "quote": "a note"})]
        for path, body in steps:
            with self.subTest(path):
                before = self.web.get("/api/state").get_json()
                self.assertEqual(self.post(path, body).status_code, 200)
                self.same(self.post("/api/undo", {}).get_json(), before)
        self.assertEqual(self.post("/api/undo", {}).status_code, 409)
        self.assertEqual(self.post("/api/received", {"id": "OI-010"}).status_code, 409)    # already received
        self.assertEqual(self.post("/api/undo", {}).status_code, 409)                       # so nothing to undo

    def test_models_that_copy_a_schema_get_an_example_instead(self):
        self.assertEqual(ai.example(ai.REVIEW_SCHEMA), {"unsupported": [{"quote": "...", "reason": "..."}]})
        self.assertEqual(ai.example(ai.REPLY_SCHEMA)["updates"][0]["kind"], "received or promised or question or other")

    def test_second_ai_can_be_asked_again(self):
        mail = "tara.nguyen@ourcompany.example"
        self.post("/api/draft", {"email": mail})
        self.assertEqual(self.post("/api/draft/review", {"email": mail}).status_code, 503)  # AI is off in these tests
        found = {"ran": True, "model": "test", "unsupported": []}
        with patch.object(ai, "review_email", lambda *_: found):
            self.assertEqual(self.post("/api/draft/review", {"email": mail}).get_json()["drafts"][mail]["review"], found)

    def test_typed_text_never_becomes_a_formula(self):
        self.post("/api/escalation", {"person": "Omar Haddad", "name": "=2+2", "email": "x@y.example"})
        saved = openpyxl.load_workbook(io.BytesIO(self.web.get("/api/export").data))
        self.assertEqual([c.value for sheet in saved for row in sheet for c in row if c.data_type == "f"], [])

    def test_skipping_while_the_ai_writes_is_respected(self):
        email = "tara.nguyen@ourcompany.example"

        def slow(plan, *_):
            self.post("/api/skip", {"email": email})
            return {**ai.template_email(plan), "model": ai.TEMPLATE, "ai": False, "history": []}
        with patch.object(ai, "write_email", slow):
            answer = self.post("/api/draft", {"email": email}).get_json()
        self.assertIn(email, answer["skipped"])
        self.assertNotIn(email, answer["drafts"])

    def test_no_internet_or_a_refused_key_never_makes_you_wait(self):
        plan = rules.plan_emails(server.state.book)[0]
        for error in (urllib.error.URLError("offline"), urllib.error.HTTPError("u", 401, "no", {}, None), http.client.IncompleteRead(b"")):
            with self.subTest(repr(error)), patch.dict("os.environ", {"GEMINI_API_KEY": "x", "GROQ_API_KEY": "x"}), \
                    patch.dict(ai._resting, clear=True), patch.object(ai, "switched_off", set()), \
                    patch.object(ai, "_post", side_effect=error) as post, patch.object(ai.time, "sleep") as sleep:
                self.assertEqual(ai.write_email(plan, set(), set())["model"], ai.TEMPLATE)
                self.assertEqual(post.call_count, len(ai.WRITERS))
                sleep.assert_not_called()
        ai._hopeless.clear()

    def test_env_file_encodings(self):
        for encoding in ("utf-8", "utf-8-sig", "utf-16"):
            with self.subTest(encoding), tempfile.TemporaryDirectory() as folder, patch.dict("os.environ"):
                path = Path(folder) / ".env"
                path.write_text("CHASER_TEST=abc", encoding=encoding)
                ai.load_env(path)
                self.assertEqual(ai.os.environ.pop("CHASER_TEST", None), "abc")

    def test_hidden_characters_cannot_break_saving(self):
        self.post("/api/reply/apply", {"id": "OI-002", "kind": "other", "quote": "bell \x07 and half an emoji \ud83d"})
        self.assertEqual(self.web.get("/api/export").status_code, 200)

    def test_a_file_that_fails_leaves_the_open_one_alone(self):
        before = self.web.get("/api/state").get_json()
        with patch.object(rules, "describe", side_effect=rules.BadFile("no")):
            self.assertEqual(self.post("/api/load?sample=1", {}).status_code, 400)
        self.same(self.web.get("/api/state").get_json(), before)

    def test_changed_rules_are_kept_in_the_saved_file(self):
        self.post("/api/settings", {"gap_days": 10, "escalate_after": 3, "heads_up_days": 5})
        again = rules.load(self.web.get("/api/export").data).settings
        self.assertEqual((again.gap_days, again.escalate_after, again.heads_up_days), (10, 3, 5))

    def test_other_websites_cannot_press_buttons(self):
        self.assertEqual(self.web.post("/api/received", json={"id": "OI-001"}).status_code, 403)

    def test_busy_model_falls_through_to_the_next(self):
        ai.switched_off.clear()
        plan = next(p for p in rules.plan_emails(rules.load(SAMPLE)) if p["to_name"] == "Bianca Rossi")
        good = ai.template_email(plan)

        def fake(provider, model, *_):
            if provider == "gemini":
                raise ai.AIUnavailable("busy")
            return good
        with patch.object(ai, "ask", fake):
            result = ai.write_email(plan, set(), set())
        self.assertEqual((result["ai"], result["model"]), (True, "openai/gpt-oss-120b"))

    def test_waits_for_a_busy_service_before_using_the_template(self):
        ai.switched_off.clear()
        plan = next(p for p in rules.plan_emails(rules.load(SAMPLE)) if p["to_name"] == "Bianca Rossi")
        answers = iter([ai.AIUnavailable("busy")] * len(ai.WRITERS) + [ai.template_email(plan)])

        def fake(*_):
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            return answer
        with patch.object(ai, "ask", fake), patch.object(ai, "wait_for_slot", lambda *_: 5) as _:
            self.assertTrue(ai.write_email(plan, set(), set())["ai"])


if __name__ == "__main__":
    unittest.main()
