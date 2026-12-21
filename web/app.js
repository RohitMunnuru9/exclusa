const $ = id => document.getElementById(id);
const cases = evidence.examples;
const stories = [
  ["Parent trap", "The parent trap", "Why does Git hide the example file you explicitly kept?",
   "This opens the root folder. Compare to check what happens in nested folders.", "config/*"],
  ["Rule order", "The last word", "Which rule wins when the same log file matches three times?",
   "Remove the duplicate rule so the exception comes last.", "− L3"],
  ["Double star", "One level too deep", "How do you ignore test files at any depth, including the root of src?",
   "Use two stars to match zero or more directories.", "src/**/test.py"],
  ["UTF-8", "One letter, two bytes", "Why does the question mark match e but miss é?",
   "Git reads bytes. Use two question marks for the two bytes of é.", "caf??"],
  ["Case folding", "A matter of case", "Should debug.log match an uppercase extension?",
   "Switch on ASCII case folding to match both spellings.", "Aa → aa"]
];
let current = 0, selected = 0, ready = false, worker, timer, watch, id = 0, decisions = [], applied = false;
let phases = [];
function stopReplay() {
  phases.forEach(clearTimeout);
  phases = [];
  $("map").classList.remove("replaying");
  $("map").removeAttribute("data-phase");
  $("replay").textContent = "▷ Replay";
}
function el(tag, text, cls) {
  const item = document.createElement(tag);
  item.textContent = text;
  if (cls) item.className = cls;
  return item;
}
function choose(index) {
  current = index;
  selected = 0;
  $("rules").value = cases[index][1];
  $("paths").value = cases[index][2];
  $("fold").checked = false;
  $("title").textContent = stories[index][1];
  $("question").textContent = stories[index][2];
  [...$("samples").children].forEach((b, j) => b.setAttribute("aria-pressed", j === index));
  if (window.labMode && window.labMode !== "trace") return openLab(window.labMode, true);
  update();
}
stories.forEach(([title], index) => {
  const b = el("button", "");
  b.append(el("small", "0" + (index + 1)), title);
  b.onclick = () => choose(index);
  $("samples").append(b);
});
$("reset").onclick = () => choose(current);
$("fix").onclick = () => {
  if ($("fix").dataset.custom === "yes") return choose(current);
  const edited = cases[current][3];
  $("fold").checked = !applied && edited === null;
  $("rules").value = applied ? cases[current][1] : edited ?? cases[current][1];
  update();
};
let saved = "";
$("edit").onclick = () => {
  saved = $("paths").value;
  $("editor").showModal();
};
$("editor").oncancel = () => { $("paths").value = saved; };
$("cancel").onclick = () => {
  $("paths").value = saved;
  $("editor").close();
};
$("apply").onclick = () => {
  // Start the new query synchronously. The native close event runs on a later task.
  $("editor").close();
  selected = 0;
  $("canvas").scrollTop = 0;
  if (window.labMode !== "trace") return refreshTargets();
  clear("Tracing paths…");
  update();
};
$("about").onclick = () => $("info").showModal();
$("replay").onclick = () => {
  if (!decisions.length) return;
  if (phases.length) return render();
  const item = decisions[selected];
  const notes = [
    "Read the root .gitignore for " + item.path + ".",
    item.parent ? "Line " + item.line + " excludes " + item.parent + "/. Git stops here."
      : item.line ? "Line " + item.line + " is the last rule that matches." : "No rule matches this path.",
    $("detail").querySelector("p").textContent
  ];
  $("map").classList.add("replaying");
  $("replay").textContent = "□ Stop";
  notes.forEach((note, i) => phases.push(setTimeout(() => {
    $("map").dataset.phase = i + 1;
    $("detail").querySelector("p").textContent = (i+1) + " / 3   " + note;
  }, i * 1800)));
  phases.push(setTimeout(() => render(), 5700));
};
$("rules").onscroll = () => $("numbers").style.transform = "translateY(-" + $("rules").scrollTop + "px)";
for (const name of ["rules", "fold"]) $(name).oninput = update;
function clear(message) {
  $("map").removeAttribute("aria-busy");
  decisions = [];
  $("receipt").textContent = "";
  $("map").replaceChildren();
  $("summary").textContent = "";
  $("detail").replaceChildren();
  $("loading").hidden = false;
  $("loading").textContent = message;
}
function update() {
  stopReplay();
  clearTimeout(timer);
  const key = ++id;
  const paths = $("paths").value.split("\n").filter(Boolean);
  const rules = $("rules").value;
  const fold = $("fold").checked;
  applied = rules === (cases[current][3] ?? cases[current][1]) && fold === (cases[current][3] === null);
  const custom = !applied && (rules !== cases[current][1] || fold);
  $("fix").dataset.custom = custom ? "yes" : "no";
  $("fix").replaceChildren(custom ? "Restore example" : applied ? "Undo fix" : "Try the fix",
    el("span", custom || applied ? "↶" : "→"));
  $("advice").replaceChildren(custom ? "Custom rules are active. Select a path to inspect its decision."
    : stories[current][3]);
  if (!custom) $("advice").prepend(el("code", stories[current][4]), el("br", ""));
  $("numbers").textContent = rules.split("\n").map((_, i) => i + 1).join("\n");
  $("rules").onscroll();
  if (!paths.length || paths.length > 40) return clear("Enter between 1 and 40 paths using Edit paths.");
  if (!ready) {
    // Display verified presets immediately, even before WebAssembly finishes loading.
    const preset = evidence.records.find(item => item.rules === rules && item.fold === fold &&
      item.paths.length === paths.length && item.paths.every((path, i) => path === paths[i]));
    if (!preset?.rows) return clear("Custom inputs need the local Python runtime. Waiting for it to load…");
    const baseline = evidence.records[2 * current];
    return show(preset.rows.map((row, i) => ({...row, changed: baseline.answers[i] !== row.ignored})));
  }
  $("receipt").textContent = "";
  $("map").setAttribute("aria-busy", "true");
  timer = setTimeout(() => {
    if (!watch) watch = setTimeout(() => fail("Time limit reached. Shorten the input and reload."), 5000);
    worker.postMessage({rules, original: cases[current][1], initial: false, paths, fold, id: key});
  }, 90);
}
function show(rows) {
  stopReplay();
  $("map").removeAttribute("aria-busy");
  decisions = rows;
  selected = Math.min(selected, rows.length - 1);
  const reference = evidence.records.find(item =>
    item.rules === $("rules").value && item.fold === $("fold").checked &&
    item.paths.length === rows.length && rows.every((row, i) => row.path === item.paths[i]));
  const same = reference && rows.every((row, i) => row.ignored === reference.answers[i]);
  $("receipt").replaceChildren(el("strong", reference ? (same ? "✓ Matches Git" : "Mismatch") : "Local preview"),
    el("small", reference ? evidence.version.replace("git version ", "Git ") + " · recorded" : "Custom input · exclusa only"));
  const changes = rows.filter(row => row.changed).length;
  $("summary").textContent = rows.length + " paths · " + changes + " changed";
  $("loading").hidden = true;
  render();
}
function render() {
  stopReplay();
  if (!decisions.length) return;
  trace(decisions, selected, i => {
    selected = i;
    render();
    document.querySelector('.decision[aria-pressed="true"]').focus({preventScroll:true});
  });
  const r = decisions[selected];
  let reason = r.ignored ? "The last matching rule excludes this path." : "No rule excludes this path.";
  if (r.line && !r.ignored) reason = "The exception is the last matching rule. The path stays visible.";
  if (r.parent) reason = "Git stops at the excluded folder " + r.parent + "/."
    + (r.blocked.length ? " The exception on line " + r.blocked.join(", ") + " cannot bring this file back." :
      " Every file inside that folder is ignored.");
  const tag = el("span", r.ignored ? "Ignored" : "Kept", r.ignored ? "stop" : "pass");
  const line = r.line ? "L" + r.line + "  " + r.rule : "No match";
  const title = el("div", "", "verdict");
  title.append(tag, el("code", r.path), el("small", line));
  $("detail").replaceChildren(title, el("p", reason));
  $("numbers").replaceChildren(...$("rules").value.split("\n").map((_, i) => el("div", i+1, i+1 === r.line ? "active" : "")));
}
matchMedia("(max-width:610px)").addEventListener("change", () => render());
function fail(message) {
  if (window.labMode && window.labMode !== "trace") labError(message);
  worker.terminate();
  clearTimeout(watch);
  clearTimeout(timer);
  watch = null;
  ready = false;
  $("status").textContent = "Python paused";
  $("retry").hidden = false;
  clear(message + " You can also download the CLI.");
}
function start() {
  $("retry").hidden = true;
  $("status").textContent = "Starting Python…";
  worker = new Worker("worker.js");
  watch = setTimeout(() => fail("Runtime download timed out."), 90000);
  worker.onerror = () => fail("Unable to start Python.");
  worker.onmessage = ({data}) => {
    if (data.failed) return fail("Unable to load Python.");
    if (!data.ready && data.id !== id) return;
    clearTimeout(watch);
    watch = null;
    if (data.ready) {
      ready = true;
      $("status").textContent = "Python running locally";
      if (window.labMode && window.labMode !== "trace") solve();
      else update();
    } else if (window.labMode !== "trace") {
      if (data.error) labError(data.error);
      else displayReport(data.report);
    } else if (data.error) clear(data.error);
    else show(data.rows);
  };
}
choose(0);
$("retry").onclick = start;
start();
