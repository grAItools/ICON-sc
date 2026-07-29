# Work unit 0056 — Pin-discipline verification: lock↔constraints consistency + declared-floors testing

**Branch:** `work/0056-pin-discipline-verification` (from `main`; verify `git branch --show-current` before every commit). One commit per Item below (6 commits + report), one PR. **Deliverable:** `tools/check_pin_consistency.py` + its tests, `.github/workflows/floors.yml`, the wiring, and `development/work/0056-pin-discipline-verification/report.md`.

Frozen at assignment. Authority: `docs/architecture/icon-sc_architecture.md` > `development/work/0056-pin-discipline-verification/spec.md` > this plan. The spec owns the semantics (the three directives, the exit-code contract, the strictness tiers, the acceptance criteria) and is the single source of truth for them; this plan does not restate them, it sequences the work and pins the mechanics that were verified against the installed toolchain. **This unit moves no pin, no existing dependency bound, and no locked version**; the only permitted lock delta is the resolution of the two dev-group additions in Item A.

The mechanics below were verified 2026-07-26 against `uv 0.11.6`, `packaging 26.2`, `gh 2.94.0` and `uv.lock` at `de27c84` (`version = 1`, `revision = 3`). Where a claim was **not** verified it says so — re-derive it, do not trust it.

## Hard rules (restated; full list in `development/work/README.md`)

- `git branch --show-current` = `work/0056-pin-discipline-verification` before every commit; never commit to `main`; `Co-Authored-By:` trailer on every commit.
- **No pin changes.** No `name==version` line in `constraints/*.txt` is added, removed, or modified; no locked version moves. Item A adds two *lower-bound dev declarations* (`packaging`, `tomli`), which `development/work/README.md` permits **only because this plan says so** — and each carries a TD row. If `uv lock` moves any version other than resolving those two: **STOP**, mark blocked, do not "fix and continue".
- **No tolerance changes, no reduction-order changes, no `pytest.mark` edits on any existing test.** Never add `-x`, `-k`, or `--ignore` to a gate command.
- No data in git. Caches (`~/.cache/icon-sc/gt4py`, `~/.cache/icon-sc/icon4py-testdata`, `~/.cache/icon-sc/l4_reference`) are read-only context — never regenerated.
- No `icon_sc.*` source change; import-linter contracts stay `2 kept, 0 broken`; `mypy --strict -p icon_sc.core` stays at `50 source files`.
- Do not edit `docs/architecture/*`, any other work unit's `spec.md`/`plan.md`, or any merged `report.md`.
- Every external source consulted beyond those this plan already records goes into `development/references/lock.toml` **at the moment of consultation**, per `policies/reference-mining.md`.
- Each Item has an exact scope. Do not refactor beyond it. If an Item turns out to require more than described: **STOP on that Item, mark it "blocked — needs trunk decision" in the report, and continue with the others.**

## Registration (Item F's commit)

`development/REGISTRY.md` §1 row 0056 already reads `proposal + spec + plan | pending`; flip kinds to `proposal + spec + plan + report` and status to `executed` at merge. `TD-56.1` (the spec-freeze-guard change) is **already recorded** — do not re-add it. Add these rows under the existing `### Decisions from work unit 0056 (pin-discipline verification)` heading, each mirrored by a `TD-PENDING:` line in the report (spec acceptance 8):

| New row | Subject |
|---|---|
| TD-56.2 | The cupy divergence (pin 13.6.0 vs locked 14.1.1) — three options per spec In scope 6 |
| TD-56.3 | `icon4py-standalone-driver==0.2.0` proposed for `cpu-ci.txt` |
| TD-56.4 | The `packaging>=24` / `tomli>=2.0; python_version < '3.11'` dev-group additions |
| TD-56.5 | The floors commitment (spec D1) — the project supports the declared floors, not merely declares them |
| TD-56.6+ | One row per phantom floor Item E discovers, if any |

---

## Item A — declare the checker's two dependencies

**Problem** (spec In scope 4): the checker needs `packaging` (marker evaluation) and, on Python < 3.11, `tomli` (TOML parsing). Both are in the lock today only as transitives — `packaging` 26.2 markerless, `tomli` 2.4.1 reachable only through `python_full_version < '3.11'` edges plus `coverage[toml]`'s `<= '3.11'`, i.e. **absent from a 3.12 dev sync**. A tool must not depend on a transitive it happens to get.

**Change**: in the root `pyproject.toml`, `[dependency-groups] dev`, add exactly two entries, alphabetically placed among the existing ones:

```
  "packaging>=24",
  "tomli>=2.0; python_version < '3.11'",
```

Then `uv lock` and inspect the diff. Both floors are already satisfied by the current resolution, so **no version may move**. Do NOT touch `requires-python`, `[tool.uv]`, the ruff `ignore` baseline, or anything else in that file.

**Verify**:
```
uv lock
git diff --stat uv.lock pyproject.toml     # pyproject: +2 lines; uv.lock: metadata edges only
git diff uv.lock | grep -E '^[+-]version = ' | sort -u   # MUST be empty — no version moved
uv sync --locked                                          # resolves
uv run python -c "import packaging, packaging.markers; print(packaging.__version__)"   # 26.2 today
```
If `git diff uv.lock | grep '^[+-]version = '` is non-empty: **STOP**, mark blocked — a moved version is a trunk decision, not a fix.

---

## Item B — `tools/check_pin_consistency.py`

**Problem** (spec In scope 1): `constraints/*.txt` and `uv.lock` both name versions and nothing compares them; the divergences already in `main` entered silently.

**Change**: create `tools/check_pin_consistency.py`, a stdlib+`packaging` script in the style of `tools/names_audit.py` / `tools/spec_freeze_guard.py` — module docstring explaining the authority direction, Google-style docstrings on public functions, `from __future__ import annotations`, no `icon_sc.*` import. CLI: no required arguments, plus an **optional** `--root PATH` (default: the repo root derived from `__file__`) so the tests can point it at a temp tree. `--root` is not part of the frozen surface.

Five mechanics are load-bearing and were verified; implement them exactly.

**B1 — the evaluation environment must be total.** `packaging.markers.Marker.evaluate(environment=…)` **overlays** its argument onto `default_environment()` and never raises on a missing key (`packaging/markers.py:457-479`). Proven leakage: evaluating `python_full_version >= '3.14' and platform_machine == 'ARM64' and sys_platform == 'win32'` with a dict omitting `platform_machine` returns `False` on an x86_64 host — no error, wrong answer. So build the dict as:

1. every one of the 11 `default_environment()` keys seeded to the sentinel `""` — `implementation_name`, `implementation_version`, `os_name`, `platform_machine`, `platform_release`, `platform_system`, `platform_version`, `python_full_version`, `platform_python_implementation`, `python_version`, `sys_platform`;
2. overlaid with the variables the `# check-env:` directive declares;
3. plus `python_version` derived from `python_full_version` via `packaging.version.Version(full).release[:2]` joined with `.` — wrap `InvalidVersion` into a malformed-directive error (exit `2`), which also catches a typo'd `3.1O.0`.

The sentinel can never be read by accident because B2 rejects any marker referencing an undeclared variable *before* evaluation.

**B2 — extract a marker's variables without a public API.** `packaging` exposes none (`Marker`'s only public attribute is `evaluate`), and detecting undeclared variables by catching an exception **does not work** (B1). Walking `Marker._markers` needs two private surfaces. Use the string form, which is public and normalized (`os.name` → `os_name`, values re-emitted double-quoted) — verified equivalent to the private walk on all 40 distinct marker strings in this lock, 0 disagreements:

```python
_VAR_ALT = (
    "python_version|python_full_version|os[._]name|sys[._]platform"
    "|platform_(?:release|system)|platform[._](?:version|machine|python_implementation)"
    "|python_implementation|implementation_(?:name|version)|extras?|dependency_groups"
)
_VAR_RE = re.compile(rf"\b({_VAR_ALT})\b")


def marker_variables(marker: markers.Marker) -> set[str]:
    """Return the environment variable names a marker references."""
    stripped = re.sub(r"""(['"])(?:\\.|(?!\1).)*\1""", "''", str(marker))
    return {v.replace(".", "_") for v in _VAR_RE.findall(stripped)}
```

Assert the extracted set is a subset of the 11 known keys and hard-error (exit `2`) otherwise, so a future grammar variable — or an `extra` / `extras` / `dependency_groups` appearing in a `resolution-markers` list, where it has no business being — surfaces as a checker failure rather than a wrong verdict.

**B3 — lock parsing.** `tomllib` (`tomli` on < 3.11). `[[package]]` entries carry `name`, `version`, and optionally `resolution-markers: list[str]`. In this lock 43 of 231 entries carry markers and **every per-package marker string appears verbatim in the top-level `resolution-markers` list** (18 strings, `uv.lock:4-22`), so parse those 18 once and cache `Marker` objects keyed by the raw string — do not normalize the keys. Marker evaluation is one-hot per environment (verified for 3.10/linux/x86_64, 3.12/linux/x86_64, 3.14/win32/ARM64), so exactly one entry matches; if zero or more than one matches, that is a hard finding naming every candidate. PEP 503-normalize names on **both** sides with `packaging.utils.canonicalize_name` before matching.

**B4 — the three directives** (frozen; spec Frozen interfaces). Parse from comment lines: `# check-env: <var>=<value> …` (repeatable; first = primary environment), `# check-family: <normalized-prefix>` (repeatable), `# lock-diverges: <rationale> — TD-<origin>.<k>` (standalone, governs the pin on the **next** line). A constraints file with no `# check-env:` is exit `2`. Requirement lines are `name==version` only; anything else in a constraints file that is not a comment or blank is exit `2`.

**B5 — TD resolution.** Read `development/REGISTRY.md`; a `TD-<origin>.<k>` resolves iff a §3 table row's first cell is that id. A missing/unreadable register, or one with no §3, is exit `2`. A `# lock-diverges:` citing an unresolvable id is a hard **finding** (exit `1`), not a malformed input — the directive is well-formed, its claim is false.

Exit codes, per the frozen contract: `0` clean (warnings and informational notes allowed), `1` one or more hard findings, `2` malformed input. Divergence in a file's **primary** environment is a hard finding; divergence only in a secondary declared environment is a warning printed in full that does not affect the exit code. Output must be byte-identical across two runs on an unchanged tree (sort every collection before printing; never print a timestamp, a path outside the repo, or a set/dict iteration order).

Create `packages/icon-sc-core/tests/test_pin_consistency.py` alongside, following `test_spec_freeze_guard.py`: build throwaway constraints/lock/REGISTRY files under `tmp_path` and invoke the script as a subprocess with `--root`. Write each test **before** the code path it covers and watch it fail first. Required cases, one per spec acceptance 1–2:

| Test | Asserts |
|---|---|
| agreement | exit `0`, no findings |
| hard divergence | exit `1`; message names file, package, pin, locked version(s), matched environment |
| divergence + valid exemption | exit `0`; exemption counted in the printed total |
| exemption citing an absent TD | exit `1` |
| marker fork, two environments | the 3.10 and 3.12 declarations each select their own entry |
| markerless entry | matches every declared environment |
| PEP 503 normalization | `netCDF4` pin vs `netcdf4` lock entry match |
| entries exist, none match | exit `1` |
| name absent from lock | exit `0`, informational "pinned but absent" |
| unevaluable marker | exit `2` |
| undeclared marker variable | exit `2` (the B1 leakage case: a marker referencing `platform_machine` the directive omits) |
| no `# check-env:` header | exit `2` |
| `# check-family:` reverse check | one informational note per (file, unpinned locked dist) pair |
| determinism | two runs, byte-identical stdout |

**Verify**:
```
uv run pytest packages/icon-sc-core/tests/test_pin_consistency.py -q     # all pass
uv run ruff check tools/check_pin_consistency.py packages/icon-sc-core/tests/test_pin_consistency.py
uv run ruff format --check .
```

---

## Item C — the constraints-file directives

**Problem** (spec In scope 5): the checker's environments and family prefixes are data in the files it checks, and today's one real divergence needs its exemption.

**Change**: comment lines only — **no `name==version` line is touched in either file.**

`constraints/cpu-ci.txt`, in the header block: the primary environment first, then the secondary, then the family prefix. The declared variables are the ones this lock's markers actually reference; the checker errors loudly if a future lock references more.

```
# check-env: python_full_version=3.10.0 sys_platform=linux platform_machine=x86_64 implementation_name=cpython platform_python_implementation=CPython
# check-env: python_full_version=3.12.0 sys_platform=linux platform_machine=x86_64 implementation_name=cpython platform_python_implementation=CPython
# check-family: icon4py-
```

`constraints/gpu-cuda12.txt`: the same header pair minus the 3.12 line (one declared environment), and the exemption immediately **above** the cupy pin — the pin line itself unchanged:

```
# lock-diverges: uv.lock resolves 14.1.1 in a single markerless entry (icon-sc-core's gpu extra, cupy-cuda12x>=13.0); GPU installs go through -c only, so the tested 13.x stands — TD-56.2
cupy-cuda12x==13.6.0
```

Write TD-56.2's REGISTRY row in this same commit, or the checker's own B5 rule fails the gate.

**Verify**:
```
uv run python tools/check_pin_consistency.py; echo "exit=$?"     # exit=0
git diff constraints/ | grep -E '^[+-][^+-]' | grep -vE '^[+-]\s*#'   # MUST be empty
```
Expected output shape (spec acceptance 3 — **re-derive it, do not trust this**): 1 exemption (cupy), informational `icon4py-atmosphere-advection` / `-muphys` pinned-but-absent in both files and `icon4py-standalone-driver` locked-but-unpinned in both, secondary warnings for `jax` 0.6.2→0.10.2, `sphinx` 8.1.3→9.1.0, `myst-parser` 4.0.1→5.1.0, `docutils` 0.21.2→0.22.4. Any deviation is a report entry, not a silent adjustment.

---

## Item D — wire the checker into the gate and lint

**Problem** (spec In scope 3): a checker nothing runs is documentation.

**Change**: in `tools/run_gate.py`, append one entry to the `LINT` tuple (`tools/run_gate.py:109-114`, the `(name, argv)` pairs beside `ruff-check` / `ruff-format` / `mypy` / `lint-imports`) — `("pin-consistency", ("uv", "run", "python", "tools/check_pin_consistency.py"))` — so a non-zero exit fails the battery and the output is echoed verbatim. The battery runs unless `--no-lint` is passed; there is no `lint` partition (the four partition names are `fast`, `slow-nodata`, `data-noslow`, `data-slow`). In `.github/workflows/lint.yml`, add one step after `import-linter contracts`:

```yaml
      - name: pin consistency (constraints/*.txt vs uv.lock)
        run: uv run python tools/check_pin_consistency.py
```

Do not touch any other workflow in this Item.

**Verify**:
```
uv run python tools/run_gate.py --partition fast 2>&1 | grep -i "pin-consistency"   # present, green
uv run python tools/check_pin_consistency.py; echo "exit=$?"                        # exit=0
```

---

## Item E — `.github/workflows/floors.yml`

**Problem** (spec In scope 2): no CI path installs any declared `>=` floor, so the floors are documentary.

**Change**: create `.github/workflows/floors.yml`. **A new workflow, not a job in `test-cpu.yml`** — GitHub's `on:` is workflow-scoped, so a `schedule:` added there would run its four existing jobs daily, and `on.pull_request.paths` cannot select a single job. `test-cpu.yml` stays byte-unchanged.

```yaml
name: floors

# The declared `>=` lower bounds, actually honored. `--resolution lowest-direct` lowers only
# the direct dependencies (`lowest` drags transitives to ancient uninstallable combinations);
# `-c constraints/cpu-ci.txt` holds the trunk-pinned set at `==` through the lowering.
on:
  pull_request:
  schedule:
    - cron: "17 4 * * *"   # off the hour: scheduled runs are delayed at :00 under load
  workflow_dispatch:

permissions:
  contents: read
  pull-requests: read
  issues: write

jobs:
  floors:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
        with:
          enable-cache: true
          python-version: "3.10"

      # Full suite when the floors themselves could move; reduced otherwise. Computed from the
      # PR's file list because `on.pull_request.paths` would gate the whole workflow.
      - id: scope
        if: github.event_name == 'pull_request'
        env:
          GH_TOKEN: ${{ github.token }}
        run: |
          set -euo pipefail
          gh api "repos/${{ github.repository }}/pulls/${{ github.event.pull_request.number }}/files" \
            --paginate --jq '.[].filename' > /tmp/changed.txt
          echo "--- changed files ---"; cat /tmp/changed.txt
          if grep -Eq '^(pyproject\.toml|uv\.lock|packages/[^/]+/pyproject\.toml|constraints/[^/]+\.txt)$' /tmp/changed.txt; then
            echo "full=true" >> "$GITHUB_OUTPUT"
          else
            echo "full=false" >> "$GITHUB_OUTPUT"
          fi

      - name: install at the declared floors
        run: |
          set -euo pipefail
          uv venv --clear --managed-python --python 3.10
          uv pip install --resolution lowest-direct --prerelease=allow \
            -e packages/icon-sc-core -e packages/icon-sc-icon -e packages/icon-sc-bridges \
            -c constraints/cpu-ci.txt \
            "pytest>=8.0" "pytest-mpi>=0.6" "hypothesis>=6.100" "import-linter>=2.1"

      - name: echo resolved floors
        run: |
          .venv/bin/python -m pip list --format=freeze \
            | grep -iE '^(numpy|xarray|pint|cftime|netCDF4|array-api-compat|cffi|gt4py|icon4py-common|icon4py-atmosphere-microphysics)=' \
            | tee resolved.txt

      - name: pinned icon4py imports
        run: .venv/bin/python -c "import icon4py.model.common"

      - name: pytest (full — floors could have moved)
        if: steps.scope.outputs.full == 'true' || github.event_name != 'pull_request'
        run: .venv/bin/pytest packages -m "not gpu and not mpi" -ra

      - name: pytest (reduced)
        if: github.event_name == 'pull_request' && steps.scope.outputs.full != 'true'
        run: .venv/bin/pytest packages -m "not gpu and not mpi and not slow and not data" -ra

      - name: open or update the floors tracking issue
        if: failure() && github.event_name == 'schedule'
        env:
          GH_TOKEN: ${{ github.token }}
          TITLE: "floors: scheduled lowest-direct install/test failure"
        run: |
          set -euo pipefail
          BODY=$(printf '%s\n' \
            "Scheduled \`floors\` run failed on \`main\`." \
            "" \
            "- run: ${{ github.server_url }}/${{ github.repository }}/actions/runs/${{ github.run_id }}" \
            "- commit: ${{ github.sha }}" \
            "" \
            "### Resolved versions" \
            '```' "$(cat resolved.txt || echo '(install step did not reach the echo)')" '```')
          NUM=$(gh issue list --state open --search "\"$TITLE\" in:title" --json number,title \
                  --jq "map(select(.title == \"$TITLE\")) | .[0].number // empty")
          if [ -n "$NUM" ]; then
            gh issue comment "$NUM" --edit-last --create-if-none --body "$BODY"
          else
            gh issue create --title "$TITLE" --body "$BODY"
          fi
```

Every non-obvious line is load-bearing, and each was verified:

- **`permissions:` must be complete** — specifying any scope sets every unspecified one to `none`.
- **`grep -Eq` returns 1 on no match**, which kills `set -e`; hence `if/else`, never `&&`.
- **Never pipe the `uv pip install` step** — a pipe masks its exit code (measured: real `1` became `0` through `| tail`). `set -o pipefail` is on in that step via `set -euo pipefail`.
- **`// empty`, not `// ""`**, so `[ -n "$NUM" ]` behaves under `set -u`.
- **Match the tracking issue on exact title, not a label** — `gh issue create --label X` fails when the label does not exist, which would make the first failure fail twice. `--edit-last --create-if-none` (gh ≥ 2.94) keeps the issue to one bot comment instead of a spam thread.
- **`if: failure()`** is required; the default is `success()`.
- **pytest runs from the repo root** so the root `conftest.py` registers the `slow`/`data` markers — `--strict-markers` is on, and the reduced expression fails without them.
- The two pytest steps are **mutually exclusive by construction** — never both, per spec.

**Verify**: the scheduled leg **cannot run pre-merge** — scheduled workflows run only on the default branch's latest commit. Verify it by inspection plus one dispatched run against the branch:
```
git push -u origin work/0056-pin-discipline-verification
gh workflow run floors.yml --ref work/0056-pin-discipline-verification
gh run list --workflow floors.yml --limit 3
gh run view <id> --log | grep -A12 'echo resolved floors'
```
The echoed versions must equal the **lowest release satisfying** each bound — `numpy` 1.23.3, `xarray` 2024.1.0, `pint` 0.23, `cftime` 1.6.0, `netCDF4` 1.6.0, `array-api-compat` 1.4, `cffi` 1.16.0 — note the three-component forms: `>=2024.1` resolves to `2024.1.0`, not to a release literally named `2024.1`. `gt4py` 1.1.10 / `icon4py-common` 0.2.0 / `icon4py-atmosphere-microphysics` 0.2.0 come from `-c` (their floor and their pin coincide); the other `cpu-ci.txt` pins are **not** installed by this job and must not be claimed as covered.

**UNVERIFIED and expected to be the interesting part:** whether `numpy==1.23.3` + `xarray==2024.1.0` + `netcdf4==1.6.0` + `array-api-compat==1.4` co-install and pass on 3.10. A failure here is a **finding**: report it verbatim, raise `TD-56.6+` per phantom floor (fix compatibility vs bump the floor), and **never** bump a floor to make the job green.

---

## Item F — policy, register, report

**Problem**: `policies/verification-gates.md`'s keep-current rule — a merged unit that changes any count updates it in the same commit — and spec acceptance 5, 8, 9.

**Change**:
- `policies/verification-gates.md`: add `uv run python tools/check_pin_consistency.py` to the battery listing and the baseline table; update the `fast` passed count (707 today, + the Item B tests) and the `ruff format` file count (176 today, + the two new files); document `floors.yml` as CI-side coverage, including the rule that **GitHub disables scheduled workflows after 60 days of repository inactivity** in a public repo — a stopped cron is indistinguishable from a passing one.
- `development/REGISTRY.md`: the Registration table above.
- `development/work/0056-pin-discipline-verification/report.md` per the `document-kinds.md` template (§1 What was built … §8 Review fixes), carrying: the **re-derived** inventory, the exemption count, the floors job's resolved-version table, dated gate lines quoted verbatim, and every deviation. Each TD gets a `TD-PENDING:` line whose register row lands in this same PR.

**Verify**:
```
grep -c "check_pin_consistency" development/policies/verification-gates.md   # >= 2
grep -rn "TD-PENDING" development/work/0056-pin-discipline-verification/report.md
```
Every id found must have an open row in `REGISTRY.md` §3 (`policies/naming-conventions.md`).

---

## Acceptance criteria

1. Items A–F each done as scoped, or explicitly reported blocked, verified by the per-Item commands above.
2. Spec acceptance criteria 1–9 are met as written — they are binding and this plan does not restate them. In particular: the checker's fixture tests cover all 14 cases in Item B's table; the current tree passes with the inventory **re-derived**, not copied.
3. **Diff discipline.** The PR touches only: `pyproject.toml`, `uv.lock`, `tools/check_pin_consistency.py`, `tools/run_gate.py`, `packages/icon-sc-core/tests/test_pin_consistency.py`, `constraints/cpu-ci.txt`, `constraints/gpu-cuda12.txt`, `.github/workflows/lint.yml`, `.github/workflows/floors.yml`, `development/policies/verification-gates.md`, `development/REGISTRY.md`, and this unit's `report.md`. **Anything else is a finding.** `.github/workflows/test-cpu.yml` is byte-unchanged.
4. `git diff main -- constraints/ | grep -E '^[+-][^+-]' | grep -vE '^[+-]\s*#'` returns empty; `git diff main -- uv.lock | grep -E '^[+-]version = '` returns empty.
5. Report committed per the `document-kinds.md` template, with every gate line dated and quoted verbatim.

## Verification gates (run before the report)

```
uv run python tools/run_gate.py
```
Baselines (`policies/verification-gates.md`, current values): `fast` **707 passed, 1 skipped** — grows by exactly the Item B tests; `slow, no data` **31**; `data, not slow` **43**; `data and slow` **76 passed, 1 skipped** — these three **unchanged**; `ruff check` `All checks passed!`; `ruff format --check` **176 files** + the new files; `mypy` `Success: no issues found in 50 source files`; `lint-imports` `Contracts: 2 kept, 0 broken`. Report every dated gate line verbatim. Passed counts may only grow; a fall is a finding, not a rounding.

## Review checklist (fresh reviewer; protocol `development/policies/review-protocol.md`)

You are reviewing work unit 0056 on branch `work/0056-pin-discipline-verification`. Re-derive; do not take the report's word.

- **Scope.** `git diff main..HEAD --stat` must list only the twelve paths in acceptance criterion 3. `.github/workflows/test-cpu.yml` appearing at all is a MAJOR finding.
- **No pins moved.** Run both commands in acceptance criterion 4 yourself. Any `name==version` line added, removed or modified in `constraints/`, or any `version =` line in `uv.lock` other than the `packaging`/`tomli` edges, is an automatic MAJOR finding (`review-protocol.md`).
- **The checker actually catches things.** Do not just read the tests. Hand-edit a pin in a scratch copy of `constraints/cpu-ci.txt` under `/tmp`, point the checker at it with `--root`, and confirm exit `1` naming file, package, pin, locked version and environment. Then confirm a `# lock-diverges:` directive citing a **non-existent** TD id yields exit `1`, not `0`.
- **Marker leakage.** Confirm the evaluation environment is total: a `# check-env:` omitting a variable some marker references must exit `2`, **not** silently evaluate against the review host. Test it by deleting `platform_machine=` from a scratch constraints header. A checker that passes here by accident of the host's architecture is a MAJOR finding.
- **Determinism.** `uv run python tools/check_pin_consistency.py > /tmp/a; uv run python tools/check_pin_consistency.py > /tmp/b; diff /tmp/a /tmp/b` — empty.
- **Floors evidence.** The report must quote the resolved-version log. Check the versions are the lowest releases satisfying the bounds (`xarray` 2024.1.0, not 2024.1), and that the report does **not** claim coverage of `cpu-ci.txt` pins the job never installs (only `gt4py`, `icon4py-common`, `icon4py-atmosphere-microphysics` are in its closure). A silently bumped floor — any `>=` in `packages/*/pyproject.toml` differing from `main` — is a MAJOR finding.
- **Gates and baselines.** Re-run `uv run python tools/run_gate.py`. `fast` grew by exactly the new tests; `slow` 31, `data-noslow` 43, `data-slow` 76/1 unchanged; `mypy` 50 source files; `lint-imports` 2 kept, 0 broken. `policies/verification-gates.md` updated in the same commit as the count change.
- **Register.** Every `TD-PENDING:` in the report has an open `REGISTRY.md` §3 row (`grep -rn "TD-PENDING" development/`), and TD-56.1 was not duplicated.

Verdict per protocol: `approve` / `request-changes`; findings MAJOR→MINOR→INFO with `file:line` evidence.
