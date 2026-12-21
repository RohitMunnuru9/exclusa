"""Build a reproducible zipapp. --web also bundles a pinned browser Python runtime."""
import argparse
import base64
import hashlib
import io
from pathlib import Path
import shutil
import tarfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = "https://registry.npmjs.org/pyodide/-/pyodide-0.27.7.tgz"
INTEGRITY = "RUSVJlhQdfWfgO9hVHCiXoG+nVZQRS5D9FzgpLJ/VcgGBLSAKoPL8kTiOikxbHQm1kRISeWUBdulEgO26qpSRA=="


def build(dest):
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / "exclusa.pyz"
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr(zipfile.ZipInfo("__main__.py"), "from exclusa.cli import main\nraise SystemExit(main())\n")
        for path in sorted((ROOT / "exclusa").glob("*.py")):
            archive.writestr(zipfile.ZipInfo("exclusa/" + path.name), path.read_bytes())
    print("SHA256", hashlib.sha256(target.read_bytes()).hexdigest(), target)
    return target


def browser(dest):
    shutil.copytree(ROOT / "web", dest, dirs_exist_ok=True)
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
