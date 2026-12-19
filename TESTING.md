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

**Grand total against git: 23,762,517 decisions on four git builds (2.55 Windows; 2.56.1 Linux, macOS and Windows), plus 8,710 file lists, 0 mismatches, git never gave up.**

## Speed against git on hostile patterns

`python tools/race_git.py` on the same machine (same answer whenever git finishes):

| Pattern and path | git | exclusa |
|---|---|---|
| `(**/)x16 x`, path 100 folders deep | 1.62 s | 0.031 s |
| `(**/)x20 x`, path 100 folders deep | 22.63 s | 0.017 s |
| `(a/**/)x20 z`, path 60 folders deep | 3.59 s | 0.010 s |
| `(a/**/)x24 z`, path 60 folders deep | 38.36 s | 0.021 s |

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
