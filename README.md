# exclusa

**Discipline: Precision** · Code Olympics Winter 2026

**Which files does `.gitignore` exclude? exclusa gives exactly the answer git gives, proves it against git itself, explains *why*, and never hangs, not even on patterns that freeze git.**

Pure Python standard library. Nothing to install. Python 3.11+ (on macOS and Linux, type `python3` where this page says `python`).

## Judge it in 3 minutes

```bash
git clone https://github.com/RohitMunnuru9/exclusa && cd exclusa
python -m unittest                 # all tests, one command (about 1-2 minutes)
python verify.py                   # recomputes every number in the table below
python -m exclusa.prove            # fresh random repositories checked against the git on YOUR machine
```

Then attack it yourself. `try` shows exclusa's answer next to your own git's:

```bash
python -m exclusa try 'foo**/bar' foobar
python -m exclusa try '[z-a]' z
python -m exclusa try 'config/' config/.env.example
```

## The problem

Every developer has written a `.gitignore` rule that did not do what they thought. And every tool that has to honour `.gitignore` without running git (backup and sync tools, file watchers, packagers, search tools, AI coding agents that pack a repository into a prompt) has to re-implement git's rules. When they get it wrong, secrets like `.env` end up in uploads, packages and prompts, or wanted files silently vanish.

The rules are subtle, and the popular libraries get them wrong. On 17 December 2026 their open issues included a pattern that crashes one (`gitignore_parser` #84: a line that is just `**`), escapes and character classes that do not match git (#89), and a `**` chain that freezes the other with catastrophic backtracking (`pathspec` #131).

Git itself does not help you understand a decision:

```gitignore
config/
!config/.env.example
```

Most people expect `config/.env.example` to be kept. Git ignores it, and `git check-ignore -v` blames line 1 without saying why line 2 has no effect. exclusa says why:

```text
$ python -m exclusa explain config/.env.example
config/.env.example: IGNORED, because its folder 'config/' is excluded by .gitignore:1:config/
  git never looks inside an excluded folder, so nothing below 'config/' can be re-included.
  Your rule .gitignore:2:!config/.env.example matches this path but has no effect for that reason.
  Fix: exclude the folder's contents instead of the folder, e.g. 'config/*' or 'config/**', then '!' works.
```

## Results

Every number in these two tables is printed by `python verify.py`; nothing is typed by hand.

| What | Size | Result |
|---|---|---|
| Official GitHub templates (github/gitignore, CC0) | 314 templates, 34,030 paths | 0 differences from git version 2.55.0.windows.2 |
| Recorded random .gitignore files | 1,200 files, 667,200 decisions | 0 differences from git version 2.55.0.windows.2 |
| Dead '!' rules found by lint in GitHub's Prestashop template | 18 | each confirmed by git |
| Unit tests (python -m unittest) | 89 | one command |

| Hostile pattern | exclusa time |
|---|---|
| (**/)x20 x, path 100 folders deep (git 2.55: 22.6 s in tools/race_git.py) | 0.00 s |
| (a/**/)x24 z, path 60 folders deep (git 2.55: 38.4 s) | 0.00 s |
| (**/)x2000 z, path 300 folders deep | 0.00 s |
| (*a)x20000, one 40 KB line | 0.01 s |
| a/**/ x150 c, every parent of a 300-folder path | 0.15 s |

The git times come from `python tools/race_git.py` on the machine used for this build (Windows 11, git 2.55); run it to measure your own git. Where git finishes, exclusa gives the same answer.

Beyond the committed tests, exclusa was compared with git on **24,017,304 decisions with 0 mismatches**: random `.gitignore` files and random repositories with nested `.gitignore` files (case-sensitive and case-insensitive), git 2.56.1 on Linux, macOS and Windows in CI, and the real `.gitignore` files of **git, CPython, Node.js, Kubernetes and the Linux kernel** (590 files, 254,787 paths). [TESTING.md](TESTING.md) lists every run, and the mutation test: 32 deliberately broken versions of the code, each removing one rule, and all 32 make a test fail.

## Usage

```bash
python -m exclusa check PATH...      # like git check-ignore -v: the rule that ignores each path
python -m exclusa ls [FOLDER]        # the files git would keep, without needing git
python -m exclusa explain PATH...    # why a path is or is not ignored
python -m exclusa lint [FILE]        # lines that silently do nothing
python -m exclusa try PATTERN PATH   # one pattern, one path, side by side with your git
```

Options: `--root DIR`, `--ignorecase true|false` (git's `core.ignorecase`; default true on Windows and macOS, like a fresh `git init`), `--excludes-file FILE` (`core.excludesFile`). Exit codes follow `git check-ignore`: 0 something is ignored, 1 nothing is ignored, 128 error.

```python
import exclusa
ex = exclusa.Exclusa("path/to/repo", ignorecase=False)
ex.is_ignored("build/app.o")              # True / False
d = ex.decide("config/.env.example")      # .ignored, .rule (file, line), .via_parent, .shadowed
list(ex.walk())                           # every file git would keep
```

`lint` reports only behaviour git really has: `!` rules that cannot apply because their folder is excluded, lines that can never match (unclosed `[`, unknown `[:class:]`, `//`, `./`), UTF-16 files (what PowerShell 5's `>` writes; git ignores nothing from them), CR-only line endings, trailing spaces git removes, trailing tabs git keeps, indented `#` lines, and the `core.ignorecase` bracket trap described below.

## Edge cases covered

The brief asks for hostile input: empty, malformed, huge and ambiguous. Each item below is a test (the test class is named), and each expected answer was checked against git (`tools/check_hostile_expectations.py`).

| Kind | Cases | Tests |
|---|---|---|
| Empty | empty file, only comments, only spaces, lines that are just `!`, `/`, `\`, `*`, `**`, `**/`, `/**`, `#`, `!*` | `test_hostile.Empty` |
| Malformed | unclosed `[`, `[!`, `[]`, `[[:`, `[[:alpha`, trailing `\`, invalid UTF-8, NUL in a line, a second BOM, `\r\r\n`, a lone CR, UTF-16 file, `[a-]`, `[-a]`, `[a-\]`, NUL or wrong types in paths | `test_hostile.Malformed`, `test_must_pass.LineReading`, `test_hostile.Misuse` |
| Huge | 100,000-line file, 10,000-folder-deep path, 1 MB pattern, 100 KB file name, the exact 100 MiB file-size limit, 20,000-file walk, patterns that hang or crash git | `test_hostile.Huge`, `test_must_pass.NeverHangs` |
| Ambiguous | `!` inside an excluded folder, `foo/` against a file `foo`, `/foo` against `a/foo`, `**/foo` vs `**\/foo`, `foo**/bar` (git 2.52+), `[z-a]`, `[a/b]`, ignorecase folds ASCII only, nested `.gitignore` precedence, `info/exclude` vs `core.excludesFile`, path spellings (`./a`, `a//b`, `a/x/../b`), absolute paths, Windows `\` | `test_must_pass.*`, `test_hostile.Ambiguous` |
| Command line | no command, no paths, missing root, path outside the root, missing lint file, stdin, exit codes, non-ASCII output on a cp1252 or ASCII console | `test_hostile.CommandLine` |

### Not handled (on purpose, or not verified)

* **Tracked files.** `.gitignore` does not apply to files git already tracks. exclusa reads ignore files, not git's index, so it answers "would git ignore this if it were untracked", like `git check-ignore --no-index`.
* **Global configuration is not read automatically.** Pass `core.excludesFile` with `--excludes-file` and `core.ignorecase` with `--ignorecase`. `.git/info/exclude` is read.
* **Different semantics, out of scope:** `.gitattributes`, sparse-checkout patterns, pathspec magic such as `:(exclude)`.
* **Git versions before 2.52** treated `foo**/bar` differently; exclusa follows current git.
* **macOS `core.precomposeunicode`** (NFD file names) is not verified: no Mac was available. CI runs the test suite on macOS, but the live git differential was run on Windows.
* **Windows-only git limits on paths:** git for Windows treats `a:b` as a drive path and skips nested `.gitignore` files beyond 260 characters unless `core.longpaths` is set; exclusa does not imitate those limits.

## How it works, and the main decisions

```
.gitignore bytes ──► line reader ──► rules ──► rule engine ──► decision (+ the rule, the reason)
                     (dir.c rules)            parent folders first,
                                              deepest file first,
                                              last matching line wins
                                     each rule ──► matcher (wildmatch.c semantics, memoised)
```

* **Follow git's code, not its documentation.** The documentation says `foo/*` does not match `foo/bar/hello.c`, yet git ignores it (the folder `foo/bar` matches). exclusa ports git's `dir.c` and `wildmatch.c` step by step, quirks included: `[z-a]` matches `z`; with `core.ignorecase=true` an upper-case letter inside `[...]` never matches (we reproduce it and `lint` warns); a NUL byte ends a line; only spaces, not tabs, are trimmed.
* **Git's answers without git's worst case.** Git's matcher is a recursive backtracker; some `**` patterns make it take tens of seconds per path (38 s for `(a/**/)x24 z` above). exclusa's matcher computes exactly the same function but remembers every (pattern position, text position) it has solved, so each is solved once. Two pre-checks skip work that provably cannot match, `**/**/` runs are shortened (they mean the same), and patterns with many `**` segments are matched against all parent folders of a path in one pass. A self-check test compares that one-pass method with the faithful one on every parent folder.
* **Bytes, like git.** `?` matches one byte: `caf?` does not match `café`, `caf??` does.
* **The proof is part of the product.** `python -m exclusa.prove` builds random repositories, asks `git check-ignore`, and compares. It avoids the ways git misleads a naive test harness: it never uses `-v` (it crashes on paths 24+ folders deep), never queries with a trailing `/` (git then treats files as folders), switches off global git configuration, and puts a timeout on every call.
* **Standard library only**, so a judge runs everything with no install, on Windows, Linux or macOS.

The differential prover found one real bug during the build: a `**` after a literal prefix (`foo**/bar`) was treated as special, which git stopped doing in 2.52. Fixed in commit `73e5a20`, with a regression test.

## How AI tools were used

The code was written during the event with Claude (Claude Code) as a pair programmer: it drafted modules and tests from a plan and a catalogue of git's behaviour prepared before kickoff (notes only, no code), and I reviewed the changes, ran everything, and decided what to keep. AI-written code is exactly what this project is built to distrust: every behaviour is checked against git itself, by recorded answers in the test suite and by the live prover, and the prover caught one AI mistake (the `**` boundary rule above) that the hand-written tests had missed. [EXPLAIN.md](EXPLAIN.md) walks through every part of the code in plain words.

## Files

```
exclusa/_wildmatch.py   the matcher (git's wildmatch.c semantics, memoised)
exclusa/_patterns.py    reading .gitignore lines, matching one rule
exclusa/_engine.py      the rule engine and the folder walker
exclusa/_lint.py        lint
exclusa/cli.py          the command line
exclusa/prove.py        the differential prover against git
tests/                  the test suite; tests/data holds the recorded git answers and the templates
tools/                  scripts that recorded the data
verify.py               prints every number in this README
```
