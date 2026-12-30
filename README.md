# Outstanding Items Chaser

A web app for project managers who are waiting on many people for drawings, reports and sign-offs. It finds what's overdue, drafts one reminder email per person, and waits for the manager to approve each one.

This is a hackathon prototype that uses made-up data. **It never sends email.**

## The problem

A project manager can be waiting on dozens of items from consultants, agencies and their own team. Someone has to check the register, work out who is late, remember who was already reminded, and write each email in the right tone. When that slips, permits and approvals slip with it.

## How it helps

1. Load the Excel register. Missing tabs, missing columns and unreadable cells get a clear message.
2. See what's overdue by person and by project, with a count for each stage: Reminder 1 (friendly), Reminder 2 (firm), Escalate or Wait.
3. Draft one email per person, at the highest stage among their items. Escalations copy the right contact.
4. Edit, approve or skip each email, and mark items received.
5. Save a new Excel file with the changes and a log of what happened.

It also reads a pasted reply and suggests updates, lists items due soon, and keeps your work between sessions. **Undo** takes back any of the last 20 decisions.

## Install and run

You need [Python](https://www.python.org/downloads/) 3.11 or newer. Download or clone this repository, open a terminal in its folder, and run:

**Windows**

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python app.py
```

**Mac or Linux**

```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Open http://127.0.0.1:5000 and click **Load the sample**.

If port 5000 is taken, set another one first: `$env:PORT=5001` in PowerShell, `set PORT=5001` in Command Prompt, or `export PORT=5001` on a Mac or Linux.

## API keys

The app works without a key, using a plain template that is labelled "not AI". To draft with AI:

1. Copy `.env.example` to `.env`.
2. Add a free key from [Google AI Studio](https://aistudio.google.com/apikey), [Groq](https://console.groq.com/keys), or both. With both, there is a backup when one is busy, and a second model can check each email.

`.env` is ignored by Git. Never commit it.

## How it works

| Job | Done by |
|---|---|
| Overdue items, stages, who to copy | Plain code, using the rules in the Settings tab |
| Writing emails, reading replies | AI, with a template as the fallback |
| Checking the AI's work | Plain code, then a second AI model |
| Approving, skipping, fixing details | A person |

**Checks in code.** Each email must list every item with its own due date. Dates, names, copies, reminder counts and lateness must match the register, and invented deadlines are rejected. A failed draft goes back to the AI with the reasons, then to another model, then to the template. A person's edits are checked too.

**Second AI model.** It looks for claims that code can't recognise, such as "the crew is standing idle". A model never reviews its own draft.

**Pasted replies.** Every suggestion must quote the reply word for word, and a person applies it.

### Tricky cases

| Case in the sample | What the app does |
|---|---|
| One person with four items at three stages | One email at the highest stage, listing all four |
| Nobody to escalate to | Firm email that copies no one, and a warning |
| No email address | Held for a person, with the note on file |
| No due date | Not called overdue; asks for a date |
| Due before it was requested | Held until a person checks the date; days late shows as unclear |
| Items requested by two people | Sent from the person with the most urgent item, with a warning |

### Files

| File | What's in it |
|---|---|
| `app.py` | Local web server, autosave and undo |
| `rules.py` | Reads the Excel file, decides each stage, saves the updated file |
| `ai.py` | Prompts, model order and fallback |
| `checks.py` | Fact checks on emails and replies |
| `static/` | The web page, with no build step |
| `tests/` | Offline tests and the live AI test set |
| `docs/ai-test-results/` | Saved results of the live AI tests |

## Testing

```
.venv\Scripts\python -m unittest tests.test_rules tests.test_checks
.venv\Scripts\python tests\ai_test_set.py
```

On a Mac or Linux, use `.venv/bin/python` and forward slashes.

- **Offline tests:** the first command runs 54 tests and needs no key. The expected stage of all 24 overdue items was worked out from the brief, not copied from the app.
- **Planted mistakes:** 41 mistakes are planted in good emails and all are caught. Seven true statements are checked too, so they aren't blocked. The **Test results** tab runs these again each time you open it.
- **Live AI tests:** the second command makes real AI calls and takes a few minutes. Results are saved in [docs/ai-test-results](docs/ai-test-results), misses included. The second AI caught 5 of 5 invented claims in the latest run and 4 of 5 in an earlier one.
- **What testing changed:** in one live run, 2 of 13 emails claimed reminders for items that had never been chased, and both checks missed it. Code now looks for that.

## Limits

- It doesn't send email, read an inbox or connect to a calendar. Approving only logs the email.
- It's for one person on one computer. Work is kept unencrypted in `autosave.json`, and **Start over** deletes it.
- Date and delivery-word checks understand English only. For a date in a French reply, the app asks a person instead of guessing.
- AI can misread a pasted reply, such as taking a board meeting date for a delivery date. Nothing changes until a person accepts the suggestion.
- The checks can't catch every made-up claim. The manager's approval is the last check.
- Free AI plans limit calls, so a draft can be slow, miss its second check or fall back to the template. The page says when that happens.
- Don't use real names yet. The facts in each email go to Google or Groq, and free plans may use them to improve their products.

## Disclosures

- **Made up:** all people, companies, projects and addresses. The sample file came with the project brief, and "today" is fixed at December 29, 2026 in its Settings tab.
- **Mocked:** sending email. The AI drafts, checks and reply suggestions are real.
- **AI in the app:** Google `gemini-3.5-flash-lite`, and through Groq `openai/gpt-oss-120b`, `openai/gpt-oss-20b` and `qwen/qwen3.8-27b`.
- **AI used to build it:** Claude Code wrote the code, tests and documents under our direction.
- **Ready-made code:** Python, Flask and openpyxl.
