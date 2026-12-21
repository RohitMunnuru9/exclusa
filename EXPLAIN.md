# How exclusa works, in plain words

This walks through every part of the code, in the order a decision flows through it.

## 1. Reading a `.gitignore` file (`exclusa/_patterns.py`, `parse`)

A `.gitignore` is read as raw bytes, the way git reads it:

1. If the file starts with a UTF-8 byte-order mark (the three bytes `EF BB BF`), skip it. A second one later in the file is kept as part of a pattern.
2. Split into lines at `\n` only. If a line ends in `\r` (Windows line endings), drop that one `\r`. A `\r` on its own is not a line break, so a file with only `\r` endings is one long line.
3. Skip empty lines and lines whose **first** byte is `#`. An indented `#` is a pattern.
4. Cut the line at a NUL byte (git works with C strings, which end at NUL).
5. Remove trailing spaces, unless the last one is escaped as `\ `. Tabs are not removed.

Then each line becomes a `Pattern` (`make_pattern`):

* starts with `!` → a *negative* rule (it un-ignores);
* ends with `/` → it applies to *folders only*; the `/` is removed;
* contains no `/` → it matches the *name* at any depth (`*.log` matches `a/b/x.log`); otherwise it matches the *path* relative to the folder holding the `.gitignore`;
* `literal_len` is how many leading bytes contain no wildcard (used for a fast first comparison, like git).

Files of 100 MiB or more are skipped with a warning, and a `.gitignore` that is a symbolic link is not followed: both as in git.

## 2. Matching one pattern (`exclusa/_wildmatch.py`)

`wildmatch(pattern, text)` answers "does this text match this glob?" with git's exact rules:

* `?` matches one byte (not one character), but not `/` in a path;
* `*` matches any bytes but not `/`; `**` between slashes matches any number of folders;
* `[abc]`, `[!a]`, `[^a]`, ranges like `[a-z]`, classes like `[[:digit:]]`;
* `\x` matches `x` literally.

The function `_dowild` is a line-by-line translation of git's `dowild()` in `wildmatch.c`, including its odd corners (`[z-a]` matches `z`; an unknown `[:class:]` makes the pattern fail; with case folding on, upper-case letters inside a bracket never match).

**How it avoids repeated backtracking.** Git's `dowild()` tries possibilities recursively and backtracks. For some patterns with many stars it re-tries the same sub-problem millions of times. The sub-problem is fully described by two numbers: where we are in the pattern and where we are in the text. So we store the answer for each pair the first time we compute it (`memo`), and the loop that follows a star remembers every text position it visited (`star_loop`). Each pair is then solved at most once.

Three shortcuts skip work without changing any answer:

* `_minimum_needs`: if the text is shorter than the bytes the pattern must consume, or has fewer `/` than it must contain, it cannot match.
* `_collapse_doublestar_runs`: `**/**/` means the same as `**/`, so long runs are shortened.
* The `boundary` flag: `**` is special only right after a `/` or at the very start of the whole pattern. When the engine has already compared a literal prefix like `foo` in `foo**/bar`, the rest `**/bar` starts right after `o`, so its `**` is an ordinary star. (Git changed to this in version 2.52. Our git differential caught it.)

## 3. Deciding a path (`exclusa/_engine.py`, `Exclusa.decide`)

For `a/b/c.txt`, git walks down the parent folders:

1. Load the root `.gitignore`.
2. Check the folder `a` against all rules loaded so far. If the last matching rule is a normal rule, `a` is excluded **and everything inside it is too**: git never reads `a/.gitignore` or looks inside, so a `!` rule cannot bring anything back. This is the famous "parent folder" rule; `Decision.via_parent` records it and `Decision.shadowed` lists the `!` rules that had no effect.
3. Otherwise load `a/.gitignore`, and check `a/b` the same way.
4. Finally check `a/b/c.txt` itself.

At each check, rule files are searched deepest first (`a/b/.gitignore`, then `a/.gitignore`, then the root), then `.git/info/exclude`, then `core.excludesFile`. Inside one file, the **last** matching line wins. A matching `!` line means "not ignored".

Paths are cleaned first (`normalize`): `./a`, `a//b` and `a/x/../b` become `a/b`; `\` becomes `/` on Windows; a path outside the root is an `exclusa.Error`.

For patterns with many `**` segments, checking every parent folder separately would repeat a large match each time. `prefix_matches` (in `_patterns.py`) instead walks the path once, segment by segment, and returns every parent folder the pattern matches. `tests/test_selfcheck.py` checks that this gives the same answers as running the faithful matcher on each parent folder.

`walk()` lists the files git would keep: it never enters an ignored folder, never follows symbolic links, and skips `.git`.

## 4. lint (`exclusa/_lint.py`)

`lint` warns only about behaviour git really has:

* a `!` rule whose folder is excluded (the parent folder rule makes it dead);
* lines that can never match: unclosed `[`, unknown `[:class:]`, `//`, `./`, `../`;
* a UTF-16 file (git reads nothing useful from it), CR-only line endings;
* trailing spaces (git removes them), trailing tabs (git keeps them), indented `#`;
* with `core.ignorecase=true`, upper-case letters inside `[...]` (git never matches them).

## 5. The command line (`exclusa/cli.py`)

`check`, `ls`, `explain`, `lint` and `try`. Errors print one line to stderr and exit with 128, like git; Ctrl-C exits with 130; a broken pipe (`| head`) exits quietly; output that the console cannot encode is escaped instead of crashing.

`try` writes the pattern to a temporary repository, asks exclusa and Git about a hypothetical path, and leaves the user-named path untouched.

## 6. The proof against git (`exclusa/prove.py`)

* `run` (default): builds random trees with nested `.gitignore` files full of tricky patterns, asks `git check-ignore --no-index -z --stdin`, and compares every path.
* `run_matrix` (`--matrix`): one fixed tree whose size depends on platform filename support, thousands of random root `.gitignore` files. Much faster, so it can check millions of decisions. `--record` saves git's answers, which is how `tests/data/differential_*.json` was made.

How git is asked: never with `-v` (it crashes on deep paths), never with a trailing `/` (git then treats files as folders), with global configuration switched off, `core.ignorecase` set explicitly, and a timeout on each comparison.

## 7. The tests (`tests/`)

* `test_must_pass.py`: the cases most implementations get wrong.
* `test_hostile.py`: empty, malformed, huge and ambiguous input, API and command-line misuse.
* `test_templates.py`: all 314 official GitHub templates against git's recorded answers.
* `test_differential.py`: 667,200 recorded git decisions, plus a live run against your git.
* `test_selfcheck.py`: the one-pass folder matcher against the faithful one.
* `test_lint.py`: every lint warning, including the 18 dead `!` rules in GitHub's Prestashop template.

* `test_boundaries.py` and `test_contract.py` exercise failure paths, linked folders, classes and CLI behavior.
* `test_preview.py` checks example edits and runs the archive in an isolated interpreter.

## 8. Browser and build

### Repair, comparison and replay

`exclusa/lab.py` takes a root file, a list of hypothetical paths and either a second file or one Boolean goal per path. True means ignored. It evaluates candidate edits with the same engine as Trace. Conflicting targets fail explicitly. For repairs, all surviving alternatives face a common set of probes so one candidate cannot win just by testing fewer paths.

The generator expands star segments, tries short literal names, swaps case and prefixes a folder to challenge anchoring. Probes below an input identified as a file are excluded. The search is finite. A single difference disproves equivalence, but no finite sample can establish general equivalence. The displayed witness is the first changed path sorted by UTF-8 length and then name.

On each Pages build, `tools/build.py` replays the five repair and five comparison examples with Git. Only an exact match to a recorded analysis gets its Git badge. For custom reports, `python -m exclusa replay exclusa-report.json` recomputes the core fields and checks the two columns with independent Git queries. It checks the result, not the identity of the person who generated the file.

The path trace groups files around the selected folder. If an ancestor blocks a query, that ancestor becomes the focus. Dotted paths represent files below a blocked parent. Solid lines show direct decisions. The replay describes the selected result in three steps. It visualizes the decision and its evidence, not the internal timing of Git. Example rows appear from the build record while Python starts, then the worker recomputes them. Custom inputs require the worker.

The browser assets include original vector artwork and two self-hosted fonts from Fontsource. See [Space Grotesk](web/grotesk-LICENSE.txt) and [IBM Plex Mono](web/plex-LICENSE.txt) for the font licenses.

`python tools/build.py` writes a zipapp with fixed timestamps and platform metadata. The same package runs on the command line and inside a Pyodide worker. `python tools/build.py --web` adds the web interface, downloads the pinned runtime, checks the package digest and records Git answers for both states of each bundled example. A disagreement fails the build. Serve the result locally with `python -m http.server 8000 --bind 127.0.0.1 --directory dist`.

`preview.py` supplies a virtual root file and overrides parent discovery. Each input is a relative path. Folder hints come from trailing slashes. The worker passes the data through JSON into a fixed Python function. JavaScript renders text nodes and shows Git evidence only for matching stored inputs. A time limit lets the user restart the worker after an expensive query. Browser automation is separate from the standard-library tests and uses Playwright with Chromium or Edge.
