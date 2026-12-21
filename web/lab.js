window.labMode = "trace";
let report, goals = [];
const pathsNow = () => $("paths").value.split("\n").filter(Boolean);
const verdict = flag => flag ? "Ignored" : "Kept";
function openLab(mode, reset = false) {
  const old = window.labMode;
  stopReplay();
  clearTimeout(timer);
  ++id;
  if (ready) { clearTimeout(watch); watch = null; }
  window.labMode = mode;
  if (location.hash !== "#" + mode) history.replaceState(null, "", "#" + mode);
  for (const button of $("modes").children) button.setAttribute("aria-pressed", button.dataset.mode === mode);
  const tracing = mode === "trace", repair = mode === "repair";
  $("workbench").hidden = $("next").hidden = !tracing;
  $("lab").hidden = tracing;
  $("title").textContent = tracing ? stories[current][1] : repair ? "Repair the rules" : "Find the difference";
  $("question").textContent = tracing ? stories[current][2] : repair ?
    "Set the outcome for each file. Check the patch before you use it." :
    "Challenge two rule sets with generated paths. The shortest difference comes first.";
  if (tracing) return update();
  if (old === "trace" || reset) {
    $("leftRules").value = applied ? cases[current][1] : $("rules").value;
    $("rightRules").value = cases[current][3] ?? "*.LOG\n*.log";
    $("labfold").checked = !applied && $("fold").checked;
    goals = [];
  } else if (old === "repair" && report) $("rightRules").value = report.rulesB;
  $("alternate").hidden = repair;
  $("targets").hidden = !repair;
  $("solve").textContent = repair ? "Find a repair →" : "Search for differences →";
  refreshTargets();
}
function refreshTargets() {
  const preset = evidence.records[2*current+1];
  const paths = pathsNow();
  const previous = new Map(goals.map(g => [g.path, g.ignore]));
  goals = paths.map(path => {
    const index = preset.paths.indexOf(path);
    return {path, ignore: previous.get(path) ?? (index < 0 ? false : preset.answers[index])};
  });
  $("targets").replaceChildren(el("h3", "Desired outcomes"));
  goals.forEach(g => {
    const item = el("button", "", "target");
    const label = el("code", g.path);
    function paint() {
      item.className = "target " + (g.ignore ? "stop" : "pass");
      item.replaceChildren(label, el("span", g.ignore ? "Ignore ⇄" : "Keep ⇄"));
    }
    paint();
    item.onclick = () => { g.ignore = !g.ignore; paint(); solve(); };
    $("targets").append(item);
  });
  solve();
}
function labError(message) {
  report = null;
  $("export").hidden = true;
  $("outcome").replaceChildren(el("p", message, "notice"));
  if (!ready && $("status").textContent.includes("paused")) {
    const retry = el("button", "Restart Python ↻");
    retry.onclick = start;
    $("outcome").append(retry);
  }
}
function solve() {
  clearTimeout(timer);
  const key = ++id;
  if (!ready) return labError("Waiting for the local Python engine…");
  const lab = window.labMode === "repair" ? {goals: goals.map(g => g.ignore)} : {b: $("rightRules").value};
  labError("Testing candidate paths…");
  timer = setTimeout(() => {
    if (!watch) watch = setTimeout(() => fail("Time limit reached. Simplify the rules."), 8000);
    worker.postMessage({id:key, rules:$("leftRules").value, paths:pathsNow(), fold:$("labfold").checked, lab});
  }, 140);
}
function displayReport(data) {
  const repair = data.goals !== null;
  const verified = evidence.verified.some(ref => JSON.stringify(ref) === JSON.stringify(data));
  const source = verified ? evidence.version + " · recorded during build" : "Custom inputs · exclusa only";
  report = {...data, verification:source, replay:"python exclusa.pyz replay exclusa-report.json"};
  const changes = data.changed;
  const extra = changes.filter(x => !data.paths.includes(x.path));
  const out = $("outcome");
  out.replaceChildren();
  const head = el("div", "", "metrics");
  for (const [name,n] of [[repair ? "Targets met" : "Rule sets", repair ? data.paths.length : 2],
                          ["Paths tested", data.checks.length],["Differences",changes.length]]) {
    const metric = el("div","");
    metric.append(el("strong",n), el("small",name));
    head.append(metric);
  }
  out.append(head);
  if (repair) {
    const challenge = el("section", "", "challenge");
    challenge.append(el("h3","Self-challenge · " + data.rounds.length +
      (data.rounds.length === 1 ? " counterexample" : " counterexamples")));
    for (const step of data.rounds) {
      const row = el("div", "");
      row.append(el("code",step.witness), el("small", verdict(step.original)+" → "+verdict(!step.original)),
        el("b",step.refined ? "Repaired ✓" : "Unresolved"));
      const detail = el("details","");
      detail.append(el("summary","Inspect candidate"),el("pre",step.candidate));
      challenge.append(row,detail);
    }
    if (!data.rounds.length) challenge.append(el("p","No unexpected changes found in the tested sample."));
    out.append(challenge);
    out.append(el("h3", data.diff.length ? "Suggested edit · " + data.candidates + " candidates tested" : "Already satisfies every target"));
    const patch = el("div","","patch");
    for (const line of data.diff.slice(3)) {
      patch.append(el("code", line, line.startsWith("+") ? "add" : line.startsWith("-") ? "remove" : ""));
    }
    if (data.diff.length) out.append(patch);
    const use = el("button","Trace this patch →","link");
    use.onclick = () => {
      $("rules").value = data.rulesB;
      $("fold").checked = data.ignorecase;
      selected = 0;
      openLab("trace");
    };
    out.append(use, el("p",extra.length ? extra.length + (extra.length === 1 ?
      " extra probe changes. Review it below." : " extra probes change. Review them below.") :
      "No other tested paths changed. Untested paths may still change.", "scope"));
  } else if (changes.length) {
    const first = changes[0];
    out.append(el("h3","Shortest difference among tested paths"));
    const witness = el("div","","witness");
    witness.append(el("code",first.path));
    for (const [side,value,line] of [["A",first.before,first.lineA],["B",first.after,first.lineB]]) {
      const block = el("div", "", value ? "stop" : "pass");
      block.append(el("small",side + (line ? " · line " + line : " · no match")),el("strong",verdict(value)));
      witness.append(block);
    }
    out.append(witness);
    if (!data.paths.includes(first.path) && data.paths.length < 40 &&
        data.paths.concat(first.path).join("\n").length <= 4096) {
      const protect = el("button","Preserve A for this path · repair the rest →","link");
      protect.onclick = () => {
        goals = data.paths.map(path => ({path, ignore:data.checks.find(row => row.path === path).after}));
        goals.push({path:first.path, ignore:first.before});
        $("paths").value = goals.map(g => g.path).join("\n");
        openLab("repair");
      };
      out.append(protect);
    }
  } else out.append(el("p","No difference in this sample. This does not establish equivalence.", "notice"));
  const list = el("details","","ledger");
  list.open = !!changes.length && changes.length < 7;
  list.append(el("summary", changes.length ? "Changed paths · " + changes.length : "Review all tested paths"));
  for (const row of changes.length ? changes : data.checks) {
    const node = el("div","");
    node.append(el("code",row.path),el("small",data.paths.includes(row.path) ? "Input" : "Probe"),
      el("span",verdict(row.before)+" → "+verdict(row.after)));
    list.append(node);
  }
  out.append(list);
  $("export").hidden = false;
  $("proof").replaceChildren(el("strong",verified ? "✓ Both sides checked against Git" : "Replay against your Git"),
    el("small",verified ? source : report.replay));
}
$("download").onclick = () => {
  if (!report) return;
  const link = el("a","");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
  link.download = "exclusa-report.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href),1000);
};
for (const b of $("modes").children) b.onclick = () => {
  if (b.dataset.mode !== window.labMode) openLab(b.dataset.mode);
};
$("labreset").onclick = () => choose(current);
$("labpaths").onclick = () => $("edit").onclick();
$("solve").onclick = solve;
$("toRepair").onclick = () => openLab("repair");
$("toCompare").onclick = () => openLab("compare");
for (const name of ["leftRules","rightRules","labfold"]) $(name).oninput = solve;
function navigate() {
  const mode = location.hash.slice(1);
  if (["repair", "compare", "trace"].includes(mode) && mode !== window.labMode) openLab(mode);
}
window.addEventListener("hashchange", navigate);
navigate();
