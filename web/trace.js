// Routes show the selected folder and its siblings. Others go directly to the root.
const ns = "http://www.w3.org/2000/svg";
const fileIcon = '<svg viewBox="0 0 22 26"><path d="M3 2h10l6 6v16H3zM13 2v7h6M7 14h8M7 18h5"/></svg>';
function wire(svg, d, tone, active = false, delay = 0) {
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", d);
  path.setAttribute("pathLength", "100");
  path.setAttribute("vector-effect", "non-scaling-stroke");
  path.classList.add("wire", tone);
  svg.append(path);
  if (active) {
    const pulse = path.cloneNode();
    pulse.classList.add("pulse");
    pulse.style.animationDelay = delay + "ms";
    svg.append(pulse);
  }
}
function route(x, y, end, dest) {
  const mid = (x + end) / 2;
  return "M" + x + " " + y + " C" + mid + " " + y + " " + mid + " " + dest + " " + end + " " + dest;
}
function trace(rows, currentIndex, onPick) {
  const map = $("map");
  const scroll = $("canvas").scrollTop;
  map.replaceChildren();
  const chosen = rows[currentIndex];
  const mobile = matchMedia("(max-width:610px)").matches;
  const h = Math.max(mobile ? 262 : 307, rows.length * (mobile ? 58 : 65));
  map.style.height = h + "px";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 1000 " + h);
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("aria-hidden", "true");
  map.append(svg);
  const y = i => (i + .5) * h / rows.length;
  const block = chosen.parent;
  const folder = block || chosen.path.split("/").slice(0, -1).join("/");
  const grouped = row => !folder || row.path.startsWith(folder + "/");
  const rootY = rows.length > 6 ? y(currentIndex) : h / 2;
  const count = rows.filter(grouped).length;
  const center = rows.reduce((sum, row, i) => sum + (grouped(row) ? y(i) : 0), 0) / count;
  const folderY = Math.max(93, Math.min(h - 89, rows.length > 6 ? rootY : center));
  const target = mobile ? 475 : 590;
  const hub = mobile ? 247 : 330;
  const color = chosen.ignored ? "stop" : "pass";
  function node(name, image, label, x, top) {
    const group = el("div", "", "node " + name);
    const art = el("img", "");
    art.src = image;
    art.alt = "";
    group.append(art, el("code", label));
    group.style.left = x / 10 + "%";
    group.style.top = top + "px";
    map.append(group);
    return group;
  }
  if (!mobile) node("root", "repo.svg", "repo", 81, rootY);
  wire(svg, route(mobile ? 0 : 81, rootY, hub, folderY), color, true);
  const focus = node("folder", "folder.svg", folder ? folder + "/" : "./", hub, folderY);
  focus.title = folder || "Repository root";
  if (block) focus.append(el("b", "−", "gate"));
  rows.forEach((row, i) => {
    const active = currentIndex === i;
    const kind = row.ignored ? "stop" : "pass";
    const here = grouped(row);
    const d = here ? route(hub, folderY, target, y(i))
      : route(mobile ? 0 : 81, rootY, target, y(i));
    wire(svg, d, row.parent ? "blocked" : kind, active && !row.parent, 400);
    const button = el("button", "", "decision " + kind);
    button.style.top = y(i) + "px";
    button.setAttribute("aria-pressed", active);
    button.title = row.path;
    button.setAttribute("aria-label", row.path + (row.ignored ? ", ignored" : ", kept"));
    const file = el("span", "", "file");
    file.innerHTML = fileIcon;
    const label = here && folder ? row.path.slice(folder.length + 1) || row.path : row.path;
    button.append(file, el("code", label), el("span", row.ignored ? "Ignored" : "Kept", row.ignored ? "ignored" : "kept"));
    if (row.changed) button.append(el("b", "Δ", "delta"));
    button.onclick = () => onPick(i);
    map.append(button);
  });
  $("canvas").scrollTop = scroll;
}
