# Testing strategy and every run

exclusa makes one claim: **for any .gitignore and any path, it gives git's answer.** A claim about "any" input cannot be proved by examples we pick, so most of the evidence compares exclusa with git itself on inputs nobody chose by hand.

## Four kinds of evidence

| Kind | Where | What it proves | Needs git? |
|---|---|---|---|
| Named edge cases | `tests/test_must_pass.py`, `tests/test_hostile.py` | the cases implementations get wrong, and hostile input (empty, malformed, huge, ambiguous); every expected answer was checked against git with `tools/check_hostile_expectations.py` | no |
| Inputs written by others | `tests/test_templates.py` | all 314 official GitHub templates (CC0), 34,030 paths, against git's recorded answers | no |
| Recorded random inputs | `tests/test_differential.py` | 1,200 generated .gitignore files, 667,200 decisions, against git's recorded answers; plus a short live run when git is installed | no (recorded part) |
| Live random inputs | `python -m exclusa.prove` | fresh random repositories against the git on the machine running it | yes |

A fifth check guards a speed-up rather than git parity: `tests/test_selfcheck.py` compares the one-pass folder matcher used for heavy `**` patterns with the faithful matcher on every parent folder of random paths.

## How expected answers are produced

Never by reading exclusa's own output. Expected answers come from `git check-ignore`, asked in a way that avoids git's own pitfalls (see `exclusa/prove.py`):

* no `-v` (it crashes on paths 24 or more folders deep);
* no trailing `/` on queries (git then treats files as folders); real files and folders are created on disk;
* system and global git configuration switched off, `core.ignorecase` set explicitly;
* a timeout on every call, because git's matcher can take tens of seconds per path on some `**` patterns. A timeout is reported as "git gave up", never counted as a pass or a mismatch.

## Runs against git (git 2.55.0.windows.2, Windows 11)

Matrix mode: one fixed tree of 556 files and folders, many random root `.gitignore` files (`python -m exclusa.prove --matrix`).

| Run | .gitignore files | Decisions | Mismatches | git gave up |
|---|---|---|---|---|
| seeds 5001-5003, case-sensitive | 15,000 | 8,340,000 | 0 | 0 |
| seeds 6001-6003, `core.ignorecase=true` | 15,000 | 8,340,000 | 0 | 0 |
| recorded for the test suite (seeds 424242, 434343) | 1,200 | 667,200 | 0 | 0 |
| **Total** | **31,200** | **17,347,200** | **0** | **0** |

Tree mode: a fresh random repository per case, with `.gitignore` files in random subfolders, so the parent-folder rule and nested precedence are exercised (`python -m exclusa.prove`).

| Run | Repositories | Paths | Mismatches | git gave up |
|---|---|---|---|---|
| seeds 7001-7003, case-sensitive | 9,000 | 83,514 | 0 | 0 |
| seeds 8001-8003, `core.ignorecase=true` | 9,000 | 83,376 | 0 | 0 |
| **Total** | **18,000** | **166,890** | **0** | **0** |

The file list (`exclusa ls`) compared with `git ls-files --others --exclude-standard` (every untracked, not ignored file) on random repositories with nested `.gitignore` files:

| Run | Repositories compared | Different lists | Single paths also checked | Mismatches |
|---|---|---|---|---|
| seeds 9001-9002, case-sensitive | 3,955 | 0 | 37,925 | 0 |
| seeds 9101-9102, `core.ignorecase=true` | 3,955 | 0 | 36,661 | 0 |

## Runs on Linux, macOS and Windows git (GitHub Actions)

The `prove` job in `.github/workflows/ci.yml` runs on every push and publishes its counts as annotations on the run. Results for commit `b5cb0e8`:

| Runner | git | Decisions | `ls` lists compared | Mismatches |
|---|---|---|---|---|
| ubuntu-latest | 2.56.1 | 2,251,292 | 400, 0 different | 0 |
| macos-latest | 2.56.1 | 2,251,134 | 400, 0 different | 0 |
| windows-latest | 2.56.1.windows.2 | 1,671,415 | 400, 0 different (the step fails on any difference) | 0 |

## Real repositories

`python tools/real_repos.py` downloads only the file list and the `.gitignore` files of large open-source projects (blob-less shallow clones), rebuilds each tree with empty files and the real `.gitignore` contents, adds probe files next to every `.gitignore` (derived from its own patterns, so its rules are really exercised), and compares exclusa with `git check-ignore --no-index` on every file and folder. Nothing from those repositories is stored in this project.

| Repository | Commit | .gitignore files | Real files and folders | Plus probes | Ignored by git | Mismatches |
|---|---|---|---|---|---|---|
| git/git | 2b8f67cf0262 | 37 | 5,100 | 2,681 | 765 | 0 |
| python/cpython | d12b43d64556 | 5 | 6,186 | 788 | 312 | 0 |
| nodejs/node | 75791d9e9d48 | 59 | 63,059 | 4,744 | 1,890 | 0 |
| kubernetes/kubernetes | 1218fe6f2048 | 76 | 38,302 | 5,658 | 1,979 | 0 |
| torvalds/linux | 015013480955 | 413 | 103,614 | 24,655 | 7,828 | 0 |
| **Total** | | **590** | **216,261** | **38,526** | **12,774** | **0** |

Symbolic links, submodules and names that differ only in case (which a Windows file system cannot hold side by side) were left out: 137 entries in all, listed per repository by the script.

**Grand total against git: 24,017,304 decisions on four git builds (2.55 Windows; 2.56.1 Linux, macOS and Windows), plus 8,710 file lists, including the real .gitignore files of git, CPython, Node.js, Kubernetes and Linux: 0 mismatches, git never gave up.**

## Speed against git on hostile patterns

`python tools/race_git.py` on the same machine (same answer whenever git finishes):

| Pattern and path | git | exclusa |
|---|---|---|
| `(**/)x16 x`, path 100 folders deep | 1.62 s | 0.031 s |
| `(**/)x20 x`, path 100 folders deep | 22.63 s | 0.017 s |
| `(a/**/)x20 z`, path 60 folders deep | 3.59 s | 0.010 s |
| `(a/**/)x24 z`, path 60 folders deep | 38.36 s | 0.021 s |

## Mutation testing: would the tests notice a broken rule?

`python tools/mutate.py` makes 32 mutants. Each is one small edit to the real source that removes or bends exactly one rule of git's behaviour: the BOM, CR and NUL rules, comment lines, trailing spaces versus tabs, `!`, trailing `/`, anchoring, the 100 MiB limit, ASCII-only case folding, `?` and `*` not crossing `/`, the `**` boundary rule, `**/` matching zero folders, `[^...]`, range ends, `[z-a]`, unknown classes, brackets never matching `/`, the ignorecase bracket quirk, the length pre-check, the parent-folder rule, deepest-file precedence, last-line-wins, `.gitignore` over `info/exclude`, `..` in paths, `ls` with `!`, lint's dead-negation check, and the one-pass `**` matcher. Each mutant runs against a copy of the repository; the working tree is never touched.

| Run | Killed | Survived |
|---|---|---|
| first run | 27 of 32 | 5 |
| after adding the missing tests | **32 of 32** | **0** |

The five survivors of the first run were real gaps, and each led to a new test:

* ASCII-only case folding: the only test used UTF-8 `É`/`é`, whose bytes do not fold under Latin-1 either; now a raw-byte test (`\xC9t` against `\xE9t`, checked with git).
* An unknown `[:class:]` kills the line: the test bracket had no other member; now `f[[:foo:]1]` against `f1`.
* `a/x/../b` means `a/b`: the test pattern matched either way; now an anchored pattern.
* `ls` keeps files a `!` rule brings back: now tested.
* "Ranges include their first character" turned out to be an **equivalent mutant**: git's matcher tests the first character of a range on its own before reading the `-`, so that edit cannot change any answer. It was replaced by an observable mutant (ranges include their last character), which the tests kill.

Writing the raw-byte test then exposed a crash: on Windows, a path that is not valid UTF-8 made Python's own path functions raise. A new fuzz test (`test_hostile.Fuzz`: random byte patterns and paths through `decide`, `explain` and `lint`) found three more places, and all are fixed: such a path now gets an answer, or a clear `exclusa.Error` when it is an absolute path that cannot exist.

## The bug the prover found

One mismatch appeared during the build: `/!b**/**/` against the folder `!bang`. exclusa treated the `**` after the literal prefix `!b` as special; git 2.52 and later treat a `**` that does not follow `/` as an ordinary `*`. The fix (commit `73e5a20`) passes a `boundary` flag from the prefix comparison into the matcher, and `test_must_pass.Anchoring.test_doublestar_after_a_letter_is_an_ordinary_star` keeps it fixed. All runs listed above that report 0 mismatches were made after that fix.

## Reproduce

```bash
python -m unittest                                   # everything committed
python verify.py                                     # the README numbers
python -m exclusa.prove --cases 300                  # tree mode against your git
python -m exclusa.prove --matrix --cases 500         # matrix mode against your git
python -m exclusa.prove --matrix --cases 500 --ignorecase
python tools/check_hostile_expectations.py           # the hand-written expectations against your git
```
