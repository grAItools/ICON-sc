# 0056 — Pin-discipline verification: lock↔constraints consistency + declared-floors testing

**Depends on:** 0055 · **Graduated from:** `development/work/0056-pin-discipline-verification/proposal.md` · **Policies:** `policies/verification-gates.md`, `policies/review-protocol.md`, `policies/repository-layout.md`, `policies/agent-workflow.md`, `policies/document-kinds.md`

## Goal

Make both halves of the version-pinning discipline stated in
`policies/repository-layout.md` §5 — "packages declare lower bounds; `constraints/` pins
exact working sets per environment" — *mechanically verified* rather than asserted:

- **Item A — consistency.** A deterministic checker that every pin in `constraints/*.txt`
  agrees with what `uv.lock` resolves for that file's declared target environments, failing
  the local gate and CI on any unexplained divergence.
- **Item B — floors.** CI coverage that installs the packages with their declared `>=` base
  lower bounds actually honored (`--resolution lowest-direct`). Today **no CI path tests any
  declared floor**.

The unit builds instruments; it decides nothing about versions. Authority direction is
one-way and unchanged: `constraints/*.txt` is the decision record, `uv.lock` conforms to it.
**No pin moves, no change to any existing dependency bound, and no lock version moves.** The
two permitted deltas are the TD-gated dev-group *additions* of In scope 4 and their own
resolution in `uv.lock`.

## In scope

### 1. Item A — `tools/check_pin_consistency.py`

A single stdlib-plus-`packaging` script run from the repo root (the `tools/names_audit.py`
/ `tools/spec_freeze_guard.py` pattern).

**Terminology, fixed here because the exit codes are frozen below.** A **hard finding** is a
detected divergence between a pin and the lock — the thing the checker exists to report
(exit `1`). A **malformed-input error** is an input the checker cannot interpret at all
(exit `2`). Informational notes and secondary-environment warnings never affect the exit
code.

**Inputs.** Three, all declared:

- `constraints/*.txt` by glob — `name==version` lines (the only requirement form these files
  use) plus the comment directives below. A file carrying no `# check-env:` directive is a
  **malformed-input error**, so a future `alps-gh200.txt` cannot silently receive zero
  coverage.
- `uv.lock`, parsed with `tomllib` (`tomli` on Python < 3.11) into
  `{name: [(version, resolution-markers)]}`.
- `development/REGISTRY.md`, for TD-reference resolution only: a `TD-<origin>.<k>` cited by
  an exemption resolves iff §3 holds a row whose first cell is that id. A missing or
  unreadable register, or one with no §3, is a **malformed-input error**.

Package names on **both** sides are PEP 503-normalized before any matching (`netCDF4`,
`myst_parser`, `myst-parser` are one name); an unnormalized spelling must never demote a real
divergence to "absent".

**Environment model.** The marker environment built from a `# check-env:` directive contains
**exactly** the variables that directive declares, plus `python_version` derived from
`python_full_version`. Nothing is inherited from the host. Before evaluating any marker the
checker extracts the variable names that marker references and raises a malformed-input error
if one is absent from the directive's dict — `packaging.markers.Marker.evaluate(environment=…)`
**overlays** its argument onto `default_environment()` and never raises on a missing key, so
handing it a partial environment would silently substitute the gate host's Python version.
The interpreter values are data in the file headers, so work unit 0057's Python-floor
migration edits headers, never checker semantics.

**Evaluation, per pin × per declared environment.**

| Lock state | Verdict |
|---|---|
| One entry, no `resolution-markers` | matches every environment; version must equal the pin |
| Entries with markers, exactly one matching | that version must equal the pin |
| Entries exist, **none** matching the environment | hard finding (exit `1`) |
| Name absent from the lock entirely | informational — "pinned but absent" |
| Marker present but unevaluable | malformed-input error (exit `2`) |

**Reverse check.** Any locked distribution whose normalized name matches a family prefix
declared by a `# check-family:` directive, but which carries no pin of its own, is reported
informationally. The check is evaluated **per constraints file**: one note per (file,
unpinned locked distribution) pair. This is what keeps the `icon4py-standalone-driver`
coverage hole visible instead of structurally invisible.

**Two strictness tiers.** Divergence in a file's **primary** environment (its first
`# check-env:` line — today Python 3.10, the floor, the gate host and the docs build) is a
hard finding. Divergence only in a **secondary** declared environment is a **report-only
warning**: listed in full, exit code unaffected. Rationale: exactly one hard finding exists
today, keeping the gate actionable; work unit 0057 converts every current warning into an
explicit pin decision, and promoting warnings to hard findings is left to that unit.

**Exemptions — explained, adjacent, reviewed.** A divergence is tolerated only by a
`# lock-diverges:` directive on the line immediately above the pin it governs. Pin lines
themselves are never edited, so acceptance criterion 6 and the `review-protocol.md`
version-change tripwire both stay clean. Every exemption carries a rationale **and** a TD
reference; a dangling TD reference is itself a hard finding. The checker prints the exemption
count per file and in total; **shrink-only is a review obligation, not a machine check** —
enforced by that count appearing in gate output and being quoted in every report, with any
increase requiring a TD row in the same PR (the ruff `D`-baseline in `pyproject.toml` is the
same discipline, and is likewise a review convention).

**Failure message.** On any hard finding the checker names the constraints file, the package,
the pin, the locked version(s) and the matched environment, and states the three sanctioned
responses verbatim: regenerate the lock so it satisfies the pin; raise a TD proposing the pin
move; or add an exemption directive with its TD reference. Editing the pin to match the lock
is **not** among them — that is a version change, a trunk decision, and an automatic MAJOR
review finding (`policies/review-protocol.md`).

**Tests** — `packages/icon-sc-core/tests/test_pin_consistency.py`, in the `fast` partition,
following the `test_names.py` precedent (repo tooling exercised from a package test module).
Fixture locks and constraints files cover: agreement; hard divergence; the marker-fork shape
(one pin, several lock entries split on `python_full_version`); a markerless entry matching
every environment; PEP 503 name normalization; an exemption directive (accepted, counted); a
dangling TD reference; an unevaluable marker; an undefined marker variable; entries present
but none matching; a name absent from the lock; a constraints file with no `# check-env:`
directive; and byte-identical output across two runs on an unchanged tree.

### 2. Item B — the `floors` workflow

Base (non-extra) floors only, at the interpreter the workspace `requires-python` floor names
(3.10 today; 3.12 after work unit 0057 — this spec says "the floor", never the number).

```
uv venv --clear --managed-python --python <requires-python floor>
uv pip install --resolution lowest-direct --prerelease=allow \
  -e packages/icon-sc-core -e packages/icon-sc-icon -e packages/icon-sc-bridges \
  -c constraints/cpu-ci.txt \
  "pytest>=8.0" "pytest-mpi>=0.6" "hypothesis>=6.100" "import-linter>=2.1"
```

Each element is load-bearing:

- **`lowest-direct`, not `lowest`** — `lowest` drives transitive dependencies to their
  minimums too, producing ancient uninstallable combinations and false failures.
  `lowest-direct` lowers only the direct dependencies: the honest "are my `>=` claims real?"
  check.
- **`-c constraints/cpu-ci.txt`** holds the pinned set at `==` during the lowering, so the
  gt4py/icon4py pair is not dragged anywhere, while `lowest-direct` drives the *unpinned*
  direct dependencies to their declared floors. `-c` bounds only what is actually installed:
  this job installs no extras and no dev group, so it exercises the three pins its own
  closure pulls in (today `gt4py`, `icon4py-common`, `icon4py-atmosphere-microphysics`) and
  leaves the other `cpu-ci.txt` pins untouched — stated so the report does not claim
  coverage the job does not have.
- **Tooling floors explicit on the command line** — under `lowest-direct` an unbounded
  command-line requirement resolves to the lowest version ever published; requesting the
  dev-group floors puts those floors under test too.
- **`--managed-python`** per the issue-8 fix; **`--prerelease=allow`** mirrors the workspace
  setting (gt4py → `dace>=2.0.0a3`).
- **The floors are coherent only at the Python floor.** `numpy==1.23.3` ships no cp312
  wheels, so a second interpreter leg would fail on wheel availability rather than on any
  compatibility claim.

**A new workflow file, `.github/workflows/floors.yml`** — *not* a job added to `test-cpu.yml`.
GitHub Actions `on:` is workflow-scoped: a `schedule:` added to `test-cpu.yml` would run its
four existing jobs daily, and `on.pull_request.paths` cannot select a single job. Housing the
floors work in its own workflow keeps In scope 3's "existing jobs untouched" literally true.

| Leg | Runs | Blocking |
|---|---|---|
| every pull request | install at floors; echo resolved versions; `import icon4py.model.common` and all three `icon_sc` packages; `pytest packages -m "not gpu and not mpi and not slow and not data"` | yes |
| pull request touching `pyproject.toml`, `packages/*/pyproject.toml`, `constraints/*.txt`, or `uv.lock` | the install/echo/import steps followed by the full `pytest packages -m "not gpu and not mpi"` **in place of** the reduced expression — never both, since the reduced marker is a strict subset (the double-run work unit 0052 exists to have removed) | yes |
| daily `schedule:` cron on `main`, plus `workflow_dispatch` | the full `pytest packages -m "not gpu and not mpi"` | n/a — a scheduled run is never a required check; failure opens or updates a GitHub issue carrying the resolved-version table and the failing output |

The path condition is computed **inside** the job from the PR diff (a `git diff --name-only`
step setting an output), not by `on.pull_request.paths`. The root `pyproject.toml` is in the
filter because the floors job's interpreter is its `requires-python` floor and its tooling
floors are its dev-group bounds — work unit 0057's central change would otherwise land
without the full-suite leg. The cron leg exists because transitive dependencies still resolve
to newest, so upstream drift can break the floors with no diff anywhere; the PR legs exist
because a scheduled run only ever tests `main`.

**A floors failure is a finding, not a fix target.** If a declared floor proves phantom —
unsatisfiable, or satisfiable but broken at runtime — the work unit reports it verbatim and
raises a TD per floor (fix compatibility, or bump the floor, the latter being a change to the
package's published compatibility claim). It never silently bumps a floor to make the job
green.

**Extras' floors are a recorded limitation, not a closed gap.** The job installs no extras,
so `jax`, `mpi4jax`, `mpi4py`, `ghex`, `cupy-cuda12x`, the `native` build stack and the
gridgen/datatest sets stay untested; the limitation is stated where the claim is made.

### 3. Wiring and documentation (same PR)

- `tools/run_gate.py` — Item A joins the cheap fail-fast battery beside ruff/mypy/lint-imports
  (sub-second, no test dependencies).
- `.github/workflows/lint.yml` — one step, `uv run python tools/check_pin_consistency.py`; the
  checker needs only the locked environment.
- `policies/verification-gates.md` — the checker command added to the battery listing and the
  baseline table; the floors workflow documented as CI-side coverage. Per that file's
  keep-current rule, the `fast` passed count and the `ruff format` file count are updated in
  the same commit.
- The existing `locked`, `constraints`, `examples-smoke` and `core-standalone` jobs in
  `test-cpu.yml`, and every other existing workflow, are untouched.

### 4. Dependency declarations (lower bounds only, TD-gated)

`packaging>=24` and `tomli>=2.0; python_version < '3.11'` are added to the `dev` group as
**lower bounds** — the checker must not depend by accident on transitives it happens to get
today (verified 2026-07-26: the lock carries `packaging` 26.2 markerless and `tomli` 2.4.1
reachable only through `python_full_version < '3.11'` edges plus `coverage[toml]`'s
`<= '3.11'`, i.e. absent from a 3.12 dev sync). Both already resolve above the proposed
floors, so no locked version moves. This is a dev-dependency addition in the TD-27.2 class:
raised as a `TD-PENDING:` row, never slipped in. No `constraints/` pin is created for either.

### 5. Constraints-file directives (comment lines only)

- `constraints/cpu-ci.txt` gains two `# check-env:` lines — Python 3.10 primary, 3.12
  secondary, the two legs its CI matrix actually tests — and one `# check-family: icon4py-`
  line.
- `constraints/gpu-cuda12.txt` gains one `# check-env:` line, one `# check-family: icon4py-`
  line, and the cupy `# lock-diverges:` exemption.
- No `name==version` line is added, removed, or modified in either file.

### 6. Trunk decisions raised, not resolved

Each as a `TD-PENDING:` line in the report with a `REGISTRY.md` §3 row in the same PR:

- **The cupy divergence** — `gpu-cuda12.txt` pins `cupy-cuda12x==13.6.0` ("14.x untested
  against this pair"); `uv.lock` resolves 14.1.1 in a single markerless entry, so any
  lock-driven GPU install gets the explicitly-untested major. Options: constrain the lock to
  13.6.0; bump the pin after work unit 0020 (gpu-validation) proves 14.x; or ratify a standing
  exemption while GPU installs remain `-c`-only. This unit ships the exemption directive so
  the gate is green and the divergence registered; the verdict is the trunk's.
- **`icon4py-standalone-driver==0.2.0` proposed for `cpu-ci.txt`** — the one locked icon4py
  distribution the pins do not govern (pulled by the `datatest` extra). A new member of the
  pinned set, not a bump. Until decided, the hole stays named in the inventory rather than
  silently closed.
- **The `packaging` / `tomli` dev-group additions** (In scope 4).
- **The floors commitment** — adopting Item B commits the project to *supporting* the declared
  floors, not merely declaring them (decision point D1).
- **One row per phantom floor** the job discovers, if any.

## Out of scope

- **Resolving** any divergence — cupy, or the ≥3.11 forks. Every resolution is a version move,
  i.e. a trunk decision; this unit builds the instruments, not the verdicts.
- **Retiring `constraints/`** in favour of `uv.lock` as single source — evaluated and rejected
  in the proposal's Alternatives on four grounds (the lock's GPU resolution is not the tested
  set; a locked Python matrix changes coverage rather than preserving it; the relocated
  governance boundary has no tripwire; the fresh-resolution surface narrows). Re-proposable
  once Item A has held the two artifacts verifiably equal for several units.
- **Promoting secondary-environment warnings to hard findings** — the ≥3.11 lock story is
  decided wholesale by work unit 0057.
- **The Python-floor migration itself** (work unit 0057, sequenced after this unit). Folding it
  in would break this unit's zero-version-moves criterion and un-sequence the audit.
- Adopting `[tool.uv] constraint-dependencies` as a second enforcement layer.
- A committed `uv pip compile --resolution lowest-direct` floors-lock — named as the D2
  escalation path if the on-the-fly job proves flaky, not built here.
- Floors of the optional extras; per-interpreter floors.
- A general upstream-drift job or the layout-§5 `tools/constraints_update.py` concept beyond
  the floors cron (the daily cron, added at graduation on owner direction, is the one
  sanctioned exception to the proposal's blanket exclusion of scheduled jobs; recorded as such
  in the report).
- Correcting `tools/README.md`, which documents `plan_inspect`, `grid_partition` and
  `constraints_update.py` as if they existed — noted as a follow-up, not fixed here.
- Any change to what the existing `locked` / `constraints` CI jobs install; any GPU workflow
  change (still a skeleton pending work unit 0020).

## Frozen interfaces

Three surfaces are frozen because the constraints files, `tools/run_gate.py` and CI all
depend on them:

| Surface | Frozen form |
|---|---|
| Environment directive | `# check-env: <var>=<value> [<var>=<value> …]` — one environment per line, repeatable, governing the file it appears in; the **first** such line is that file's primary environment. Every marker variable used in evaluation must be declared by the directive or derived from it (`python_version` from `python_full_version`). |
| Family directive | `# check-family: <normalized-prefix>` — repeatable, governing the file it appears in; drives the reverse check, evaluated per constraints file. |
| Exemption directive | `# lock-diverges: <rationale> — TD-<origin>.<k>` — a standalone comment on the line immediately above the pin it governs; rationale and TD reference both mandatory. |
| Invocation | `python tools/check_pin_consistency.py`, run from the repo root, no required arguments. |
| Exit codes | `0` — no hard findings (warnings and informational notes may be present); `1` — one or more hard findings; `2` — malformed input, as enumerated in In scope 1. |

**Not frozen** (free to change without a spec amendment): module and function layout, output
wording and formatting, any optional flags, and the text of informational and warning lines.

**Unchanged elsewhere:** no importable `icon_sc.*` API is added or altered; no package
metadata bound, no `constraints/` pin value, no `uv.lock` version, and no pytest marker
changes. Import-linter contracts stay `2 kept, 0 broken`.

## Acceptance criteria

1. **The checker catches what it exists to catch.** With a fixture lock diverging from a
   fixture constraints file it exits `1`, naming file, package, pin, locked version(s) and the
   matched environment; with that divergence exempted by a directive citing a resolvable TD it
   exits `0` and reports the exemption count; with the TD reference dangling it exits `1`.
   All as pytest cases, not manual demonstration.

2. **Marker fidelity.** The fork shape (one pin, several lock entries split on
   `python_full_version`) selects the correct entry per declared environment; a markerless
   entry matches every environment; PEP 503-distinct spellings of one name match; "entries
   exist but none match" exits `1`; an unevaluable marker, an undefined marker variable, and a
   constraints file with no `# check-env:` directive each exit `2`. All as tests.

3. **The current tree passes Item A**, with the inventory **re-verified against `uv.lock` at
   implementation time** rather than inherited from this spec; the report states what was
   actually found and any deviation from the expected shape. Expected shape (independently
   verified 2026-07-26; `uv.lock` unchanged since `589020c`): exit `0` after exactly **one**
   exemption — `cupy-cuda12x`, whose single markerless lock entry makes it a hard finding in
   every declared GPU environment; informational — `icon4py-atmosphere-advection` and
   `icon4py-atmosphere-muphys` pinned-but-absent in both constraints files, and
   `icon4py-standalone-driver` 0.2.0 locked-but-unpinned in both; secondary warnings —
   `jax` 0.6.2→0.10.2, `sphinx` 8.1.3→9.1.0, `myst-parser` 4.0.1→5.1.0, `docutils`
   0.21.2→0.22.4 on the 3.12 leg. Deterministic: two consecutive runs on an unchanged tree
   produce byte-identical output (asserted in a test). Runtime is recorded in the report, not
   gated.

4. **The floors workflow demonstrably installs the floors.** Its every-PR leg runs green on
   this unit's own PR with the resolved versions echoed in the log and equal to the **lowest
   release satisfying** each declared bound — `numpy` 1.23.3, `xarray` 2024.1.0, `pint` 0.23,
   `cftime` 1.6.0, `netcdf4` 1.6.0, `array-api-compat` 1.4, `cffi` 1.16.0, and the two base
   icon4py floors `icon4py-common` / `icon4py-atmosphere-microphysics` 0.2.0 — **or** its
   failures are reported verbatim with a `TD-PENDING:` per phantom floor; either outcome
   satisfies this criterion, a silent floor bump satisfies nothing. The report records the
   exact resolved strings. The scheduled leg is verified by inspection of `floors.yml` (a
   `schedule:` trigger plus an `if: failure()` step creating or updating an issue) and one
   `workflow_dispatch` dry run quoted in the report; making the PR legs *required* checks is a
   repo-settings follow-up, not a diff-verifiable criterion.

5. **Wired and documented in the same PR:** `tools/run_gate.py` runs the checker in the
   fail-fast battery; `lint.yml` runs it; `.github/workflows/floors.yml` carries the three
   legs; `policies/verification-gates.md` lists the command and updates the baseline table
   (`fast` passed count and `ruff format` file count move; the `mypy` 50-source-file line does
   not — this unit adds no `icon_sc.*` module).

6. **Nothing else moved.**
   `git diff main -- constraints/ | grep -E '^[+-][^+-]' | grep -vE '^[+-]\s*#'` returns
   empty — every constraints-file change is a comment line, no requirement line added,
   removed or modified. No `[project]` or extras bound changes in any
   `packages/*/pyproject.toml`; the root `pyproject.toml` diff is confined to the two added
   `[dependency-groups] dev` entries, with `requires-python`, `[tool.uv]` and the ruff
   `ignore` baseline byte-unchanged. `uv.lock` differs from `main` only by the resolution of
   those two additions, no other package's version moved; `uv sync --locked` resolves;
   `lint-imports` reports `2 kept, 0 broken`.

7. **Full gate battery green** (`uv run python tools/run_gate.py`) against the
   `policies/verification-gates.md` baselines — `slow` 31, `data, not slow` 43,
   `data and slow` 76 passed / 1 skipped unchanged; `fast` grows from its then-current
   baseline by exactly the new checker tests; `mypy` `Success: no issues found in 50 source
   files`; ruff clean.

8. **Register and lifecycle.** Every `TD-PENDING:` line raised has a `REGISTRY.md` §3 row in
   the same PR under `### Decisions from work unit 0056 (pin-discipline verification)`; §1
   row 0056 records the kinds delivered and its status.

9. **Report** at `development/work/0056-pin-discipline-verification/report.md` per the
   `policies/document-kinds.md` template, carrying the re-verified inventory, dated gate
   lines, the floors workflow's resolved-version table, the exemption count, and every
   deviation.

## Open decisions (owner to confirm at acceptance; recommended defaults in **bold**)

- **D1 — floors commitment.** Adopting Item B commits the project to supporting the declared
  floors. Alternative: declare them advisory, drop Item B, and say so in a comment beside each
  bound. **Recommendation: adopt** — an unverified floor is a promise the project cannot
  knowingly keep.
- **D2 — floors variant.** **On-the-fly `lowest-direct`** (no fourth version artifact),
  confirmed at graduation, with a committed floors-lock named as the escalation path if the
  job proves flaky.
- **D3 — the cupy divergence.** Forced by Item A on day one; the three options are listed in
  In scope 6. This unit registers and exempts it; the trunk decides.
- **D4 — the spec-freeze-guard frontier. Resolved at graduation, in this spec's own PR.**
  `tools/spec_freeze_guard.py` denied the creation of this file: its frontier was
  `max(unit folder ids, next-free − 1)`, and unit 0057's *proposal* folder already exists, so
  `0056 < 57` read as a retired id. Since proposals are allocated ahead of the specs that
  graduate from them, this froze exactly the specs the workflow is meant to be writing. Fixed
  by making the REGISTRY row authoritative wherever it exists — writable iff the status is
  `pending` / `proposed` / `accepted-roadmap`, the frontier surviving only as the fallback for
  ids the register never mentions — with tests in
  `packages/icon-sc-core/tests/test_spec_freeze_guard.py`. Recorded as a TD, since it widens
  what the guard permits.
- **D5 — branch naming. Resolved: the policy form** `work/0056-pin-discipline-verification`
  (`policies/agent-workflow.md`), in preference to the AO session namespace that work unit
  0055 used.
