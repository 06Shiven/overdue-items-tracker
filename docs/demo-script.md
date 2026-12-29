# Demo script

Target: about 2 minutes 45 seconds. Nothing after 3 minutes is scored.

## Before recording

1. Click **Start over** in the tool, so it opens on the empty page.
2. Open `http://127.0.0.1:5000` in a clean browser window: no bookmarks, no other tabs, no profile picture.
3. Record that window only, camera off. Don't show the terminal, a file picker or the desktop, because they can show your name.
4. Turn off notifications.

## Steps

| Time | Do | Say |
|---|---|---|
| 0:00 | Show the empty page | "Project managers wait on dozens of people for drawings, reports and sign-offs. This tool finds what's late and drafts the reminders. A person approves every one." |
| 0:10 | **Step 1.** Click **Load the sample** | "This is the Excel file we were given: 42 made-up items." |
| 0:18 | **Step 2.** Scroll the Overdue list, then click **By project** | "24 are overdue, by person and by project. Plain code applies the rules from the Settings tab, not AI. Four were chased recently, so the tool waits." |
| 0:40 | Open **Needs a person** | "It doesn't guess. One has no email address, one has no due date, and one was due before it was requested." |
| 0:55 | Open **Emails**, click **Draft all with AI** | "AI writes one email per person. Code then checks every item, date, name and deadline, and a second AI looks for invented claims." |
| 1:10 | **Step 3.** Click **Compare two** | "Here's a friendly first reminder next to a firm escalation." |
| 1:25 | Click **Back to the list**, open **Avery Stone** | "Tricky case: four items at three different stages. One email, at the highest stage, copying the escalation contact." |
| 1:35 | Add "by Friday" to the message, click **Check my edits** | "If anyone, AI or human, adds a deadline that isn't in the register, it's caught." |
| 1:48 | Remove it, **Check my edits**, then **Approve** | **Step 4.** "Approved and logged. Nothing is really sent." |
| 1:56 | Open **Overdue**, click **Mark received** on one item | "Received, and it leaves the list." |
| 2:03 | Open **Read a reply**, choose **Avery Stone**, paste the reply below, click **Read with AI** | "Our best extra: paste a reply, and AI suggests the updates. Each one must quote the person's own words." |
| 2:20 | Open **Test results**. Don't open GitHub: the account name shows at the top of the page | "Here's how well it works. Code catches all 41 mistakes we planted. The second AI caught 5 of 5 invented claims in the last run, 4 of 5 in one before it, and reading replies got 9 of 12 right." |
| 2:35 | End | "It doesn't send email or read inboxes, and its date checks only understand English." |

Reply to paste:

> Hi Dana, the stormwater response is attached. The grading plan needs one more review, you'll have it January 6.

## If the AI services are busy

Each Groq model allows 100 requests a day, and one **Draft all with AI** uses about 13 of the second AI's. Do no more than two full practice runs before recording.

The tool tries three models in turn. If all fail, it fills in a plain template and labels it "not AI". Don't present that as AI. Wait a minute and click **Write it again**.
