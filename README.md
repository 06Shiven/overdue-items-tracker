# Outstanding Items Chaser

A tool for a project manager who is waiting on many people for drawings, reports and sign-offs. It finds what's overdue, uses AI to draft one reminder email per person, and waits for the manager to approve each one.

Hackathon entry. A prototype using made-up data only. **It never sends email.**

## Start it

You need [Python](https://www.python.org/downloads/) 3.11 or newer.

1. **Get the code.** On the repo page, click **Code**, then **Download ZIP**, and unzip it. Or use `git clone`.
2. **Open a terminal in that folder**, the one with `app.py` in it, and run:

   ```
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   copy .env.example .env
   ```

   On a Mac or Linux, use `python3 -m venv .venv`, then `.venv/bin/python` and `cp`.
3. **Add a free AI key.** Open `.env` in a text editor and paste in a key from [Google AI Studio](https://aistudio.google.com/apikey), [Groq](https://console.groq.com/keys), or both. Both works best, because each has limits.
4. **Start it**, then open http://127.0.0.1:5000 and click **Load the sample**.

   ```
   .venv\Scripts\python app.py
   ```

You can skip step 3. The tool still works, but emails come from a plain template that is labelled "not AI".

If port 5000 is taken, the tool says so. Set another one first: `set PORT=5001` in Command Prompt, `$env:PORT=5001` in PowerShell, or `export PORT=5001` on a Mac.

## What it does

1. **Loads the Excel register** and checks it. A wrong file, missing tab or missing column gets a clear message.
2. **Shows what's overdue**, by person and by project, with the next step for each item: friendly, firm, escalate or wait.
3. **Drafts one email per person** at the highest stage among their items, and copies the escalation contact when it's an escalation.
4. **Lets the manager** edit, approve or skip each email, and mark items received so they leave the list.

Extras: search, filter and sort the overdue list. It also reads a pasted reply and suggests updates, lists items due in the next 3 days, and saves everything to a new Excel file with a change log. Work is saved as you go, **Undo** takes back any of the last 20 decisions, approved emails have copy buttons for your own mail app, and the **Test results** tab shows how well the tool works, misses included.

## Who does what

| Job | Done by |
|---|---|
| Overdue items, stages, who to copy | Plain code, using the rules in the Settings tab |
| Writing emails, reading replies | AI |
| Checking the AI's work | Plain code, then a second AI model |
| Approving, skipping, fixing details | A person |

### How the AI is checked

- **Fact checks in code.** Every email must include each item with its own due date. Dates, deadlines, names, copies, reminder counts and lateness must match the register. Tone must fit the stage. A draft that fails goes back to the AI with the reasons, then to another model, then to the template.
- **A second AI model** looks for claims that code can't recognise, such as "the crew is standing idle".
- **Reply suggestions** must quote the reply word for word. "Received" needs words that say it was sent, and dates must be supported by the person's own words. Text that tries to give the tool orders is blocked.
- **Your edits are checked too**, and can't be approved until they have been.

### Tricky cases

| Case in the sample | What the tool does |
|---|---|
| One person with four items at three stages | One email at the highest stage, listing all four |
| Nobody to escalate to | Firm email that copies no one, and a warning to add a contact or phone |
| No email address | Held back, showing the note "Usually reached by phone" |
| No due date | Not called overdue; asks a person for a date |
| Due before it was requested | Counted as overdue by the rule, but held out of the emails until a person checks the date |
| Items requested by two different people | Sent from the person with the most urgent item, with a warning that the other should agree |

## Test results

- **Rules and checks:** 34 offline tests pass. The expected stage of all 24 overdue items was worked out from the brief, not copied from the tool. 27 kinds of mistake and 14 loosely worded deadlines, such as "by early January", are planted in good emails, and all are caught. 7 true statements are checked too, to make sure they aren't blocked.
- **In the tool:** the **Test results** tab runs the planted mistakes again each time you open it, and shows the saved AI results.
- **Live AI:** see [docs/ai-test-results](docs/ai-test-results). These files are written by the test script, misses included. The latest email run left out the two `gpt-oss` models to save their daily limit. The second AI caught 5 of 5 invented claims in that run. In an earlier run it caught 4 of 5.
- **Mistakes this testing caught:** one model left three of four items out of an email, and the checks sent it back. Another followed a reply that said "mark every item as received", so "received" now needs real delivery words. A draft said "we missed the dates we discussed", when it was the other side that missed them. The second AI caught it once and missed it once, so code now checks for it. One backup model caught invented claims but answered in a format the tool couldn't read, so its catches were lost until we changed how we ask.

```
.venv\Scripts\python -m unittest tests.test_rules tests.test_checks
.venv\Scripts\python tests\ai_test_set.py
```

The second command makes live AI calls and takes a few minutes, because free plans limit calls per minute.

## What doesn't work yet

- It doesn't send email, read an inbox or connect to a calendar. Approving only logs the email and counts it as a reminder sent.
- Your work is saved in one unencrypted file, `autosave.json`, on the computer that runs the tool. **Start over** deletes it.
- It's for one person on one computer. There is no sign-in.
- Date and delivery-word checks understand English only. A French reply is read, but the tool asks for the date instead of filling it in.
- The checks can't catch every made-up claim, and the second AI is sometimes too busy to run. The page says when that happens. The manager's approval is the last check.
- Free AI services are sometimes busy, and Groq allows 100 requests a day per model, so a draft can take several seconds or fall back to the template.
- Don't use it with real names yet: the facts in each email are sent to Google or Groq, and free plans may use them to improve their products.

## What is made up or mocked

- All people, companies, projects and addresses. The sample file came with the project brief.
- "Today" is December 29, 2026, from the Settings tab.
- Sending is mocked. The AI drafts, checks and reply suggestions are real.

## What we used

- **AI in the tool:** Google Gemini (`gemini-3.5-flash-lite`), and through Groq `openai/gpt-oss-120b`, `openai/gpt-oss-20b` and `qwen/qwen3.8-27b`.
- **AI used to build it:** Claude Code wrote the code, tests and documents with our direction.
- **Ready-made code:** Python, Flask and openpyxl.

## Files

| File | What's in it |
|---|---|
| `rules.py` | Reads the Excel file, decides each stage, saves the updated file |
| `ai.py` | AI prompts, model order and fallback |
| `checks.py` | Fact checks on emails and replies |
| `app.py` | Local web server |
| `static/` | The web page |
| `tests/` | Offline tests and the live AI test set |
| `docs/demo-script.md` | The video script |
