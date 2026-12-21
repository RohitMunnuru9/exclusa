// Isolate Python from the UI and pass user text as data, never as Python code.
importScripts("pyodide.js");
async function start() {
  const py = await loadPyodide();
  const response = await fetch("exclusa.pyz");
  if (!response.ok) throw Error("CLI archive unavailable");
  py.FS.writeFile("/exclusa.pyz", new Uint8Array(await response.arrayBuffer()));
  py.runPython(`
import sys, json
sys.path.insert(0, "/exclusa.pyz")
from exclusa.preview import preview
from exclusa import Error
from exclusa.lab import analyze

def compare(raw):
    data = json.loads(raw)
    paths = data["paths"]
    try:
        if "lab" in data:
            return json.dumps({"report": analyze(data["rules"], paths, fold=data["fold"], **data["lab"])})
        before = preview(data["original"], paths, ignorecase=data["initial"])
        after = preview(data["rules"], paths, ignorecase=data["fold"])
        for old, new in zip(before, after):
            new["changed"] = old["ignored"] != new["ignored"]
        return json.dumps({"rows": after})
    except (Error, UnicodeError) as error:
        return json.dumps({"error": str(error)})
`);
  const compare = py.globals.get("compare");
  self.onmessage = ({data}) => {
    try {
      postMessage({...JSON.parse(compare(JSON.stringify(data))), id: data.id});
    } catch {
      postMessage({error: "Could not evaluate this input. Check the rules and paths.", id: data.id});
    }
  };
  postMessage({ready: true});
}
start().catch(() => postMessage({failed: true}));
