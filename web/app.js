const $ = id => document.getElementById(id);
const cases = [
  ["Excluded parent", "config/\n!config/.env.example",
   "config/.env.example\nconfig/.env\nconfig/local.json\nREADME.md", "config/*\n!config/.env.example"],
  ["Last rule wins", "*.log\n!important.log\n*.log", "important.log\ntrace.log\nnotes.txt", "*.log\n!important.log"],
  ["Double star", "src/*/test.py", "src/test.py\nsrc/unit/test.py\nsrc/a/b/test.py\napp/test.py", "src/**/test.py"],
  ["UTF-8 bytes", "caf?", "café\ncafe\ncafè\ncaffè", "caf??"],
  ["Case folding", "*.LOG", "debug.log\ndebug.LOG\nnotes.md", "*.log"]
];
let current = 0, selected = 0, ready = false, worker, timer, watch, id = 0;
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
  [...$("samples").children].forEach((b, j) => b.setAttribute("aria-pressed", j === index));
  update();
}
cases.forEach(([title], index) => {
  const b = el("button", title);
  b.onclick = () => choose(index);
  $("samples").append(b);
});
$("reset").onclick = () => choose(current);
$("fix").onclick = () => {
  if (current === 4) $("fold").checked = true;
  else $("rules").value = cases[current][3];
  update();
};
for (const name of ["rules", "paths", "fold"]) $(name).oninput = update;
function clear(message) {
  $("output").replaceChildren();
  $("summary").textContent = "";
  $("detail").textContent = message;
}
function update() {
  clearTimeout(timer);
  const key = ++id;
  const paths = $("paths").value.split("\n").filter(Boolean);
  $("fix").hidden = $("rules").value !== cases[current][1] || $("fold").checked;
  if (!paths.length || paths.length > 40) return clear("Enter between 1 and 40 paths.");
  if (!ready) return clear("Waiting for Python. You can edit the example while it loads.");
  clear("Checking…");
  timer = setTimeout(() => {
    if (!watch) watch = setTimeout(() => fail("Time limit reached. Shorten the input and reload."), 5000);
    worker.postMessage({rules: $("rules").value, original: cases[current][1], initial: false,
                        paths, fold: $("fold").checked, id: key});
  }, 120);
}
function show(rows) {
  $("output").replaceChildren();
  selected = Math.min(selected, rows.length - 1);
  const changes = rows.filter(row => row.changed).length;
  $("summary").textContent = rows.length + " paths · " + changes + " changed";
  rows.forEach((row, index) => {
    const b = el("button", "", "decision");
    b.setAttribute("aria-pressed", index === selected);
    b.append(el("span", row.ignored ? "Ignored" : "Kept", row.ignored ? "ignored" : "kept"),
             el("code", row.path), el("small", row.changed ? "Changed" : row.line ? "L" + row.line : "—"));
    b.onclick = () => {
      selected = index;
      show(rows);
      $("output").children[index].focus({preventScroll: true});
    };
    $("output").append(b);
  });
  const r = rows[selected];
  const title = r.line ? "Line " + r.line + "  ·  " + r.rule : "No matching rule";
  let reason = r.ignored ? "This rule excludes the path." : "This path stays visible.";
  if (r.line && !r.ignored) reason = "The last matching rule is an exception. This path stays visible.";
  if (r.parent) reason = "Git stops at the excluded folder " + r.parent + "/."
    + (r.blocked.length ? " The exception on line " + r.blocked.join(", ") + " cannot bring this file back." : "");
  $("detail").replaceChildren(el("strong", title), el("p", reason));
}
function fail(message) {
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
  $("status").textContent = "Loading Python…";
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
      $("status").textContent = "● Python running locally";
      update();
    } else if (data.error) clear(data.error);
    else show(data.rows);
  };
}
$("retry").onclick = start;
choose(0);
start();
