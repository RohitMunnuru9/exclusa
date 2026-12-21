"""Build a reproducible zipapp. --web also bundles a pinned browser Python runtime."""
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = "https://registry.npmjs.org/pyodide/-/pyodide-0.27.7.tgz"
INTEGRITY = "RUSVJlhQdfWfgO9hVHCiXoG+nVZQRS5D9FzgpLJ/VcgGBLSAKoPL8kTiOikxbHQm1kRISeWUBdulEgO26qpSRA=="


def entry(name):
    info = zipfile.ZipInfo(name)
    info.create_system = 3  # same ZIP metadata on Windows, Linux and macOS
    return info


def build(dest):
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / "exclusa.pyz"
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr(entry("__main__.py"), "from exclusa.cli import main\nraise SystemExit(main())\n")
        for path in sorted((ROOT / "exclusa").glob("*.py")):
            source = path.read_bytes().replace(b"\r\n", b"\n")
            archive.writestr(entry("exclusa/" + path.name), source)
    print("SHA256", hashlib.sha256(target.read_bytes()).hexdigest(), target)
    return target


def receipts(dest):
    """Record Git verdicts only for the bundled examples, before and after each edit."""
    sys.path.insert(0, str(ROOT))
    from exclusa.preview import preview
    from exclusa.lab import analyze, verify
    from exclusa.prove import _git_env, git_ignored

    examples = json.loads((ROOT / "web/examples.json").read_text(encoding="utf-8"))
    version = subprocess.check_output(["git", "--version"], text=True).strip()
    records = []
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["git", "init", "-q"], cwd=tmp, env=_git_env(tmp), check=True)
        for _, rules, paths, edited in examples:
            names = paths.splitlines()
            raw = [name.encode() for name in names]
            for text, fold in [(rules, False), (edited or rules, edited is None)]:
                Path(tmp, ".gitignore").write_bytes(text.encode() + b"\n")
                truth = git_ignored(tmp, raw, fold)
                if truth is None:
                    raise RuntimeError("Git could not verify the playground")
                answers = [name in truth for name in raw]
                rows = preview(text, names, ignorecase=fold)
                if answers != [d["ignored"] for d in rows]:
                    raise ValueError(f"Git disagrees with the playground for {text!r}")
                records.append(dict(rules=text, paths=names, fold=fold, answers=answers, rows=rows))
    verified = []
    for i, (_, a, paths, edited) in enumerate(examples):
        goals = records[2*i+1]["answers"]
        for options in [dict(goals=goals), dict(b=edited or "*.LOG\n*.log")]:
            report = analyze(a, paths.splitlines(), **options)
            verify(report)
            verified.append(report)
    payload = json.dumps(dict(examples=examples, version=version, records=records, verified=verified))
    (dest / "receipts.js").write_text("const evidence = " + payload + ";\n", encoding="utf-8")


def browser(dest):
    shutil.copytree(ROOT / "web", dest, dirs_exist_ok=True)
    receipts(dest)
    with urllib.request.urlopen(RUNTIME, timeout=90) as response:
        data = response.read()
    if hashlib.sha512(data).digest() != base64.b64decode(INTEGRITY):
        raise ValueError("Unexpected Pyodide package digest")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for name in ("pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip"):
            (dest / name).write_bytes(archive.extractfile("package/" + name).read())
        for member in archive.getmembers():
            if member.isfile() and "LICENSE" in member.name.upper():
                (dest / Path(member.name).name).write_bytes(archive.extractfile(member).read())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web", action="store_true")
    args = parser.parse_args()
    folder = ROOT / "dist"
    build(folder)
    if args.web:
        browser(folder)
