/* app.js -- what the page does. It asks server.py for data (get, post) and draws the views:
     #forecast  start a forecast          #timings  start a timing study
     #tests     start the test suite      #runs     saved runs, compare two of them
     #run/ID    the result of one saved job
   h() makes an HTML element, see charts.js.                                            */
"use strict";

const $ = id => document.getElementById(id);
const GRIDS = {S: [120, "1 km cells", "quick look"], M: [480, "250 m cells", "good for district statistics"],
               L: [1200, "100 m cells", "our recommended grid"], XL: [2400, "50 m cells", "finest, 10 times the work of L"]};
/* the Phase 3 optimisation of each version */
const SWITCH = {omp: "Cache blocking (faster on S, L and XL)", mpi: "Overlap (did not make our runs faster)",
                cuda: "Keep the source fields on the GPU (faster)"};
const PLACE = {serial: "CPU, one core", omp: "CPU, threads", mpi: "CPU, processes", cuda: "NVIDIA GPU"};
const ADVICE = {CLOSE: "✖ Close schools", WARN: "⚠ Warn", none: "✓ No action"};
let state = null;                                     /* the last answer of /api/state */
let startedOn = null;                                 /* the page on which the job was started */
let opened = null;                                    /* the result that is or was on the screen */

/* ---- talk to the server --------------------------------------------------------------- */
async function get(path) {
  const answer = await fetch(path), data = await answer.json();
  if (!answer.ok) throw new Error(data.error);
  return data;
}
async function post(path, data = {}) {
  const answer = await fetch(path, {method: "POST", body: JSON.stringify(data)}), result = await answer.json();
  if (!answer.ok) throw new Error(result.error);
  return result;
}

/* ---- small building blocks ---------------------------------------------------------------- */
function table(head, rows) {
  const cells = rows.map(row => row.map(c => c instanceof Node && c.tagName === "TD" ? c :
    h("td", {class: typeof c === "number" ? "num" : null}, typeof c === "number" ? String(c) : c)));
  const headCell = (c, i) => h("th", {class: cells[0]?.[i].className === "num" ? "num" : null}, c);
  return h("div", {class: "scroll"}, h("table", {}, h("thead", {}, h("tr", {}, head.map(headCell))),
    h("tbody", {}, cells.map(row => h("tr", {}, row)))));
}
const num = (x, digits, unit = "") => h("td", {class: "num"}, x.toFixed(digits) + unit);
function card(title, ...content) { return h("section", {class: "card"}, h("h2", {}, title), content); }
function select(options, chosen, onchange) {          /* options: [[value, text], ...] */
  return h("select", {onchange}, options.map(([value, text]) => h("option", {value, selected: String(value) === String(chosen)}, text)));
}
function number(value, min, max, onchange) {
  return h("input", {type: "number", value, min, max, step: 1, required: true, oninput: onchange});
}
function radios(name, options, chosen, onchange) {    /* options: [[value, title, text, disabled], ...] */
  return h("div", {class: "options"}, options.map(([value, title, text, disabled]) => h("label", {},
    h("input", {type: "radio", name, value, checked: value === chosen, disabled, onchange}), h("b", {}, title), h("span", {}, text))));
}
const picked = (form, name) => form.querySelector(`input[name=${name}]:checked`)?.value;
const count = (n, word) => `${n} ${word}${n === 1 ? "" : word.endsWith("ss") ? "es" : "s"}`;
const versionName = r => state.versions[r.version].name + (r.optimized ? " +" : "") +
  (r.version === "omp" ? ", " + count(r.workers, "thread") : r.version === "mpi" ? ", " + count(r.workers, "process") : "");

/* A form that starts a job. submit() returns the settings that are sent. */
function jobForm(path, button, submit, ...content) {
  const error = h("p", {class: "error", role: "alert"});
  return h("form", {class: "card", onsubmit: async event => {
    event.preventDefault();
    error.textContent = "";
    try { await post(path, submit()); startedOn = location.hash; await refresh(); scrollTo(0, 0); } catch (e) { error.textContent = e.message; }
  }}, content, h("button", {class: "main"}, button), error);
}

/* ---- side bar and running job ---------------------------------------------------------------- */
function drawSide() {
  $("machine").textContent = state.machine;
  const entries = Object.values(state.versions);
  $("versions").replaceChildren(...entries.map(v => h("li", {},
    h("span", {class: v.ok ? "yes" : "no"}, v.ok ? "✓ " : "✗ "), v.name, v.note ? h("span", {class: "quiet"}, ` (${v.note})`) : null)));
  $("build").hidden = !entries.some(v => v.note === "not built yet");
}
function drawJob() {
  const job = state.job, box = $("job");
  box.hidden = !job || (job.saved !== null && job.saved === opened);
  if (box.hidden) return;
  const running = job.state === "running", open = box.querySelector("details")?.open;
  const unit = {forecast: "simulated hours", timing: "runs", tests: "tests"}[job.kind];
  const steps = job.total ? `${job.done} of ${job.total} ${unit}, ` : job.done ? `${job.done} ${unit} finished, ` : "";
  const left = running && job.total && job.done > job.total / 50 ? `, about ${seconds(job.seconds * (job.total / job.done - 1))} left` : "";
  box.replaceChildren(
    h("div", {class: "head"}, h("h2", {}, job.title),
      h("span", {class: "quiet"}, steps + seconds(job.seconds) + left),
      running ? h("button", {onclick: () => post("/api/stop")}, "Stop") : null),
    running ? h("progress", {max: job.total || 1, value: job.total ? job.done : null, "aria-label": "Progress"}) :
      job.saved ? h("p", {}, "Finished. ", h("a", {href: "#run/" + job.saved}, "Open the result")) :
      h("p", {class: job.state === "failed" ? "error" : null}, job.message),
    h("details", {open}, h("summary", {}, "Messages of the programs"), h("pre", {}, job.log)));
}
/* Ask for the state. When a job has just ended, open its result, unless the user has gone
   to another page in the meantime. */
let timer = null;
async function refresh() {
  clearTimeout(timer);
  const before = state?.job;
  try { state = await get("/api/state"); } catch {
    $("job").hidden = false;
    $("job").replaceChildren(h("p", {class: "error"}, "SmogCast is closed. Start it again to continue."));
    timer = setTimeout(refresh, 3000);
    return;
  }
  drawSide(); drawJob();
  const job = state.job, running = job?.state === "running";
  if (before?.state === "running" && !running && job.id === before.id) {
    if (job.saved && location.hash === startedOn) location.hash = "run/" + job.saved;
    if (!job.saved && job.kind === "build") show();            /* more versions can be chosen now */
  }
  timer = setTimeout(refresh, running || state.machine.startsWith("reading") ? 1000 : 5000);
}

/* ---- view 1: start a forecast ------------------------------------------------------------------ */
/* Expected time from an earlier run of the same version on the same grid. (Other grids do
   not help: on small grids the GPU mostly waits, on large ones it computes.) */
function estimate(runs, s) {
  const n = GRIDS[s.tier][0], gap = r => (r.optimized === s.optimized ? 0 : 1) + Math.abs(r.workers - s.workers) / 64;
  const near = runs.filter(r => r.kind === "forecast" && r.version === s.version && r.n === n).sort((a, b) => gap(a) - gap(b))[0];
  if (!near) return "No estimate yet: this version has not run on this grid in the app.";
  return `Expected time: about ${seconds(near.times.wall * s.members * s.hours / (near.members * near.hours))}.`;
}
async function forecastView() {
  const runs = await get("/api/runs"), v = state.versions;
  const best = ["cuda", "omp", "mpi", "serial"].find(name => v[name].ok);
  if (!best) return [card("Build the programs first", h("p", {}, "No version of the forecast can run yet. Press “Build the programs” in the side bar. " +
    "The README lists the tools this needs."))];
  const members = number(32, 1, 32, update), hours = number(48, 1, 48, update);
  const workers = number(Math.max(1, Math.floor(state.cores / 2)), 1, state.cores, update);
  const optimized = h("input", {type: "checkbox", checked: true, onchange: update});
  const workerText = h("span"), switchText = h("span"), hint = h("p", {class: "quiet"});
  const settings = () => ({tier: picked(form, "tier"), version: picked(form, "version"), members: members.valueAsNumber,
                           hours: hours.valueAsNumber, workers: workers.valueAsNumber, optimized: optimized.checked});
  function update() {
    const s = settings();
    workers.parentElement.hidden = !["omp", "mpi"].includes(s.version);
    optimized.parentElement.hidden = s.version === "serial";
    workerText.textContent = s.version === "mpi" ? "Processes" : "Threads";
    switchText.textContent = SWITCH[s.version] || "";
    hint.textContent = estimate(runs, s) + (s.members < 16 ? " Fewer than 16 members is not enough for an advisory (R3)." : "") +
      (s.hours < 48 ? " The full product covers 48 hours." : "");
  }
  const form = jobForm("/api/forecast", "Run forecast", settings,
    h("fieldset", {}, h("legend", {}, "Grid"), radios("tier", Object.entries(GRIDS).map(([t, [, cells, use]]) => [t, `${t}: ${cells}`, use]), "L", update)),
    h("div", {class: "fields"}, h("label", {}, "Wind scenarios (members), 1 to 32", members), h("label", {}, "Hours, 1 to 48", hours)),
    h("fieldset", {}, h("legend", {}, "Run on"), radios("version", Object.keys(v).reverse().map(name =>
      [name, `${v[name].name}`, v[name].ok ? PLACE[name] : `not available: ${v[name].note}`, !v[name].ok]), best, update)),
    h("div", {class: "fields"}, h("label", {}, workerText, workers), h("label", {class: "check"}, optimized, switchText)), hint);
  update();
  return [h("div", {class: "head"}, h("h2", {}, "New forecast")), form];
}

/* ---- view 2: the result of a saved job ------------------------------------------------------------ */
async function runView(id) {
  const run = await get("/api/run?id=" + encodeURIComponent(id));
  opened = id;
  drawJob();
  const file = (name, text) => h("a", {class: "button", href: `/file?id=${run.id}&name=${name}`}, text);
  const head = h("div", {class: "head"}, h("h2", {}, run.title),
    state.report ? file("report.docx", "Word report") : h("span", {class: "quiet"}, "Word report: install python-docx and matplotlib, see the README"),
    h("button", {onclick: async () => {
      if (!confirm("Delete this run and its files? This cannot be undone.")) return;
      await post("/api/delete", {id: run.id}); location.hash = "runs";
    }}, "Delete"));
  const origin = h("p", {class: "quiet"}, `${run.date}. Measured on this computer: ${run.machine}. ` +
    "App runs are kept in app/runs, apart from the official measurements in results/.");
  const body = {forecast: forecastResult, timing: timingResult, tests: testsResult}[run.kind](run, file);
  return [head, origin, ...body];
}

function forecastResult(run, file) {
  const r = run.results;
  let day = r.days.length - 1, cut = 1, district = 4, member = 0, hour = Math.min(24, run.hours), what = "means";

  /* district advice, north at the top like the map */
  const board = h("div", {class: "board"}), rule = h("p", {class: "quiet"});
  function drawBoard() {
    board.replaceChildren(...[6, 7, 8, 3, 4, 5, 0, 1, 2].map(d => {
      const x = r.days[day].districts[d], advice = x.advice[cut];
      return h("button", {class: advice, type: "button", "aria-pressed": String(d === district), onclick: () => { district = d; what = "means"; drawBoard(); drawHours(); }},
        x.name, h("strong", {}, ADVICE[advice]), `above 250: ${x.above250} of ${run.members}`, h("br"), `above 150: ${x.above150} of ${run.members}`);
    }));
    rule.textContent = `Close: at least ${100 * r.cutoffs[cut]}% of the members put the district mean above 250 µg/m³ in at least one hour. ` +
      `Warn: the same for 150.${cut === 1 ? " This is the rule of our reports." : " This is not our rule; it shows how sensitive the advice is."}`;
  }
  const adviceCard = card("Advice per district",
    r.test_run ? h("p", {class: "error"}, "Test run, not a basis for an advisory: see the requirements.") : null,
    h("div", {class: "fields"}, h("label", {}, "Period", select(r.days.map((d, i) => [i, d.title]), day, e => { day = +e.target.value; drawBoard(); })),
      h("label", {}, "Share of members needed", select(r.cutoffs.map((c, i) => [i, `${100 * c}%`]), cut, e => { cut = +e.target.value; drawBoard(); }))),
    board, rule);

  const words = {yes: "✓ Met", no: "✗ Not met", open: "– Open"};
  const requirementCard = card("Requirements of the brief", table(["Requirement", "Result", "Why"],
    r.requirements.map(q => [q.name, h("td", {class: q.state}, words[q.state]), q.why])));

  /* map with the hotspots of one member and hour */
  const names = r.days[0].districts.map(d => d.name), mapBox = h("div"), hotBox = h("div");
  async function drawHot() {
    const hot = await get(`/api/hotspots?id=${run.id}&m=${member}&h=${hour}`);
    mapBox.replaceChildren(drawMap(r.map, hot.map(p => ({...p, text: `Hotspot ${p.rank}: ${p.c.toFixed(0)} µg/m³`})), names));
    hotBox.replaceChildren(table(["Rank", "km east", "km north", "District", "µg/m³"], hot.map(p => [p.rank, num(p.x, 2), num(p.y, 2), p.district, num(p.c, 1)])));
  }
  const counted = n => Array.from({length: n}, (_, i) => i);
  const mapCard = card("Chance of going above 250 µg/m³, per 1 km square",
    h("p", {class: "quiet"}, `The share of members whose highest hourly value in ${count(run.hours, "forecast hour")} is above 250. Blue dots: the top-20 hotspots of the member and hour chosen under Hotspots.`), mapBox);
  const hotCard = card("Hotspots", h("h3", {}, "Most frequent places, all members and hours"),
    table(["km east", "km north", "District", "In the top 20", "Highest µg/m³"], r.places.map(p => [p.x, p.y, p.district, num(p.percent, 1, "%"), Math.round(p.highest)])),
    h("h3", {}, "Top 20 of one member and hour"),
    h("div", {class: "fields"},
      h("label", {}, "Member", select(counted(run.members).map(m => [m, m]), member, e => { member = +e.target.value; drawHot(); })),
      h("label", {}, "Hour", select(counted(run.hours).map(i => [i + 1, i + 1]), hour, e => { hour = +e.target.value; drawHot(); }))),
    h("details", {}, h("summary", {}, "Show the 20 cells"), hotBox));

  /* hour by hour: district mean, exposure or area */
  const MEASURES = {means: ["District mean", "µg/m³"], exposure: ["Exposure, weighted by population", "µg/m³"],
                    area150: ["Area above 150 µg/m³", "% of the region"], area250: ["Area above 250 µg/m³", "% of the region"]};
  const hoursBox = h("div"), hoursTitle = h("h2");
  function drawHours() {
    const values = what === "means" ? r.hourly.means[district] : r.hourly[what], [name, unit] = MEASURES[what];
    hoursTitle.textContent = "Hour by hour: " + name.toLowerCase() + (what === "means" ? `, ${names[district]}` : "");
    const text = v => v < 10 ? v.toFixed(1) : v.toFixed(0);
    hoursBox.replaceChildren(
      h("div", {class: "fields"}, h("label", {}, "Show", select(Object.entries(MEASURES).map(([key, m]) => [key, m[0]]), what, e => { what = e.target.value; drawHours(); })),
        what === "means" ? h("label", {}, "District", select(names.map((n, i) => [i, n]), district, e => { district = +e.target.value; drawBoard(); drawHours(); })) : null),
      lineChart({series: [{name, color: "var(--c1)", points: values.map((v, i) => [i + 1, v[1]]), band: values.map((v, i) => [i + 1, v[0], v[2]])}],
        limits: unit === "µg/m³" ? [{y: 150, name: "warning limit 150"}, {y: 250, name: "closing limit 250"}] : [], xs: values.map((_, i) => i + 1),
        xLabel: "Forecast hour", yLabel: unit, tip: x => `Hour ${x}\nmiddle member ${text(values[x - 1][1])}\nlowest ${text(values[x - 1][0])}, highest ${text(values[x - 1][2])}`}),
      h("p", {class: "quiet"}, "Line: the middle member. Shaded: from the lowest to the highest member."),
      h("details", {}, h("summary", {}, "Show as a table"), table(["Hour", "Lowest", "Middle", "Highest"], values.map((v, i) => [i + 1, ...v.map(x => num(x, 1))]))));
  }

  drawBoard(); drawHours(); drawHot();
  return [h("div", {class: "two"}, adviceCard, requirementCard), h("div", {class: "two"}, mapCard, hotCard),
    h("section", {class: "card"}, hoursTitle, hoursBox),
    card("Where the time went", stackChart([{name: versionName(run), times: run.times}]),
      h("p", {class: "quiet"}, `Whole program, measured from outside: ${seconds(run.times.wall)}. One run only; use Timings for repeated measurements.`)),
    card("Files and command", h("div", {class: "fields"}, file("stats.txt", "Statistics per hour"), file("hotspots.txt", "Hotspots"), file("map.csv", "1 km map"), file("log.txt", "Messages")),
      h("p", {}, "The same run on the command line" + (run.version === "omp" ? ` (with OMP_NUM_THREADS=${run.workers}):` : ":")), h("pre", {}, run.command))];
}

function checkText(c) {
  return c.result === "none" ? h("td", {class: "open"}, "– no reference") :
    h("td", {class: c.result === "PASS" ? "yes" : "no", title: `against ${c.against}, ${c.rows} lines`}, `${c.result === "PASS" ? "✓" : "✗"} ${c.result} ${c.worst}`);
}
function timingResult(run, file) {
  const scaling = run.study !== "versions", cells = [h("p", {class: "quiet"},
    `One warm-up run, then ${count(run.reps, "timed run")} of each row, taking turns. Bars and parts: the fastest run. ` +
    {versions: "Speedup: compared with the serial version.", strong: "Same grid for every row. Speedup: compared with 1 worker.",
     weak: "The grid grows with the workers. Efficiency compares the time of one step (stencil and halo messages) with 1 worker."}[run.study])];
  const rows = run.rows.map(r => [versionName(r) + (run.study === "weak" ? `, ${r.n} x ${r.n}` : ""), num(r.total, 3), num(r.median, 3), num(r.speedup, 2),
    r.efficiency === null ? h("td", {class: "num"}, "–") : num(100 * r.efficiency, 0, "%"), checkText(r.check)]);
  const counts = run.rows.map(r => r.workers);
  return [card("Run time and its parts", cells, stackChart(run.rows.map((r, i) => ({name: rows[i][0], times: r})))),
    scaling && counts.length > 1 ? card(run.study === "weak" ? "Scaled speedup" : "Speedup", lineChart({
      series: [{name: "Measured", color: "var(--c1)", points: run.rows.map(r => [r.workers, r.speedup])}, {name: "Ideal", color: "var(--quiet)", dashed: true, points: counts.map(p => [p, p])}],
      xs: counts, xLabel: run.rows[0].version === "omp" ? "Threads" : "Processes", yLabel: "times faster",
      tip: p => { const r = run.rows.find(x => x.workers === p); return `${count(p, "worker")}\nspeedup ${r.speedup.toFixed(2)}, ideal ${p}\nefficiency ${(100 * r.efficiency).toFixed(0)}%`; }})) : "",
    card("Table", table(["Version", "Fastest (s)", "Median (s)", "Speedup", "Efficiency", "Result check"], rows),
      h("p", {class: "quiet"}, "“+” means with the Phase 3 optimisation. Result check: compare.py with relative tolerance 1e-9, and the worst relative error."),
      h("div", {class: "fields"}, file("timings.csv", "Table as CSV"), file("timings_raw.csv", "Every single run"), file("log.txt", "Messages")))];
}
function testsResult(run, file) {
  const failed = run.lines.length - run.passed;
  return [card(`${run.passed} of ${run.lines.length} tests passed`, failed ? h("p", {class: "error"}, `${failed} failed; they are listed first.`) : null,
    table(["Result", "Test"], [...run.lines].sort((a, b) => (b[0] === "F") - (a[0] === "F")).map(line =>
      [h("td", {class: line[0] === "P" ? "yes" : "no"}, line[0] === "P" ? "✓ PASS" : "✗ FAIL"), line.slice(4).trim().replace(/ {2,}/g, "  ")])),
    h("div", {class: "fields"}, run.groups.includes("matrix") ? file("test_matrix.csv", "Test matrix as CSV") : null, file("log.txt", "Messages")))];
}

/* ---- view 3: timings ----------------------------------------------------------------------------------- */
async function timingsView() {
  const STUDY = [["versions", "Compare all versions", "serial, OpenMP, MPI and CUDA, before and after optimisation"],
                 ["strong", "Strong scaling", "same grid, more and more workers"], ["weak", "Weak scaling", "the grid grows with the workers"]];
  /* the settings of our Phase 2 timings: fewer hours on the large grids, every hour is the same work */
  const USUAL = {S: [32, 48], M: [4, 48], L: [1, 12], XL: [1, 2]};
  const members = number(4, 1, 32), hours = number(48, 1, 48), reps = number(5, 1, 10);
  const workers = number(Math.max(1, Math.floor(state.cores / 2)), 1, state.cores);
  const tier = select(Object.entries(GRIDS).map(([t, g]) => [t, `${t}: ${g[1]}`]), "M", () => { [members.value, hours.value] = USUAL[tier.value]; });
  const version = select(["omp", "mpi"].filter(v => state.versions[v].ok).map(v => [v, state.versions[v].name]), "omp");
  const optimized = h("input", {type: "checkbox"}), one = h("div", {class: "fields"},
    h("label", {}, "Version", version), h("label", {class: "check"}, optimized, "with the Phase 3 optimisation"));
  const form = jobForm("/api/timing", "Measure", () => ({study: picked(form, "study"), tier: tier.value, members: members.valueAsNumber, hours: hours.valueAsNumber,
      reps: reps.valueAsNumber, workers: workers.valueAsNumber, version: version.value, optimized: optimized.checked}),
    h("p", {class: "quiet"}, "Close other programs first; they disturb the times."),
    h("fieldset", {}, h("legend", {}, "What to measure"), radios("study", STUDY, "versions", () => { one.hidden = picked(form, "study") === "versions"; })),
    one, h("div", {class: "fields"}, h("label", {}, "Grid", tier), h("label", {}, "Members", members), h("label", {}, "Hours", hours),
      h("label", {}, "Most threads or processes", workers), h("label", {}, "Timed runs", reps)));
  one.hidden = true;
  return [h("div", {class: "head"}, h("h2", {}, "Timings")), form, await savedCard("timing", "Earlier timing studies")];
}

/* ---- view 4: tests ----------------------------------------------------------------------------------------- */
async function testsView() {
  const GROUPS = [["matrix", "Test matrix: every version on all grids, many worker counts, edge cases (several minutes)"], ["errors", "Wrong input must give a message, not a crash"],
                  ["determinism", "Ten runs must give the same result"], ["gputools", "NVIDIA memory and race checks of the GPU version"]];
  const boxes = GROUPS.map(([name, text]) => h("label", {class: "check"}, h("input", {type: "checkbox", value: name,
    checked: ["errors", "determinism"].includes(name), disabled: name === "gputools" && !state.versions.cuda.ok}), text));
  const optimized = h("input", {type: "checkbox"});
  return [h("div", {class: "head"}, h("h2", {}, "Tests")),
    jobForm("/api/tests", "Run the tests", () => ({groups: boxes.map(b => b.firstChild).filter(i => i.checked).map(i => i.value), optimized: optimized.checked}),
      h("p", {}, "The test suite of the project (tests/run_tests.py). It checks every version against the instructor’s reference and the serial program."),
      h("fieldset", {}, h("legend", {}, "Groups"), boxes), h("label", {class: "check", style: "margin-bottom:14px"}, optimized, "with the Phase 3 optimisations on")),
    await savedCard("tests", "Earlier test runs")];
}

/* ---- view 5: saved runs ---------------------------------------------------------------------------------------- */
async function savedCard(kind, title) {
  const runs = (await get("/api/runs")).filter(r => r.kind === kind);
  const result = r => kind === "forecast" ? h("td", {class: "num"}, seconds(r.times.wall)) : kind === "tests" ? `${r.passed} of ${r.lines.length} passed` : `${r.rows.length} rows`;
  return card(title, runs.length ? table(["Run", "Date", kind === "forecast" ? "Time" : "Result"],
    runs.map(r => [h("a", {href: "#run/" + r.id}, r.title), r.date, result(r)])) : h("p", {class: "quiet"}, "Nothing here yet."));
}
async function runsView() {
  const forecasts = (await get("/api/runs")).filter(r => r.kind === "forecast"), names = forecasts.map(r => [r.id, `${r.title} (${r.date})`]);
  const box = h("div"), a = select(names, names[0]?.[0]), b = select(names, names[1]?.[0]);
  async function compareRuns() {
    try {
      const c = await get(`/api/compare?a=${a.value}&b=${b.value}`), rows = [];
      c.days[0].forEach((day, i) => day.districts.forEach((d, k) => {
        const other = c.days[1][i]?.districts[k];
        if (other) rows.push([day.title, d.name, ADVICE[d.advice[1]], ADVICE[other.advice[1]], h("td", {class: d.advice[1] === other.advice[1] ? "yes" : "no"}, d.advice[1] === other.advice[1] ? "✓ same" : "✗ different")]);
      }));
      const different = rows.filter(r => r[4].className === "no").length;
      box.replaceChildren(h("h3", {}, different ? `${different} of ${rows.length} decisions are different` : `All ${rows.length} decisions are the same`),
        table(["Period", "District", "First", "Second", ""], rows), h("h3", {}, "Hour by hour (scripts/tier_agreement.py)"), h("pre", {}, c.text));
    } catch (e) { box.replaceChildren(h("p", {class: "error"}, e.message)); }
  }
  return [h("div", {class: "head"}, h("h2", {}, "Saved runs")), await savedCard("forecast", "Forecasts"),
    forecasts.length > 1 ? card("Does another grid or number of members change the advice?",
      h("div", {class: "fields"}, h("label", {}, "First forecast", a), h("label", {}, "Second forecast", b), h("button", {type: "button", onclick: compareRuns}, "Compare")), box) : "",
    await savedCard("timing", "Timing studies"), await savedCard("tests", "Test runs")];
}

/* ---- show the view that the address names ------------------------------------------------------------------------- */
const VIEWS = {forecast: forecastView, timings: timingsView, tests: testsView, runs: runsView, run: runView};
async function show() {
  const [name, id] = (location.hash.slice(1) || "forecast").split("/");
  hideTip();
  document.querySelectorAll("nav a").forEach(a => a.hash.slice(1) === name ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  try { $("view").replaceChildren(...await (VIEWS[name] || forecastView)(id)); }
  catch (e) { $("view").replaceChildren(card("This page cannot be shown", h("p", {class: "error"}, e.message))); }
}
$("build").onclick = async () => { try { await post("/api/build"); } catch (e) { alert(e.message); } refresh(); };
$("quit").onclick = async () => {
  if (state.job?.state === "running" && !confirm("A job is still running. Stop it and quit?")) return;
  await post("/api/quit"); setTimeout(refresh, 1500);
};
addEventListener("hashchange", show);
refresh().then(() => state && show());
