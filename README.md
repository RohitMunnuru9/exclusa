# exclusa

**Fix a Git ignore rule without losing sight of what else changes.** Trace a hidden file, generate a repair from the outcomes you want, then challenge it with paths you didn't think to test.

[Code Olympics Winter 2026](https://codeolympics.com/winter-2026/brief/) · **Precision**

[**Open the playground ↗**](https://rohitmunnuru9.github.io/exclusa/) &nbsp; · &nbsp; [Download the Python CLI](https://rohitmunnuru9.github.io/exclusa/exclusa.pyz) &nbsp; · &nbsp; [Test evidence](TESTING.md) &nbsp; · &nbsp; [Inside the matcher](EXPLAIN.md) &nbsp; · &nbsp; [CI runs](https://github.com/RohitMunnuru9/exclusa/actions/workflows/ci.yml)

[![Compare finds a nested file exposed by the one-character change](comparison.png)](https://rohitmunnuru9.github.io/exclusa/#compare)

## [Watch a repair challenge itself](https://rohitmunnuru9.github.io/exclusa/#repair)

The first patch passes all four requested outcomes. Then exclusa discovers that `a/config/a` would become visible. It rejects that candidate, keeps the counterexample as a constraint and finds a second patch that preserves the nested folder. Expand **Inspect candidate** to see the rejected rules.

Repair starts with a low-edit candidate and searches for changes outside your targets. Each round tries up to 64 single-character deletions to shrink a witness. It retains earlier constraints and accepts a replacement only if it satisfies the new constraint without increasing the count of unexpected changes on the shared sample. It stops after six rounds, on a clean sample or when no suitable alternative remains. Unresolved changes stay visible. JSON replay checks the witnesses and the final comparison against Git.

## A fix that passes four examples can still expose a fifth file

1. Open [Compare](https://rohitmunnuru9.github.io/exclusa/#compare). The proposed edit changes `config/` to `config/*`. It lets the sample file through. It also makes **`a/config/a`** visible. The original rule matched directories named `config` anywhere. Adding the star anchored the pattern to the root ignore file.
2. Select **Preserve A for this path**. The counterexample becomes a fifth requirement. Repair tests candidate patches and proposes `**/config/*` while retaining the exception. Check the diff and the list of other paths that change.
3. Choose **JSON report**. Save the [CLI archive](https://rohitmunnuru9.github.io/exclusa/exclusa.pyz) beside the report and run the following with Python 3.11+ and Git 2.52+.

```sh
python exclusa.pyz replay exclusa-report.json
```

The CLI recomputes the analysis, then asks Git about every path under **both** rule sets in a temporary repository. The report includes your rules, paths, requested outcomes, patch, and verdicts. Review it before sharing. The browser runs locally. The build checks both sides of ten preset analyses against Git. Custom inputs are labeled separately until you replay them yourself.

**Search limits.** Compare tries the supplied paths and up to 256 generated probes derived from rule text and short names. It returns the shortest observed difference by UTF-8 byte length. Agreement on that sample cannot establish equivalence. Repair tests selected local rewrites and exact-path exceptions. It can miss a valid or smaller patch. It never writes to your project.

## Trace the original mistake

[![Live path trace showing Git stopping at config/ before an exception can apply](playground.png)](https://rohitmunnuru9.github.io/exclusa/)

Select **Replay** to follow the selected file through the rules. Choose **Try the fix** to change one character, then select the two configuration files to compare their outcomes. The screenshot shows a local build. The deployed examples display the Git version that checked them.

## One character changes the answer

You want to share an example configuration and keep the real credentials out of Git. This looks reasonable.

```gitignore
config/
!config/.env.example
```

Git ignores **both** files. The first line excludes the folder. Git stops there, so the exception never gets a chance. Change `config/` to `config/*` and the exception works for this direct child.

| Untracked path | Original | After adding `*` | Why |
|---|---|---|---|
| `config/.env.example` | Ignored | **Kept** | Line 2 can now apply |
| `config/.env` | Ignored | Ignored | Line 1 still matches the file |
| `README.md` | Kept | Kept | Neither line matches |

[Try the fix](https://rohitmunnuru9.github.io/exclusa/) and click any path for its deciding rule. Replace the examples with your own rules and paths. The browser runs the same Python archive you can download, in a worker using Pyodide. Your inputs stay in the tab. The build records Git answers for the five examples before and after each edit. A comparison appears only when the rules, paths and case setting match a recorded example. The CLI adds nested ignore files and comparisons with a real Git installation.

## Run from a clean checkout

Python 3.11+ · standard library only for the CLI, library and test suite. Use `python3` where needed. Git 2.52+ is recommended for live comparisons.

```sh
git clone https://github.com/RohitMunnuru9/exclusa.git
cd exclusa
python -m unittest
```

**Precision test command** — `python -m unittest`. Allow several minutes on Windows. Platform-specific tests can skip. Recorded comparisons work without Git. A live comparison runs when Git is available.

For a quick challenge, try the boundary case that exposed a real bug during development.

```sh
python -m exclusa try 'foo**/bar' foobar
python -m exclusa try '[z-a]' z
python -m exclusa.prove --cases 10 --seed 42
```

The first path is kept on modern Git. The second is ignored. The third command creates disposable repositories and compares decisions **and** file lists against your Git. Change the seed to choose another sample. A mismatch exits 1, an incomplete comparison exits 2.

## The evidence

**9,516,600 comparisons, zero differences** in a bounded exhaustive sweep on Git 2.55 for Windows. Every pattern of one to five bytes over `ab*?[]` meets every name of one to eight bytes over `ab`, then `aB` with case folding. [Reproduce both runs](TESTING.md#exhaustive-short-patterns).

Separately, the [historical ledger](TESTING.md) records **24,017,304 decisions** and **9,103 file lists** with zero reported differences across development runs. It includes 590 ignore files from Git, CPython, Node.js, Kubernetes and Linux, exercised on 216,261 real paths and 38,526 targeted probes. These counts include repeated inputs across builds. They do not guarantee equivalence on untested inputs.

`python verify.py --check` replays the committed fixtures, checks this table and sums the historical ledger. It does not rerun the external repositories or millions of historical queries.

| What | Size | Result |
|---|---|---|
| Official GitHub templates (github/gitignore, CC0) | 314 templates, 34,030 paths | 0 differences from git version 2.55.0.windows.2 |
| Recorded random .gitignore files | 1,200 files, 667,200 decisions | 0 differences from git version 2.55.0.windows.2 |
| Dead '!' rules found by lint in GitHub's Prestashop template | 18 | each confirmed by git |
| Unit tests (python -m unittest) | 123 | one command |

**Would the tests catch a broken implementation?** [Mutation testing](tools/mutate.py) deliberately changes one behavior at a time. The first run caught 27 of 32 mutations. After investigating the misses, adding regression cases and replacing one equivalent mutation, the suite caught all 32. This measures sensitivity to those specific edits. Branch coverage is reported separately by the CI evidence job.

## Challenge the boundaries

| Input | What the tests exercise | Source |
|---|---|---|
| Empty | Blank files, comments, lone `!`, spaces and bare stars | [Empty](tests/test_hostile.py) |
| Malformed | Unclosed brackets, invalid UTF-8, NUL bytes, CR-only lines, repeated BOMs | [Malformed](tests/test_hostile.py) |
| Huge | 100,000 rules, 10,000 path components, the 100 MiB cutoff, a 20,000-file walk | [Huge](tests/test_hostile.py) |
| Ambiguous | Blocked exceptions, directory-only rules, nested precedence, ASCII case folding, `**` boundaries | [Rule tests](tests/test_must_pass.py) |
| Unexpected failures | Missing Git answers, linked directories, paths outside a root, empty proof runs | [Boundaries](tests/test_boundaries.py) |
| Optimized matching | Compare the one-pass matcher with separate matches on every parent | [Self-check](tests/test_selfcheck.py) |
| Browser and build | Rule edits, UTF-8, folder hints, isolated CLI archive | [Preview](tests/test_preview.py) |
| Repair and comparison | Conflicting targets, literal wildcard filenames, seeded decisions, modified reports, live Git replay | [Lab](tests/test_lab.py) |

## Use it in a project

Run these commands from the checkout. Replace `PROJECT` with your target folder. Pass global options before the command.

```sh
python -m exclusa --root PROJECT explain config/.env.example
python -m exclusa --root PROJECT check -n config/.env README.md
python -m exclusa --root PROJECT ls
python -m exclusa lint PROJECT/.gitignore
```

For the download, replace `python -m exclusa` with `python exclusa.pyz`. Rebuild with `python tools/build.py`. The archive contains the Python package and entry point. No Git installation is needed for local decisions.

- `check` and `try` return 0 for an ignored path and 1 for a kept path. `lint` returns 1 for findings. Use `explain` for the deciding rule and any blocked exceptions.
- Set `--ignorecase true` or `--ignorecase false` to match the repository. Use `--excludes-file FILE` for a global excludes file. The CLI reads `.git/info/exclude` automatically.
- For the library, start a new instance when ignore files change. Each instance caches parsed rules.

```python
from exclusa import Exclusa
from exclusa.preview import preview

tree = Exclusa(".", ignorecase=False)
decision = tree.decide("config/.env.example")
print(decision.ignored, decision.via_parent, decision.rule)
print(preview("*.log\n!important.log", ["debug.log", "important.log"]))
```

## Engineering decisions

1. **Walk parents first.** An excluded directory ends the decision. For visible directories the deepest applicable ignore file wins, then the last matching rule within it. The decision retains the source line and any blocked exceptions for explanation.
2. **Match bytes.** In UTF-8, `caf?` misses `café` while `caf??` matches it. A Unicode-character glob would disagree with Git.
3. **Remember previously solved positions.** Repeated `**` can cause recursive backtracking. Memoization avoids re-solving the same matcher states. On one [recorded stress case](TESTING.md#speed-against-git-on-hostile-patterns), Git took 38.36 seconds and exclusa took 0.021 seconds. Timings depend on inputs and hardware. Large inputs can still consume substantial memory and time.
4. **Ask Git for expected answers.** The live prover caught a wrong assumption about `**` after literal text. [The fix](https://github.com/RohitMunnuru9/exclusa/commit/73e5a20) preserves the boundary when stripping a literal prefix.

## Scope

- Answers concern **untracked paths**, like `git check-ignore --no-index`. Tracked files, sparse checkout, attributes, pathspec magic and automatic Git configuration discovery are outside the model. Ignore rules alone cannot protect stored secrets.
- Targets modern Git semantics. Git before 2.52 differs on some double stars. macOS Unicode precomposition and Git for Windows path-length restrictions are not emulated. Directory traversal through links and walking Git metadata are intentionally restricted.
- The playground handles one root file and up to 40 relative paths, with a 4,096-character limit per field. Repair and Compare use clean relative paths of at most 512 characters each. Their targets and generated probes are hypothetical. Use the CLI for independent verification against Git.

## AI use and provenance

Planning notes and a catalogue of Git behavior were prepared before kickoff. Claude Code helped implement the matcher, CLI, tests and documentation during the build. OpenAI Codex audited the results, fixed path handling and incomplete comparisons, added the exhaustive sweep, browser playground, packaging and CI checks, and revised the documentation. Tests compare the implementation with Git and preserve regressions found during development. [EXPLAIN.md](EXPLAIN.md) walks through the code and verification process.
