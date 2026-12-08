// Timed user study: three map encodings, three dashboard tasks, SUS. Everything stays in the browser;
// the participant downloads a CSV at the end. Answers are scored offline by study/analyze.py.

const NS = "http://www.w3.org/2000/svg";
const app = document.getElementById("app");
const rows = [];
let data, participant, inProgress = false;

const ENCODING_HELP = {
  count: "Each small shape is a census tract. Darker purple means more requests in total in that tract.",
  rate: "Each small shape is a census tract. Darker purple means more requests per resident in that tract.",
  surprise: "Each small shape is a census tract. Orange means more requests than the tract's population would predict, " +
            "purple means fewer, and very pale means about as expected.",
};

const SUS = [
  "I think that I would like to use this system frequently.",
  "I found the system unnecessarily complex.",
  "I thought the system was easy to use.",
  "I think that I would need the support of a technical person to be able to use this system.",
  "I found the various functions in this system were well integrated.",
  "I thought there was too much inconsistency in this system.",
  "I would imagine that most people would learn to use this system very quickly.",
  "I found the system very cumbersome to use.",
  "I felt very confident using the system.",
  "I needed to learn a lot of things before I could get going with this system.",
];

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) node.setAttribute(k, v === true ? "" : v);
  }
  node.append(...children.filter((c) => c != null));
  return node;
}

function svg(tag, attrs = {}) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
}

function show(...children) {
  app.replaceChildren(...children);
  window.scrollTo(0, 0);
}

// ---- screens: each returns a promise that resolves when the participant moves on --------------------------------
function message(title, paragraphs, button) {
  return new Promise((resolve) => {
    const next = el("button", { class: "primary", type: "button", onclick: resolve }, button);
    show(el("section", { class: "card" }, el("h1", {}, title), ...paragraphs.map((p) => el("p", {}, p)), next));
    next.focus();
  });
}

function radios(name, question, options) {
  return el("fieldset", {}, el("legend", {}, question),
    el("div", { class: "choices" }, ...options.map(([value, text]) =>
      el("label", {}, el("input", { type: "radio", name, value, required: true }), text))));
}

function welcome() {
  const preset = Number(new URLSearchParams(location.search).get("p")) || "";
  return new Promise((resolve) => {
    const form = el("form", { class: "card" },
      el("h1", {}, "Map reading study"),
      el("p", {}, "This is a course project about maps of New York City 311 service requests. It takes about 15 minutes: " +
        "short questions about maps, three tasks on a dashboard, and ten rating statements."),
      el("p", {}, "No name, e-mail or other identifying information is collected. Taking part is voluntary and you can stop " +
        "at any time by closing the page. We are testing the maps, not you."),
      el("p", { class: "muted" }, "Please use a laptop or desktop screen, and do not reload the page once you start."),
      el("p", {}, el("label", {}, "Participant number (given to you) ",
        el("input", { type: "number", name: "p", min: 1, max: data.schedule.length, required: true, value: preset }))),
      radios("colour_vision", "Do you have a colour-vision deficiency?", [["no", "No"], ["yes", "Yes"], ["unsure", "Not sure / prefer not to say"]]),
      radios("map_experience", "How often do you read data maps or charts?", [["rarely", "Rarely"], ["monthly", "Monthly"], ["weekly", "Weekly or more"]]),
      el("p", {}, el("label", {}, el("input", { type: "checkbox", name: "consent", required: true }), "I agree to take part.")),
      el("button", { class: "primary", type: "submit" }, "Start"));
    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const f = new FormData(form);
      participant = Number(f.get("p"));
      inProgress = true;
      for (const item of ["colour_vision", "map_experience"]) record({ section: "meta", item, answer: f.get(item) });
      record({ section: "meta", item: "viewport", answer: `${window.innerWidth}x${window.innerHeight}` });
      resolve();
    });
    show(form);
  });
}

function drawMap(key, areas) {
  const map = data.maps[key];
  const root = svg("svg", { viewBox: `0 0 ${data.width} ${data.height}`, role: "img", "aria-label": "Map of New York City census tracts" });
  data.tracts.forEach((d, i) => root.append(svg("path", { d, fill: map.fills[i], stroke: "#FFFFFF", "stroke-width": 0.4 })));
  areas.forEach((id) => {
    const o = data.outlines[id];
    root.append(svg("path", { d: o.d, fill: "none", stroke: "#FFFFFF", "stroke-width": 6, "stroke-linejoin": "round" }),
      svg("path", { d: o.d, fill: "none", stroke: "#000000", "stroke-width": 2.6, "stroke-linejoin": "round" }));
  });
  areas.forEach((id, i) => {                                   // labels last so no outline crosses them
    const o = data.outlines[id], y = Math.max(o.y - 22, 20);
    const box = svg("rect", { x: o.x - 17, y: y - 18, width: 34, height: 34, rx: 4, fill: "#000000" });
    const text = svg("text", { x: o.x, y: y + 8, "text-anchor": "middle", "font-size": 25, "font-weight": 700, fill: "#FFFFFF" });
    text.textContent = "ABCD"[i];
    root.append(box, text);
  });
  return root;
}

function legend(key) {
  const map = data.maps[key];
  const bar = el("div", { class: "bar" });
  bar.style.background = `linear-gradient(to right, ${map.gradient.join(", ")})`;
  return el("div", { class: "legend" }, el("div", { class: "muted" }, map.title), bar,
    el("div", { class: "ticks" }, ...map.ticks.map((t) => el("span", {}, t))),
    el("div", { class: "muted" }, "Faded tracts have little data. Grey = no data."));
}

// Show a question and time it from the first painted frame to the click.
function timed(question, options, build) {
  return new Promise((resolve) => {
    let start = performance.now(), hidden = false, done = false;
    const onHide = () => { if (document.hidden) hidden = true; };
    const answer = (value) => {
      if (done) return;
      done = true;
      const time_ms = Math.round(performance.now() - start);
      document.removeEventListener("visibilitychange", onHide);
      resolve({ answer: value, time_ms, tab_hidden: hidden ? 1 : 0 });
    };
    const buttons = [...options, "Can't tell"].map((o) => el("button", { class: "option", type: "button", onclick: () => answer(o) }, o));
    show(build([el("p", { class: "question" }, question), ...buttons]));
    document.addEventListener("visibilitychange", onHide);
    requestAnimationFrame(() => requestAnimationFrame(() => { start = performance.now(); }));
  });
}

function mapTrial(trial, key) {
  return timed(trial.question, trial.options, (controls) => el("div", { class: "trial" },
    el("div", { class: "map" }, drawMap(key, trial.areas)),
    el("div", { class: "side" }, legend(key), ...controls)));
}

// ---- study flow -------------------------------------------------------------------------------------------------
function shuffled(list, seed) {
  let s = seed >>> 0;
  const random = () => {                                       // mulberry32: same order for the same participant number
    s = (s + 0x6D2B79F5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const out = [...list];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

function record(row) {
  rows.push({ participant, section: "", block: "", encoding: "", set: "", item: "", answer: "", time_ms: "", tab_hidden: "", ...row });
}

async function mapBlocks() {
  const blocks = data.schedule[participant - 1];
  for (const [b, { encoding, set }] of blocks.entries()) {
    const info = data.sets[set], key = `${set}-${encoding}`;
    await message(`Map part ${b + 1} of ${blocks.length}`, [
      `These maps show ${info.noun} requests, 2019 to 2024.`, ENCODING_HELP[encoding],
      "Each question marks areas with letters. Answer as accurately as you can, then as quickly as you can. " +
      "If the map does not let you decide, choose “Can't tell”.",
      "First, one practice question that does not count."], "Start practice");
    await mapTrial(info.practice, key);
    await message("Practice done", [`Next: ${info.trials.length} questions that count.`], "Show the first question");
    const trials = shuffled(info.trials, participant * 31 + b);
    for (const [i, trial] of trials.entries()) {
      if (i > 0) await message(`Question ${i + 1} of ${trials.length}`, ["The timer starts when the map appears."], "Show question");
      const result = await mapTrial(trial, key);
      record({ section: "map", block: b + 1, encoding, set, item: trial.id, ...result });
    }
  }
}

async function dashboardTasks() {
  await new Promise((resolve) => {
    const next = el("button", { class: "primary", type: "button", onclick: resolve }, "I have the dashboard open");
    show(el("section", { class: "card" }, el("h1", {}, "Dashboard tasks"),
      el("p", {}, "Open the dashboard in a second tab and keep this page open. Spend up to two minutes looking around."),
      el("p", {}, el("a", { href: "../", target: "_blank", rel: "noopener" }, "Open the dashboard (new tab)")),
      el("p", {}, `Then come back here for ${data.dashboard.length} short tasks.`), next));
  });
  for (const [i, task] of data.dashboard.entries()) {
    await message(`Task ${i + 1} of ${data.dashboard.length}`, ["The timer starts when the task appears. Switch to the dashboard, " +
      "find the answer, then come back and choose it."], "Show task");
    const result = await timed(task.question, task.options, (controls) => el("section", { class: "card" }, el("h2", {}, `Task ${i + 1}`), ...controls));
    record({ section: "dashboard", item: task.id, ...result, tab_hidden: "" });
  }
}

function questionnaire() {
  return new Promise((resolve) => {
    const scale = [[1, "1 strongly disagree"], [2, "2"], [3, "3"], [4, "4"], [5, "5 strongly agree"]];
    const form = el("form", { class: "card" }, el("h1", {}, "Rate the dashboard"),
      el("p", {}, "Answer about the dashboard you just used. Go with your first reaction."),
      ...SUS.map((text, i) => radios(`sus${i + 1}`, `${i + 1}. ${text}`, scale)),
      el("p", {}, el("label", { for: "comment" }, "Anything confusing or useful? (optional, please do not include names)")),
      el("textarea", { id: "comment", name: "comment", rows: 3 }),
      el("p", {}, el("button", { class: "primary", type: "submit" }, "Finish")));
    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const f = new FormData(form);
      SUS.forEach((_, i) => record({ section: "sus", item: `sus${i + 1}`, answer: f.get(`sus${i + 1}`) }));
      record({ section: "comment", item: "comment", answer: (f.get("comment") || "").trim() });
      resolve();
    });
    show(form);
  });
}

function toCsv() {
  const cols = ["participant", "section", "block", "encoding", "set", "item", "answer", "time_ms", "tab_hidden"];
  const cell = (v) => {
    let s = String(v ?? "");
    if (/^[=+\-@]/.test(s)) s = `'${s}`;                        // keep spreadsheet programs from running a comment as a formula
    return /[",\r\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
  };
  return [cols.join(","), ...rows.map((r) => cols.map((c) => cell(r[c])).join(","))].join("\n") + "\n";
}

function finish() {
  inProgress = false;
  const csv = toCsv(), name = `p${String(participant).padStart(2, "0")}.csv`;
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  const box = el("textarea", { rows: 8, readonly: true, "aria-label": "Your results as text" });
  box.value = csv;
  show(el("section", { class: "card" }, el("h1", {}, "Thank you"),
    el("p", {}, "One last step: download your results file and send it to the person who invited you."),
    el("p", {}, el("a", { href: url, download: name }, `Download ${name}`)),
    el("p", { class: "muted" }, "If the download does not work, copy all of the text below and send that instead."), box));
}

async function main() {
  const response = await fetch("stimuli.json");
  if (!response.ok) throw new Error(`stimuli.json: HTTP ${response.status}`);
  data = await response.json();
  window.addEventListener("beforeunload", (ev) => { if (inProgress) ev.preventDefault(); });
  await welcome();
  await mapBlocks();
  await dashboardTasks();
  await questionnaire();
  finish();
}

main().catch((err) => {
  console.error(err);
  show(el("p", { role: "alert" }, "The study could not be loaded. Please tell the person who invited you."));
});
