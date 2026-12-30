"use strict";
// The page only shows what the server works out. All text is added as text, never as HTML.

let data = { loaded: false };
let tab = "overdue", groupBy = "person", chosen = null, compare = null;
let results = null, approved = null, rulesOpen = false;
let find = { text: "", step: "", sort: "late" };
const reviewing = new Set();
let busy = new Set(), progress = null, reply = { person: "", text: "", result: null, busy: false };
const edits = {};   // unsaved typing, by recipient
const main = document.getElementById("main");

const STAGES = { "Reminder 1": ["Reminder 1", "friendly"], "Reminder 2": ["Reminder 2", "firm"], "Escalate": ["Escalate", "escalate"],
  "Wait": ["Wait", ""], "Needs a person": ["Needs a person", "fix"] };

function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === false || value == null) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "class") node.className = value;
    else if (key === "value") { node.value = value; if (tag === "input") node.defaultValue = value; }
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter(c => c != null && c !== false));
  return node;
}
const chip = stage => h("span", { class: "chip " + STAGES[stage][1] }, STAGES[stage][0]);
const day = iso => iso ? new Date(iso + "T12:00:00").toLocaleDateString("en-CA", { month: "short", day: "numeric", year: "numeric" }) : "none";
const button = (label, onclick, cls = "", disabled = false) => h("button", { type: "button", class: "btn " + cls, onclick, disabled }, label);
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

let toastTimer;
function toast(message, bad = false) {
  const box = document.getElementById("toast");
  box.textContent = message;
  box.className = "show" + (bad ? " bad" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.className = ""; }, bad ? 6000 : 3000);
}

const SLOW = ["/api/draft", "/api/draft/review", "/api/reply"];   // these wait for AI
async function call(path, body) {
  const form = body instanceof FormData, stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), SLOW.includes(path) ? 150000 : 20000);
  let response, answer;
  try {
    response = await fetch(path, body === undefined ? { signal: stop.signal } : { method: "POST", signal: stop.signal, body: form ? body : JSON.stringify(body),
      headers: form ? { "X-Chaser": "1" } : { "X-Chaser": "1", "Content-Type": "application/json" } });
    answer = await response.json();
  } catch { throw new Error(stop.signal.aborted ? "That took too long, so the page stopped waiting. Try again." : "The tool's server isn't answering. Is it still running?"); }
  finally { clearTimeout(timer); }
  if (!response.ok) {
    if (response.status === 409) setTimeout(refresh);    // something changed, perhaps in another tab, so show how things are now
    throw new Error(answer.error || "Something went wrong.");
  }
  return answer;
}
function take(answer) { if (!(answer.answer < data.answer)) data = answer; }   // answers can arrive out of order
async function refresh() { try { take(await call("/api/state")); render(); } catch { /* the first message already said what went wrong */ } }
const running = new Set();
async function act(path, body, done) {
  const same = path + (body instanceof FormData ? "" : JSON.stringify(body));
  if (running.has(same)) return false;   // a double click is one click
  running.add(same);
  try { take(await call(path, body)); if (done) toast(done); render(); return true; }
  catch (error) { toast(error.message, true); return false; }
  finally { running.delete(same); }
}
// Unsaved typing survives a refresh. It's kept for this browser tab only.
function remember() {
  try { sessionStorage.setItem("chaser", JSON.stringify({ work: data.work, edits, person: reply.person, text: reply.text, groupBy, find })); } catch { /* storage is off */ }
}
function recall() {
  let old = null;
  try { old = JSON.parse(sessionStorage.getItem("chaser")); } catch { /* nothing usable */ }
  if (!old || !data.loaded || old.work !== data.work) return;
  for (const [key, text] of Object.entries(old.edits)) if (data.drafts[key]) edits[key] = text;
  reply.person = old.person; reply.text = old.text; groupBy = old.groupBy; find = old.find;
}
const TABS = ["overdue", "emails", "fix", "reply", "log", "results"];
async function loadFile(file) {
  const work = data.loaded ? data.log.length + Object.keys(edits).length : 0;
  if (work && !confirm("Load a new file? This clears the open list, drafts and log. Save the updated Excel first if you need it.")) return;
  const form = new FormData();
  if (file) form.append("file", file);
  if (!await act(file ? "/api/load" : "/api/load?sample=1", form)) return;   // a bad file changes nothing
  clearPage();
  render();
  toast(`Loaded ${plural(data.counts.total, "item")}`);
}
function clearPage() {
  tab = "overdue"; approved = chosen = compare = null; reply = { person: "", text: "", result: null, busy: false };
  find = { text: "", step: "", sort: "late" }; progress = null; busy.clear();
  for (const key of Object.keys(edits)) delete edits[key];
}

const NO_KEY = "Add a free Gemini or Groq key to the .env file in the tool's folder. No restart is needed.";
const aiOn = () => data.ai_key && !data.ai_off;

// ---------- page frame ----------

function render() {
  const top = document.getElementById("counts"), tabs = document.getElementById("tabs");
  top.hidden = tabs.hidden = !data.loaded;
  document.getElementById("save").hidden = document.getElementById("reset").hidden = !data.loaded;
  const undo = document.getElementById("undo");
  undo.hidden = !data.can_undo; undo.title = data.can_undo ? `Undo: ${data.can_undo}` : "";
  if (!data.loaded) document.getElementById("fileline").textContent = "Finds what's overdue, drafts one reminder per person, and waits for your approval.";
  if (!data.loaded) { shown = ""; history.replaceState(null, "", location.pathname); main.replaceChildren(emptyView()); return; }
  if (location.hash !== "#" + tab) history[location.hash ? "pushState" : "replaceState"](null, "", "#" + tab);   // so Back changes tabs
  remember();
  document.getElementById("fileline").textContent = `${data.filename}. Today is treated as ${day(data.settings.today)}. ${data.autosaved ? "Changes are saved on this computer." : "Changes aren't being saved. Use Save updated Excel."}`;
  const c = data.counts;
  top.replaceChildren(...[[c.overdue, "overdue"], [data.plans.length, "people to remind now"], [c.waiting, "reminded recently, waiting"],
    [c.needs_person, "need a person to check"], [c.due_soon, `due in the next ${data.settings.heads_up_days} days`]]
    .map(([n, label]) => h("div", {}, h("b", {}, String(n)), label)));
  const list = [["overdue", "Overdue"], ["emails", `Emails (${data.plans.length})`], ["fix", `Needs a person (${c.needs_person})`],
    ["reply", "Read a reply"], ["log", `Log (${data.log.length})`], ["results", "Test results"]];
  tabs.replaceChildren(...list.map(([id, label]) => h("button", { type: "button", "aria-current": String(tab === id),
    onclick: () => { tab = id; render(); } }, label)));
  const typing = noteTyping();
  main.replaceChildren(...{ overdue: overdueView, emails: emailsView, fix: fixView, reply: replyView, log: logView, results: resultsView }[tab]().filter(Boolean));
  const now = tab + (tab === "emails" ? chosen : "");
  if (shown === now) typing();
  const people = main.querySelector(".people");
  if (people) { people.scrollTop = peopleAt; people.onscroll = () => { peopleAt = people.scrollTop; }; }
  const current = tabs.querySelector("[aria-current=true]");
  if (current.offsetLeft < tabs.scrollLeft || current.offsetLeft + current.offsetWidth > tabs.scrollLeft + tabs.clientWidth) tabs.scrollLeft = current.offsetLeft - 24;
  shown = now;
}
// The page is redrawn after every change. This puts back what was being typed, the cursor and the focus.
let shown = "", peopleAt = 0;
function noteTyping() {
  const at = document.activeElement, inside = main.contains(at), label = at.textContent;
  const typed = [...main.querySelectorAll("input[id]")].filter(i => i.id !== "search" && i.value !== i.defaultValue).map(i => [i.id, i.value, i.defaultValue]);
  const range = inside && at.id && [at.selectionStart, at.selectionEnd, at.scrollTop];
  const twins = () => [...main.querySelectorAll("button")].filter(b => b.textContent === label), place = inside && !at.id ? twins().indexOf(at) : -1;
  return () => {
    for (const [id, value, before] of typed) { const box = document.getElementById(id); if (box && box.defaultValue === before) box.value = value; }
    const again = !inside ? null : at.id ? document.getElementById(at.id) : twins()[place];
    if (!again) return;
    again.focus({ preventScroll: true });
    if (range && range[0] != null) { try { again.setSelectionRange(range[0], range[1]); again.scrollTop = range[2]; } catch { /* this kind of box has no cursor position */ } }
  };
}

function emptyView() {
  const box = h("div", { class: "empty" }, h("h2", {}, "Load your outstanding items register"),
    h("p", { class: "soft" }, "Drop the Excel file here, or use the sample of 42 made-up items."),
    h("div", { class: "row" }, h("label", { class: "btn", for: "file" }, "Choose a file"), button("Load the sample", () => loadFile(null), "light")),
    h("ol", { class: "how" }, ...["Plain code finds what's overdue, using the rules in the file.", "AI writes one email per person. Code and a second AI check it.", "You approve, change or skip each email. Nothing is sent."].map(t => h("li", {}, t))));
  return box;
}

// ---------- overdue ----------

function overdueView() {
  const box = h("div", {}), fill = () => box.replaceChildren(...overdueList().filter(Boolean));
  const search = h("input", { id: "search", type: "search", placeholder: "Item, person, project or ID", value: find.text, oninput: e => { find.text = e.target.value; fill(); } });
  const choose = (id, label, key, options) => {
    const list = h("select", { id, onchange: e => { find[key] = e.target.value; render(); } }, ...options.map(([value, text]) => h("option", { value }, text)));
    list.value = find[key];
    return h("label", { for: id }, label, list);
  };
  fill();
  const pick = (id, label) => h("button", { type: "button", "aria-pressed": String(groupBy === id), onclick: () => { groupBy = id; render(); } }, label);
  return [
    h("div", { class: "bar" }, h("h2", {}, "What's overdue"), h("div", { class: "switch" }, pick("person", "By person"), pick("project", "By project"))),
    settingsBox(),
    ...data.warnings.map(w => h("p", { class: "note warn" }, w)),
    stageCounts(), holdNote(),
    h("div", { class: "find" }, h("label", { for: "search" }, "Search", search),
      choose("step", "Next step", "step", [["", "All"], ...Object.entries(STAGES).map(([value, [text]]) => [value, text])]),
      choose("sort", "Sort by", "sort", [["late", "Most days late"], ["name", "Name"], ["count", "Most items"], ["high", "High priority first"]])),
    box];
}
// A due date the rules question, such as one before the request. Days late can't be trusted until a person checks it.
const doubtful = i => !!i.due && i.holds.some(x => x.kind === "due");
const daysLate = i => doubtful(i) ? 0 : i.days_overdue;
// The Needs a person tab counts items that aren't overdue too, so say where the extra ones come from.
function holdNote() {
  const held = data.items.filter(i => i.holds.length), extra = held.filter(i => !i.overdue), late = held.length - extra.length;
  if (!extra.length) return null;
  const why = extra.length > 1 ? `${extra.length} items that aren't counted as overdue` : `${extra[0].id}, which ${extra[0].due ? "isn't overdue" : "has no due date, so it can't be counted as overdue"}`;
  return h("p", { class: "soft hold-note" }, `Needs a person (${held.length}) is ${late ? `the ${late} on hold here plus ` : ""}${why}.`);
}
// Counts every overdue item under the stage the rules give it, including items held back for a person.
function stageCounts() {
  return h("div", { class: "stages" }, ...["Reminder 1", "Reminder 2", "Escalate", "Wait"].map(step => {
    const all = data.items.filter(i => i.rule_stage === step), held = all.filter(i => i.stage === "Needs a person").length;
    return h("button", { type: "button", "aria-label": `${step}: ${plural(all.length, "item")}${held ? `, ${held} on hold` : ""}`, "aria-pressed": String(find.step === step), onclick: () => { find.step = find.step === step ? "" : step; render(); } },
      chip(step), h("b", {}, String(all.length)), held ? h("span", { class: "soft small" }, `${all.length - held} ready, ${held} on hold`) : null);
  }));
}
function overdueList() {
  const words = find.text.toLowerCase().split(/\s+/).filter(Boolean), filtering = words.length || find.step;
  const matches = i => words.every(w => [i.id, i.title, i.owed_by, i.organisation, i.project, i.blocking].join(" ").toLowerCase().includes(w));
  const groups = new Map(), wanted = data.items.filter(i => i.overdue && matches(i) && (!find.step || i.stage === find.step || i.rule_stage === find.step));
  for (const item of wanted) {
    const key = groupBy === "person" ? item.owed_by || "Nobody listed" : item.project;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(item);
  }
  const latest = list => Math.max(...list.map(daysLate)), high = list => list.filter(i => i.priority.toLowerCase() === "high").length;
  const byName = (a, b) => a[0].localeCompare(b[0]), order = { late: (a, b) => latest(b[1]) - latest(a[1]) || byName(a, b), name: byName,
    count: (a, b) => b[1].length - a[1].length || byName(a, b), high: (a, b) => high(b[1]) - high(a[1]) || latest(b[1]) - latest(a[1]) };
  const sorted = [...groups].sort(order[find.sort]), soon = find.step ? [] : data.items.filter(i => i.due_soon && matches(i));
  return [
    filtering ? h("p", { class: "soft found" }, `${plural(wanted.length, "overdue item")} found. `, button("Clear", () => { find.text = find.step = ""; render(); }, "plain small")) : null,
    ...(sorted.length ? sorted.map(([name, items]) => overdueGroup(name, items)) : filtering ? [] : [h("p", { class: "note good" }, "Nothing is overdue.")]),
    soon.length ? h("section", { class: "group" }, h("div", { class: "bar" }, h("h3", {}, "Coming up: not late yet")), itemTable(soon, true)) : null,
  ];
}
function overdueGroup(name, items) {
  items.sort((a, b) => daysLate(b) - daysLate(a));
  const plan = groupBy === "person" && data.plans.find(p => p.items.some(x => items.some(i => i.id === x.id)));
  return h("section", { class: "group" },
    h("div", { class: "bar" }, h("h3", {}, name, groupBy === "person" ? h("span", { class: "soft small" }, `  ${items[0].organisation}`) : null),
      h("div", { class: "row" }, h("span", { class: "soft" }, `${items.length} overdue`),
        plan ? button("Open the email", () => { tab = "emails"; compare = null; chosen = keyOf(plan); render(); window.scrollTo(0, 0); showSheet(); }, "plain small") : null)), itemTable(items, false));
}
function itemTable(items, soon) {
  const head = ["Item", groupBy === "person" && !soon ? "Project" : "Owed by", "Due", soon ? "" : "Days late", soon ? "" : "Next step", "Holding up", ""];
  return h("div", { class: "scroll" }, h("table", { class: "items" },
    h("colgroup", {}, ...(soon ? ["33%", "20%", "14%", "", "130px"] : ["33%", "14%", "12%", "8%", "13%", "", "130px"]).map(w => h("col", { style: w && `width:${w}` }))),
    h("thead", {}, h("tr", {}, ...head.map((t, n) => h("th", { hidden: soon && (n === 3 || n === 4) }, t)))),
    h("tbody", {}, ...items.map(i => h("tr", {},
      h("td", {}, i.title, h("div", { class: "soft small" }, i.id, i.priority.toLowerCase() === "high" ? h("b", { class: "high" }, "High priority") : null)),
      h("td", { "data-label": head[1] }, groupBy === "person" && !soon ? i.project : i.owed_by), h("td", { class: "num", "data-label": "Due" }, day(i.due),
        doubtful(i) ? h("div", { class: "soft small" }, i.requested && i.due < i.requested ? `Looks wrong: requested ${day(i.requested)}` : "Looks wrong") : null),
      h("td", { class: "num", "data-label": "Days late", hidden: soon }, soon ? "" : doubtful(i) ? "Unclear" : String(i.days_overdue)),
      h("td", { "data-label": "Next step", hidden: soon }, i.stage ? chip(i.stage) : "", i.next_reminder ? h("div", { class: "soft small" }, `until ${day(i.next_reminder)}`) : null,
        i.stage === "Needs a person" && i.rule_stage ? h("div", { class: "soft small" }, `then ${i.rule_stage}`) : null),
      h("td", { "data-label": "Holding up" }, i.blocking || h("span", { class: "soft" }, "Not given")),
      h("td", { class: "end" }, button("Mark received", () => act("/api/received", { id: i.id }, `${i.id} received and off the list`), "light small")))))));
}
function settingsBox() {
  const s = data.settings, field = (id, label, value) => h("label", { for: id }, label, h("input", { id, type: "number", min: 0, value }));
  const read = id => document.getElementById(id).value;
  const box = h("details", { class: "rules", open: rulesOpen, ontoggle: () => { rulesOpen = box.open; } },
    h("summary", {}, `Rules: ${plural(s.gap_days, "day")} between reminders, escalate after ${plural(s.escalate_after, "reminder")}, ${s.heads_up_days}-day heads-up. `, h("span", { class: "change" }, "Change")),
    h("div", { class: "settings" }, field("gap", "Days between reminders", s.gap_days), field("after", "Reminders before escalation", s.escalate_after),
    field("soon", "Heads-up window (days)", s.heads_up_days),
    button("Apply rules", () => act("/api/settings", { gap_days: read("gap"), escalate_after: read("after"), heads_up_days: read("soon") }, "Rules applied"), "light")));
  return box;
}

// ---------- emails ----------

const keyOf = plan => plan.to_email.toLowerCase();
const draftOf = plan => data.drafts[keyOf(plan)];

async function draftOne(plan, quiet) {
  const key = keyOf(plan);
  if (busy.has(key)) return;
  busy.add(key); render();
  try { take(await call("/api/draft", { email: plan.to_email })); delete edits[key]; }
  catch (error) { if (!quiet) toast(error.message, true); }
  busy.delete(key); render();
}
async function draftAll() {
  const queue = data.plans.filter(p => !draftOf(p) && !data.skipped.includes(keyOf(p)));
  if (!queue.length) return toast("Every email already has a draft.");
  const friendly = queue.findIndex(p => p.stage === "Reminder 1");
  if (friendly > 1) queue.splice(1, 0, ...queue.splice(friendly, 1));   // one friendly and one urgent email first, so Compare two is ready early
  const mine = progress = { done: 0, total: queue.length };    // loading another file or starting over stops this run
  const worker = async () => { while (queue.length && progress === mine) { await draftOne(queue.shift(), true); mine.done++; render(); } };
  await Promise.all([worker(), worker()]);
  if (progress !== mine) return;
  progress = null; render();
  const left = data.plans.filter(p => !draftOf(p) && !data.skipped.includes(keyOf(p))).length;
  toast(left ? `${plural(left, "email")} couldn't be drafted. Try again.` : "Drafts ready for your review", !!left);
}

function emailsView() {
  if (!data.plans.length) return [approvedNote(), h("p", { class: "note good" }, "Nobody needs a reminder right now.")];
  if (!data.plans.some(p => keyOf(p) === chosen)) chosen = keyOf(data.plans[0]);
  const plan = data.plans.find(p => keyOf(p) === chosen);
  const bar = h("div", { class: "bar" },
    h("div", {}, h("h2", {}, "One email per person"), h("p", { class: "soft" }, `AI writes, code checks every fact, you decide. Nothing is sent. ${tally()}`)),
    h("div", { class: "row" },
      data.ai_key && button(data.ai_off ? "AI is off: turn on" : "Test with AI off", () => act("/api/ai", { off: !data.ai_off }, data.ai_off ? "AI is on" : "AI is off. New drafts use the template."), "plain"),
      button(compare ? "Back to the list" : "Compare two", () => { compare = compare ? null : pickPair(); render(); }, "light"),
      button(progress ? `Drafting ${progress.done} of ${progress.total}` : aiOn() ? "Draft all with AI" : "Draft all from the template", draftAll, "", !!progress)));
  if (compare) return [bar, h("div", { class: "two" }, compareSide(0), compareSide(1))];
  return [bar, approvedNote(), h("div", { class: "mail" }, h("div", { class: "people" }, ...data.plans.map(personButton)), draftSheet(plan))];
}
function tally() {
  const done = data.log.filter(e => e.email).length, skipped = data.plans.filter(p => data.skipped.includes(keyOf(p))).length;
  return done || skipped ? `${done} approved, ${skipped} skipped, ${data.plans.length - skipped} to go.` : "";
}
function nextAfter(key) {
  const keys = data.plans.map(keyOf), at = keys.indexOf(key), order = [...keys.slice(at + 1), ...keys.slice(0, at)];
  return order.find(k => !data.skipped.includes(k)) || null;
}
function pickPair() {
  const ready = data.plans.filter(draftOf), find = stage => ready.find(p => p.stage === stage);
  return [keyOf(find("Reminder 1") || data.plans[data.plans.length - 1]), keyOf(find("Escalate") || find("Reminder 2") || data.plans[0])];
}
function personButton(plan) {
  const key = keyOf(plan), draft = draftOf(plan);
  const status = busy.has(key) ? "Writing and checking…" : data.skipped.includes(key) ? "Skipped this time" : !draft ? "No draft yet"
    : draft.problems.length ? "Has problems to fix" : draft.review.unsupported.length ? "Second AI has a question" : draft.ai && !draft.review.ran ? "Ready, second AI check not run" : "Ready for review";
  return h("button", { type: "button", "aria-current": String(key === chosen), onclick: () => { chosen = key; render(); showSheet(); } },
    h("span", { class: "bar" }, h("b", {}, plan.to_name), chip(plan.stage)),
    h("span", { class: "soft small" }, `${plural(plan.items.length, "item")}. ${status}`));
}
const narrow = matchMedia("(max-width: 860px)");
function showSheet() { if (narrow.matches) main.querySelector(".sheet")?.scrollIntoView(); }   // on a phone the email is below the list
function headerLines(plan) {
  return h("dl", {}, h("dt", {}, "From"), h("dd", {}, plan.from_name), h("dt", {}, "To"), h("dd", {}, `${plan.to_name} <${plan.to_email}>`),
    h("dt", {}, "Copy"), h("dd", {}, plan.cc ? `${plan.cc.name} <${plan.cc.email}>` : "Nobody"));
}
function draftSheet(plan) {
  const key = keyOf(plan), draft = draftOf(plan);
  const sheet = h("div", { class: "sheet" }, h("div", { class: "bar", style: "margin:0" }, h("h2", {}, plan.to_name), chip(plan.stage)), headerLines(plan),
    plan.flags.length ? h("div", { class: "note warn" }, h("b", {}, "Check before approving"), h("ul", {}, ...plan.flags.map(f => h("li", {}, f)))) : null,
    plan.stage === "Escalate" && !plan.cc && plan.flags.some(f => f.startsWith("Nobody to escalate")) ? escalationForm(plan) : null);
  if (busy.has(key)) { sheet.append(h("p", { class: "note" }, "Writing the email, then checking every date, item and name…")); return sheet; }
  const skip = button("Skip this time", async () => {
    const next = nextAfter(key);
    if (await act("/api/skip", { email: plan.to_email }, `Skipped ${plan.to_name}`)) { chosen = next || key; render(); }
  }, "light", data.skipped.includes(key));
  if (!draft) {
    sheet.append(h("div", {}, h("h3", {}, "Facts the AI will get"), h("ul", {}, ...plan.items.map(i => h("li", {}, `${i.title} (${i.project}), due ${day(i.due)} `, chip(i.stage))))),
      h("div", { class: "row" }, button(aiOn() ? "Draft with AI" : "Draft from the template", () => draftOne(plan)), skip));
    return sheet;
  }
  const text = edits[key] || { subject: draft.subject, body: draft.body };
  const changed = () => { const t = edits[key]; return !!t && (t.subject !== draft.subject || t.body !== draft.body); };
  const subject = h("input", { id: "subject", value: text.subject }), body = h("textarea", { id: "body" });
  body.value = text.body;
  const checkButton = button("Check my edits", () => act("/api/draft/edit", { email: plan.to_email, subject: subject.value, body: body.value }).then(ok => { if (ok) { delete edits[key]; render(); } }), "light");
  const approve = button(draft.problems.length ? "Approve anyway" : "Approve", async () => {
    if (draft.problems.length && !confirm("This email has problems the checks found. Approve it anyway?")) return;
    const next = nextAfter(key);
    if (await act("/api/approve", { email: plan.to_email, subject: draft.subject, body: draft.body, override: draft.problems.length > 0 }, `Approved and logged for ${plan.to_name}. Not sent.`)) { delete edits[key]; chosen = next; approved = { name: plan.to_name, email: data.log[data.log.length - 1].email }; render(); if (narrow.matches) main.querySelector(".approved")?.scrollIntoView(); }
  });
  const sync = () => { checkButton.hidden = !changed(); approve.disabled = changed(); };
  const typed = () => { edits[key] = { subject: subject.value, body: body.value }; sync(); };
  subject.addEventListener("input", typed); body.addEventListener("input", typed); sync();
  sheet.append(h("label", { for: "subject" }, "Subject", subject), h("label", { for: "body" }, "Message", body), ...checkNotes(draft, plan),
    h("div", { class: "row" }, approve, checkButton, skip,
      button("Write it again", () => draftOne(plan), "plain")));
  return sheet;
}
async function copy(text, what) {
  try { await navigator.clipboard.writeText(text); toast(`${what} copied`); }
  catch { toast("Your browser blocked copying. Open the email in the Log and select the text.", true); }
}
function copyRow(email) {
  return h("div", { class: "row" }, button("Copy message", () => copy(email.body, "Message"), "small"), button("Copy subject", () => copy(email.subject, "Subject"), "light small"),
    button("Copy To address", () => copy(email.to, "To address"), "light small"), email.cc ? button("Copy Cc address", () => copy(email.cc, "Cc address"), "light small") : null);
}
function approvedNote() {
  return approved && h("div", { class: "note good approved" }, h("p", {}, h("b", {}, `Approved for ${approved.name}. `), "Nothing was sent. Copy it into your own mail app if you want to send it."), copyRow(approved.email));
}
async function secondCheck(plan) {
  const key = keyOf(plan);
  if (reviewing.has(key)) return;
  reviewing.add(key); render();
  try { take(await call("/api/draft/review", { email: plan.to_email })); toast("The second AI has read it"); } catch (error) { toast(error.message, true); }
  reviewing.delete(key); render();
}
function checkNotes(draft, plan) {
  const notes = [];
  if (!draft.ai) notes.push(h("div", { class: "note warn" }, h("b", {}, "This is a plain template, not AI. "), !data.ai_key ? `No AI key is set. ${NO_KEY}` : data.ai_off ? "AI is turned off, so the tool filled in the facts itself." : "No AI model gave a draft that passed, so the tool filled in the facts itself."));
  if (draft.problems.length) notes.push(h("div", { class: "note bad" }, h("b", {}, "The checks found problems"), h("ul", {}, ...draft.problems.map(p => h("li", {}, p)))));
  else notes.push(h("div", { class: "note good" }, h("b", {}, "Fact checks passed. "), `Items, due dates, names, copies, tone and deadlines match the register. ${draft.edited ? "Edited by you" : draft.ai ? "Written by AI" : "Filled in from the template"}.`));
  const review = draft.review;
  if (review.unsupported.length) notes.push(h("div", { class: "note warn" }, h("b", {}, "A second AI questions this:"), h("ul", {}, ...review.unsupported.map(u => h("li", {}, `“${u.quote}” ${u.reason}`)))));
  else if (review.ran) notes.push(h("p", { class: "soft small" }, "A second, different AI model found nothing unsupported."));
  else if (aiOn() && (draft.ai || draft.edited)) notes.push(h("div", { class: "row" },
    h("span", { class: "soft small" }, draft.edited ? "The second AI hasn't read your edits." : "The second AI was busy, so it hasn't read this. The fact checks above did run."),
    button(reviewing.has(keyOf(plan)) ? "Reading…" : "Ask the second AI", () => secondCheck(plan), "light small", reviewing.has(keyOf(plan)))));
  const caught = draft.history.filter(x => x.result === "rejected");
  if (caught.length) notes.push(h("details", {}, h("summary", {}, `${plural(caught.length, "earlier draft")} rejected by the checks`),
    ...caught.map(x => h("div", { class: "note bad", style: "margin-top:8px" }, h("b", {}, "The checks said:"), h("ul", {}, ...x.problems.map(p => h("li", {}, p))), h("pre", {}, `${x.subject}\n\n${x.body}`)))));
  return notes;
}
function escalationForm(plan) {
  const name = h("input", { id: "esc-name", placeholder: "Name" }), email = h("input", { id: "esc-email", type: "email", placeholder: "name@company.example" });
  return h("div", { class: "inline" }, h("label", { for: "esc-name" }, "Escalate to", name), h("label", { for: "esc-email" }, "Email", email),
    button("Add", () => act("/api/escalation", { person: plan.to_name, name: name.value, email: email.value }, "Contact added. Draft the email again."), "light"));
}
function compareSide(n) {
  const plan = data.plans.find(p => keyOf(p) === compare[n]) || data.plans[n] || data.plans[0], draft = draftOf(plan);
  const pick = h("select", { id: "side" + n, "aria-label": "Email to compare", onchange: e => { compare[n] = e.target.value; render(); } },
    ...data.plans.map(p => h("option", { value: keyOf(p) }, `${p.to_name} (${STAGES[p.stage][0]})`)));
  pick.value = keyOf(plan);
  return h("div", { class: "sheet" }, pick, h("div", {}, chip(plan.stage)), headerLines(plan),
    ...(draft ? [h("h3", {}, draft.subject), h("div", { class: "letter" }, draft.body), h("p", { class: "soft small" }, draft.edited ? "Edited by you" : draft.ai ? "Written by AI" : "Template, not AI")]
      : [busy.has(keyOf(plan)) ? h("p", { class: "note" }, "Writing…") : button(aiOn() ? "Draft with AI" : "Draft from the template", () => draftOne(plan))]));
}

// ---------- items a person must fix ----------

function fixView() {
  const items = data.items.filter(i => i.holds.length), stuck = data.plans.filter(p => p.flags.some(f => f.startsWith("Nobody to escalate")));
  return [h("div", { class: "bar" }, h("div", {}, h("h2", {}, "Details the tool won't guess"), h("p", { class: "soft" }, "These stay out of the emails until a person fixes them."))),
    items.length ? null : h("p", { class: "note good" }, "Every item has the details it needs."),
    ...items.map(fixLine),
    stuck.length ? h("section", { style: "margin-top:32px" }, h("h2", {}, "Nobody to escalate to"),
      ...stuck.map(p => h("div", { class: "fixline" }, h("div", {}, h("h3", {}, p.to_name), h("p", { class: "soft" }, `${p.organisation}. ${p.flags.find(f => f.startsWith("Nobody"))}`)),
        h("div", {}, button("Open the email", () => { tab = "emails"; compare = null; chosen = keyOf(p); render(); window.scrollTo(0, 0); showSheet(); }, "light"))))) : null];
}
function fixLine(item) {
  const kinds = item.holds.map(x => x.kind), forms = [];
  const badDue = x => x.kind === "due" || (x.kind === "unreadable" && x.text.startsWith("Date due"));
  if (item.holds.some(badDue)) {
    const input = h("input", { id: "due-" + item.id, type: "date", value: item.due || "" });
    forms.push(h("div", { class: "inline" }, h("label", { for: input.id }, item.due ? "Correct the date, or confirm it" : "Due date", input), button("Save", () => act("/api/fix", { id: item.id, due: input.value }, `${item.id} updated`), "light")));
  }
  if (kinds.includes("email")) {
    const input = h("input", { id: "email-" + item.id, type: "email", placeholder: "name@company.example" });
    forms.push(h("div", { class: "inline" }, h("label", { for: input.id }, `Email for ${item.owed_by}`, input), button("Save", () => act("/api/fix", { id: item.id, email: input.value }, `${item.id} updated`), "light")));
  }
  if (item.holds.some(x => !badDue(x) && x.kind !== "email")) forms.push(h("p", { class: "soft small" }, forms.length ? "Correct the rest in the Excel file and load it again." : "Correct this in the Excel file and load it again."));
  return h("div", { class: "fixline" }, h("div", {}, h("h3", {}, `${item.id}: ${item.title}`), h("p", { class: "soft small" }, `${item.project}, owed by ${item.owed_by || "nobody listed"}`),
    ...item.holds.map(x => h("p", {}, x.text))), h("div", { class: "forms" }, ...forms));
}

// ---------- replies ----------

const KINDS = { received: "Says it's been sent", promised: "Gives a delivery date", question: "Has a question", other: "Something else to know" };

function replyView() {
  const people = [...new Set(data.items.filter(i => i.status.toLowerCase() === "open" && i.owed_by).map(i => i.owed_by))].sort();
  if (!people.includes(reply.person)) reply.person = people[0] || "";
  const who = h("select", { id: "who", onchange: e => { reply.person = e.target.value; reply.result = null; render(); } }, ...people.map(p => h("option", { value: p }, p)));
  who.value = reply.person;
  const text = h("textarea", { id: "reply", placeholder: "Paste the reply here", oninput: e => { reply.text = e.target.value; } });
  text.value = reply.text;
  text.style.minHeight = "210px";
  const open = data.items.filter(i => i.owed_by === reply.person && i.status.toLowerCase() === "open");
  return [h("div", { class: "bar" }, h("div", {}, h("h2", {}, "Paste a reply, get suggested updates"), h("p", { class: "soft" }, "Each suggestion must quote the reply word for word. You accept or ignore it."))),
    h("div", { class: "two" },
      h("div", { style: "display:grid;gap:14px" }, h("label", { for: "who" }, "Reply from", who), h("label", { for: "reply" }, "Their message", text),
        h("div", { class: "row" }, button(reply.busy ? "Reading…" : "Read with AI", readReply, "", reply.busy)),
        h("div", { class: "note" }, h("b", {}, "Their open items"), h("ul", {}, ...open.map(i => h("li", {}, `${i.id}: ${i.title}`))))),
      h("div", {}, ...replyResult()))];
}
async function readReply() {
  if (reply.busy) return;
  const asked = reply.person;
  reply.busy = true; reply.result = null; render();
  try { const result = await call("/api/reply", { person: reply.person, text: reply.text }); if (reply.person === asked) reply.result = result; }
  catch (error) { toast(error.message, true); }
  reply.busy = false; render();
}
function replyResult() {
  const r = reply.result;
  if (!r) return [h("p", { class: "soft" }, "Suggestions appear here.")];
  if (!r.ok) return [h("div", { class: "note warn" }, h("b", {}, !data.ai_key ? "No AI key is set. " : data.ai_off ? "AI is turned off. " : "No AI model is available right now. "), (data.ai_key ? "" : NO_KEY + " ") + "For now, read the reply yourself, then use Mark received on the Overdue tab.")];
  return [
    r.updates.length ? null : h("p", { class: "note" }, "No update is backed by this reply."),
    ...r.updates.map(u => {
      const item = data.items.find(i => i.id === u.item_id);
      return h("div", { class: "sheet", style: "margin-bottom:14px" }, h("h3", {}, `${u.item_id}: ${item.title}`),
        h("div", {}, h("b", {}, KINDS[u.kind] + (u.date ? `: ${day(u.date)}` : "")), h("blockquote", {}, `“${u.quote}”`), h("p", { class: "soft small" }, u.summary)),
        u.warning ? h("p", { class: "note warn" }, u.warning) : null,
        u.done ? h("p", { class: "note good" }, u.done) : h("div", { class: "row" },
          button(u.kind === "received" ? "Mark received" : "Add to notes", async () => {
            if (await act("/api/reply/apply", { id: u.item_id, kind: u.kind, date: u.date, quote: u.quote })) { u.at = data.log.length; u.done = u.kind === "received" ? "Marked received." : "Added to the notes. The due date didn't change."; render(); }
          }, "small"), button("Ignore", () => { u.done = "Ignored."; render(); }, "light small")));
    }),
    r.rejected.length ? h("div", { class: "note bad" }, h("b", {}, "Blocked by the checks"), h("ul", {}, ...r.rejected.map(x => h("li", {}, x.why)))) : null,
    h("p", { class: "soft small" }, "Suggested by AI. Nothing changes until you accept it.")].filter(Boolean);
}

// ---------- log ----------

function logView() {
  return [h("div", { class: "bar" }, h("div", {}, h("h2", {}, "What people decided"), h("p", { class: "soft" }, "Save updated Excel keeps this list in a Change log tab."))),
    ...(data.log.length ? [...data.log].reverse().map(e => h("div", { class: "fixline", style: "display:block" }, h("h3", {}, e.action + (e.items.length ? `: ${e.items.join(", ")}` : "")), h("p", { class: "soft" }, e.detail),
      e.email ? h("details", {}, h("summary", {}, "Show the email"), h("pre", {}, `${e.email.subject}\n\n${e.email.body}`), copyRow(e.email)) : null)) : [h("p", { class: "note" }, "Nothing yet.")])];
}

// ---------- test results ----------

function resultsView() {
  if (!results) { loadResults(); return [h("p", { class: "note" }, "Running the checks…")]; }
  if (results.error) return [h("p", { class: "note bad" }, results.error), button("Try again", () => { results = null; render(); }, "light")];
  const wrong = results.checks.filter(c => c.mistake), fine = results.checks.filter(c => !c.mistake), right = list => list.filter(c => c.right).length;
  return [h("div", { class: "bar" }, h("div", {}, h("h2", {}, "How well it works, misses included"), h("p", { class: "soft" }, "These use the sample file, not the file you have open.")),
      button("Run the code checks again", () => { results = null; render(); }, "light")),
    h("section", { class: "group" }, h("h3", {}, "Code checks, run just now on this computer"),
      h("p", { class: "scores" }, h("span", {}, h("b", {}, `${right(wrong)} of ${wrong.length}`), " planted mistakes caught"), h("span", {}, h("b", {}, `${right(fine)} of ${fine.length}`), " true statements left alone")),
      h("details", {}, h("summary", {}, "Show every planted mistake"), grid(["Planted in a good email", "Email to", "What the checks said", "Right"],
        results.checks.map(c => [c.what, c.to, c.said[0] || "Nothing, it passed", c.right ? "Yes" : "No"])))),
    h("h2", { style: "margin:34px 0 4px" }, "Saved results from live AI runs"), h("p", { class: "soft" }, "The test script wrote these files. They aren't run again here."),
    ...results.saved.map(text => h("section", { class: "group saved" }, ...page(text)))];
}
async function loadResults() {
  let found;
  try { found = await call("/api/results"); } catch (error) { found = { error: error.message }; }
  results = found;
  if (tab === "results") render();
}
function grid(head, rows) {
  const cell = text => text === "Yes" ? h("span", { class: "chip friendly" }, "Yes") : text === "No" ? h("span", { class: "chip escalate" }, "No") : text;
  return h("div", { class: "scroll" }, h("table", { class: head.length < 3 ? "narrow" : "" }, h("thead", {}, h("tr", {}, ...head.map(t => h("th", {}, t)))),
    h("tbody", {}, ...rows.map(r => h("tr", {}, ...r.map(t => h("td", {}, cell(t))))))));
}
// Shows the simple Markdown our test script writes: headings, tables, lists and paragraphs.
function page(text) {
  const out = [], plain = s => s.replaceAll("**", "").replaceAll("`", ""), cells = l => l.slice(1, -1).split("|").map(c => plain(c.trim()));
  const lines = text.split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line) continue;
    if (line.startsWith("# ")) out.push(h("h3", {}, line.slice(2)));
    else if (line.startsWith("|")) {
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(cells(lines[i++].trim()));
      out.push(grid(rows[0], rows.slice(2)));
    } else if (line.startsWith("- ")) out.push(h("p", { class: "small" }, "• " + plain(line.slice(2))));
    else if (line.startsWith("**")) out.push(h("p", {}, h("b", {}, plain(line))));
    else out.push(h("p", { class: "soft small" }, plain(line)));
  }
  return out;
}

// ---------- start ----------

document.getElementById("undo").addEventListener("click", async () => {
  const what = data.can_undo;
  if (!await act("/api/undo", {}, `Undone: ${what}`)) return;
  approved = null;
  for (const u of reply.result?.updates || []) if (u.at > data.log.length) { delete u.done; delete u.at; }   // only the one taken back
  render();
});
document.getElementById("reset").addEventListener("click", async () => {
  if (!confirm("Start over? This clears the open file, drafts and log from the tool. Your Excel file isn't touched.")) return;
  if (await act("/api/reset", {}, "Cleared")) clearPage();
});

document.getElementById("save").addEventListener("click", async e => {
  e.preventDefault();    // fetched by the page, so a problem shows a message instead of an error page
  try {
    const response = await fetch("/api/export");
    if (!response.ok) throw new Error((await response.json()).error);
    const link = h("a", { href: URL.createObjectURL(await response.blob()), download: "register-updated.xlsx" });
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
    toast("register-updated.xlsx is ready. If your browser asks, choose where to save it.");
  } catch (error) { toast(error instanceof TypeError ? "The tool's server isn't answering. Is it still running?" : error.message, true); }
});
document.getElementById("file").addEventListener("change", e => { const file = e.target.files[0]; e.target.value = ""; if (file) loadFile(file); });
// After a decision the next person's button lands under the pointer, so the second half of a double click must not press it.
let lastClick = { time: 0, x: 0, y: 0 };
main.addEventListener("click", e => {
  if (!e.detail || !e.target.closest("button")) return;       // detail is 0 for the keyboard
  const now = Date.now(), same = now - lastClick.time < 500 && Math.abs(e.clientX - lastClick.x) < 6 && Math.abs(e.clientY - lastClick.y) < 6;
  lastClick = { time: now, x: e.clientX, y: e.clientY };
  if (same) { e.stopPropagation(); e.preventDefault(); }
}, true);
main.addEventListener("keydown", e => { if (e.repeat && e.key === "Enter" && e.target.closest("button")) e.preventDefault(); });   // Enter held down
document.addEventListener("dragover", e => { e.preventDefault(); main.querySelector(".empty")?.classList.add("over"); });
document.addEventListener("dragleave", () => main.querySelector(".empty")?.classList.remove("over"));
document.addEventListener("drop", e => { e.preventDefault(); if (e.dataTransfer.files[0]) loadFile(e.dataTransfer.files[0]); });
window.addEventListener("popstate", () => { const to = location.hash.slice(1); if (data.loaded && TABS.includes(to)) { tab = to; render(); } });
window.addEventListener("pagehide", () => { if (data.loaded) remember(); });
call("/api/state").then(answer => {
  take(answer);
  if (TABS.includes(location.hash.slice(1))) tab = location.hash.slice(1);
  recall(); render();
}).catch(error => { render(); toast(error.message, true); });
