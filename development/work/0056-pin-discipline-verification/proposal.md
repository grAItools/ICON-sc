**Status:** graduated 2026-07-26 → `spec.md` (this folder). The spec is the contract from here
on; where the two differ, the spec governs (`AGENTS.md` authority order). Divergences decided
at graduation: Item B ships as its own `.github/workflows/floors.yml` with three legs
(every-PR reduced, path-triggered full, daily cron opening an issue on failure) rather than a
job inside `test-cpu.yml`; D2 is settled on the on-the-fly `lowest-direct` variant; and the
`# check-family:` directive is added to the frozen surface. Number allocated in
`REGISTRY.md` §1.

# 0056 — Pin-discipline verification: lock↔constraints consistency + declared-floors testing

**After:** 0055 · **Architecture:** n/a (tooling + CI; no `icon_sc.*` source change) · **Policies:** `policies/verification-gates.md`

## Goal

Make both halves of the version-pinning discipline (`policies/repository-layout.md` §5:
"packages declare lower bounds; `constraints/` pins exact working sets") *mechanically
verified* instead of asserted:

- **Item A — consistency:** a cheap, deterministic check that `uv.lock`'s resolved versions
  agree with the trunk-decided pins in `constraints/*.txt`, failing the gate and CI on any
  unexplained divergence.
- **Item B — floors:** a CI job that installs the packages with their declared `>=` lower
  bounds actually honored (`uv pip install --resolution lowest-direct`) — today **no CI
  path tests any declared floor**. Item B covers the base (non-extra) floors; extras'
  floors are recorded as an explicit limitation, not silently claimed (see Item B).

Neither item changes any pin, any dependency bound, or the authority order: constraints
files remain the decision record; the lock must conform or the divergence must carry an
explicit, trunk-visible exemption.

## Problem

### Gap 1 — lock↔constraints drift is invisible

The repo holds two artifacts that both name dependency versions with nothing comparing them:

- `constraints/*.txt` — the curated, trunk-gated pin decisions ("the tested working set per
  environment"; changing a version is a trunk decision, AGENTS.md; any *version* change is
  an automatic MAJOR review finding, `policies/review-protocol.md`).
- `uv.lock` — the universal workspace resolution that `uv sync --locked` actually installs.

The coupling between them is **process only**: `review-protocol.md` flags changes to each
file, but no gate ever asserts they agree. They already disagree, and the divergences entered
`main` silently — no review round ever saw a diff that *showed* the disagreement, because it
lives in the cross-product of two files no diff covers. Inventory as of 2026-07-24:

| Package | Pin | `uv.lock` resolves | Class |
|---|---|---|---|
| gt4py | 1.1.10 (`cpu-ci.txt`) | 1.1.10 (single) | agrees |
| icon4py-* (6 of the 8 pinned dists present in the lock) | 0.2.0 (`cpu-ci.txt`) | 0.2.0 (single) | agrees |
| icon4py-atmosphere-advection / -muphys | 0.2.0 (`cpu-ci.txt`) | **absent** — nothing in the workspace graph requires them | pinned-but-absent (informational class) |
| **icon4py-standalone-driver** | **unpinned** | 0.2.0 (pulled by the dev `datatest` extra) | **coverage hole** — the one locked icon4py dist the pins don't govern (TD raised, In scope) |
| icon-grid-generator | 0.3.2 (`cpu-ci.txt`) | 0.3.2 (single) | agrees |
| furo | 2025.12.19 (`cpu-ci.txt`) | 2025.12.19 (single) | agrees |
| **cupy-cuda12x** | **13.6.0** (`gpu-cuda12.txt`: "14.x untested against this pair") | **14.1.1** (single; pulled by icon-sc-core's `gpu` extra, `>=13.0`) | **diverges outright** — any lock-driven GPU install (e.g. `uv sync --locked --package icon-sc-core --extra gpu`) gets the explicitly-untested major |
| jax | 0.6.2 (`cpu-ci.txt`) | 0.6.2 for py<3.11, **0.10.2 for py≥3.11** | pin holds only on the 3.10 leg |
| sphinx | 8.1.3 (`cpu-ci.txt`, TD-27.2 signed-off) | 8.1.3 for py<3.11, **9.0.4/9.1.0 above** | pin holds only on the 3.10 leg |
| myst-parser / docutils | 4.0.1 / 0.21.2 (TD-27.2) | 4.0.1/0.21.2 for py<3.11, **5.1.0/0.22.4 above** | same shape |

Two of these deserve emphasis:

1. **The gt4py/icon4py agreement is luck, not enforcement.** The lock has gt4py 1.1.10
   because icon4py-common 0.2.0's *own metadata* pins `gt4py==1.1.10` exactly, and icon4py
   0.2.0 because it is the newest release satisfying the `>=0.2.0` lower bounds. The day
   icon4py 0.3.0 appears on PyPI, any `uv lock` regeneration silently moves the lock off the
   trunk decision while `constraints/cpu-ci.txt` still says 0.2.0 — and both CI paths stay
   green (the `locked` job installs the new lock, the `constraints` job installs the old
   pins), so the drift is invisible until behavior differs between them.
2. **The docs build gets the TD-27.2 pinned sphinx by coincidence.** `docs.yml` installs from
   the lock (`uv sync --frozen`) on Python 3.10, which happens to select the 8.1.3 fork. A
   workflow bump to 3.12 would build the published site with sphinx 9.x — a signed-off pin
   bypassed with no reviewable version-line change anywhere.

### Gap 2 — the declared floors are documentary

The packages declare lower bounds the project implicitly promises to support. These are
the **base** (non-extra) floors; the optional extras declare more (`jax>=0.6.0`,
`mpi4jax>=0.6.0`, `mpi4py>=3.1.5`, `ghex>=0.7.0`, `cupy-cuda12x>=13.0`, the `native`
build stack, the gridgen/datatest sets), which Item B does **not** cover — a limitation
stated where the claim is made, not discovered later:

```
icon-sc-core:    numpy>=1.23.3  xarray>=2024.1  pint>=0.23  cftime>=1.6  netcdf4>=1.6
icon-sc-icon:    array-api-compat>=1.4  numpy>=1.23.3  netcdf4>=1.6
icon-sc-bridges: cffi>=1.16
```

No CI path installs any of them at its floor. The `locked` job installs the lock (highest at
lock time); the `constraints` matrix job holds the pinned set at `==` and lets everything
*unpinned* float to **newest** — a `-c` file only bounds the packages it names. So the
constraints job tests "pinned set frozen + unpinned stack newest", which is neither the lock
nor the floors, and the floors go untested everywhere (`--resolution lowest*` appears nowhere
in the repo). A floor could be a phantom — satisfiable by the resolver, broken at runtime —
and nothing would notice until a downstream user resolves to it.

## Approach

### Item A — `tools/check_pin_consistency.py`

A small stdlib-plus-`packaging` script (pattern of `tools/names_audit.py` /
`spec_freeze_guard.py`), run from the repo root, exit non-zero on any finding:

1. **Parse** every `constraints/*.txt`: `name==version` lines (the only requirement form the
   files use), comments preserved for directives (below). Parse `uv.lock` (TOML —
   `tomllib`; `tomli` on py3.10, declared in the dev group, not assumed transitively) into
   `{name: [(version, resolution-markers)]}`. Package names on **both** sides are PEP
   503-normalized before any matching (`netCDF4`, `myst_parser`, `myst-parser` are one
   name — an unnormalized spelling must never demote a real divergence to "absent").
2. **Target environments per file**, declared in the file itself via a header directive so
   the file stays self-describing, e.g.
   `# check-env: python_full_version=3.10.0 sys_platform=linux platform_machine=x86_64`
   (repeatable; `cpu-ci.txt` declares 3.10 **and** 3.12 — the versions its CI matrix
   actually tests; `gpu-cuda12.txt` declares 3.10). The checker expands each directive
   into a **complete** PEP 508 marker environment (every variable packaging defines,
   `python_version` derived from `python_full_version`) and evaluates markers against that
   dict **only** — never as an overlay on packaging's host-interpreter defaults, which
   would silently substitute the gate host's values (the lock's forks all key on
   `python_full_version`; an overlay evaluation would report whatever Python happens to
   run the checker). A marker referencing a variable the directive leaves undefined is a
   hard error, not a host lookup. Adding comment lines to constraints files is not a
   version change and does not trip the review-protocol version-change tripwire.
3. **Evaluate**: for each pinned package and each declared environment, select the lock
   entry whose `resolution-markers` match that environment (`packaging.markers`); an entry
   with **no** `resolution-markers` key matches every environment — uv omits the key when
   the resolution is unforked, which is the common case (gt4py, the icon4py dists, and
   cupy-cuda12x itself). The selected version must equal the pin. A package that has lock
   entries but **none matching** a declared environment is a hard error, never
   informational; only a name absent from the lock entirely is informational ("pinned but
   absent" — a pinned package nothing in the workspace graph requires, like the icon4py
   advection/muphys granules today or a future `alps-gh200.txt` entry). A lock entry whose
   markers cannot be evaluated **fails loudly** rather than passing silently. One reverse
   check exists: any locked dist whose normalized name matches a pinned family prefix
   (`icon4py-*`, declared in the file header) but has no pin of its own is reported
   (informational) — this is what surfaces the icon4py-standalone-driver coverage hole
   instead of leaving it structurally invisible.
4. **Exemptions are explained, adjacent, and shrink-only.** A divergence is tolerated only
   by a standalone comment directive on the line immediately **above** the pin it governs —
   pin lines themselves are never edited, so acceptance criterion 6 and the
   version-change tripwire stay clean:
   ```
   # lock-diverges: uv.lock resolves 14.1.1 (universal graph); GPU installs go through -c only — TD-56.x
   cupy-cuda12x==13.6.0
   ```
   Every exemption must carry a rationale and a TD reference (a dangling reference is itself
   a finding); the checker prints the current exemption count and the count may only shrink
   (the ruff `D`-baseline pattern, `pyproject.toml` — same discipline, same rationale).
5. **Primary-vs-secondary strictness.** Divergences in the primary environment (py3.10 —
   the floor, the gate host, the docs build) are hard failures. Divergences only in
   secondary declared environments (the 3.12 matrix leg: jax 0.10.2, sphinx 9.x, …) are
   **report-only warnings initially**, listed in full in the output; promoting them to hard
   failures is an explicit follow-up once the trunk decides what the ≥3.11 lock story should
   be (see Out of scope). This keeps the initial gate actionable: exactly one hard finding
   exists today (cupy), and it gets a TD, not a silent exemption.

### Item B — the `floors` CI job (new coverage)

A new job in `test-cpu.yml` (added alongside the `constraints` matrix job, not replacing it):

```
uv venv --clear --managed-python --python 3.10   # managed-python per the issue-8 fix
uv pip install --resolution lowest-direct --prerelease=allow \
  -e packages/icon-sc-core -e packages/icon-sc-icon -e packages/icon-sc-bridges \
  -c constraints/cpu-ci.txt \
  "pytest>=8.0" "pytest-mpi>=0.6" "hypothesis>=6.100" "import-linter>=2.1"
.venv/bin/python -c "import icon4py.model.common"
.venv/bin/pytest packages -m "not gpu and not mpi" -ra
```

Design points, each load-bearing:

- **`lowest-direct`, not `lowest`.** `lowest` drives *transitive* deps to their minimums
  too, routinely producing ancient uninstallable combinations and false failures;
  `lowest-direct` lowers only the direct dependencies — the honest "are my `>=` claims
  real?" check.
- **`-c constraints/cpu-ci.txt` holds the pinned set at `==` during the lowering** — the
  trunk pair is a single point (floor = pin) and must not be dragged anywhere — while
  `lowest-direct` drives the *unpinned* direct deps (numpy, xarray, pint, cftime, netcdf4,
  array-api-compat, cffi) to their declared floors. The constraints file thereby gains a
  second live CI consumer, and the floors job inherits the pin decisions with no new
  mechanism.
- **Tooling floors are explicit on the command line.** Under `lowest-direct`, an *unbounded*
  command-line requirement resolves to the lowest version ever published (pytest 2.x-class
  breakage); the tooling is therefore requested at the dev-group floors, which incidentally
  puts those floors under test too.
- **Python 3.10 only.** The floors are coherent only at the Python floor: `numpy==1.23.3`
  ships no cp312 wheels, so a 3.12 floors leg would fail on wheel availability, not on any
  real compatibility claim. (The `>=` floors implicitly mean "at the oldest supported
  Python"; testing floors on newer Python versions requires per-version floors, which is
  scope creep with no current consumer.)
- **`--prerelease=allow` stays on** (gt4py → `dace>=2.0.0a3`), mirroring the workspace
  setting.
- **Base floors only.** The job installs no extras, so extras' floors (`jax`, `mpi4jax`,
  `mpi4py`, `ghex`, `cupy`, the `native` build stack, gridgen/datatest) stay untested — a
  recorded limitation, not a closed gap. Extending the job to the CPU-importable extras is
  a follow-up decision, never an implicit claim.
- **On-the-fly first, committed floors-lock as escalation.** Transitives still resolve to
  newest, so the job has the same (narrower) PyPI-drift nondeterminism as the existing
  constraints job. If it proves flaky, the escalation is a committed
  `uv pip compile --resolution lowest-direct` output installed with `uv pip sync` — a
  fourth version artifact that Item A's checker would then also cover. Start simple; the
  committed variant is presented as decision point D2 for the trunk.
- **A floors failure is a finding, not a fix-target.** If a floor turns out phantom, the
  work unit reports it verbatim and raises a TD (fix compatibility, or bump the floor —
  a metadata change altering the package's public compatibility claim); it never silently
  bumps the floor to make the job green.

### Wiring (both items)

- `tools/run_gate.py`: Item A added to the cheap fail-fast battery (with
  ruff/mypy/lint-imports) — runtime well under a second, no test deps. Item B is CI-only
  (it builds a separate venv; the local gate's environment is the locked one).
- `lint.yml`: one step (`uv run python tools/check_pin_consistency.py`) — the checker needs
  only the locked env; no reference data, no compile.
- `test-cpu.yml`: the `floors` job added; the existing `locked`, `constraints`,
  `examples-smoke`, `core-standalone` jobs untouched.
- `policies/verification-gates.md`: the checker command added to the battery listing and
  baseline table; the floors job documented as CI-side coverage (keep-current rule — same
  PR).

### Interaction with proposal 0057 (Python floor → 3.12; owner-directed 2026-07-24)

The owner has directed dropping support for Python < 3.12 — registered as proposal 0057,
sequenced **after** this unit, because the migration is precisely the event these
instruments exist to audit (pins and lock move together, each move a registered decision,
checker green on both sides; the floors job then proves the *bumped* floors on 3.12). This
unit stays Python-floor-agnostic by construction: the primary environment and the matrix
are data (`# check-env:` headers), the floors job's interpreter is "the `requires-python`
floor", and 0057's execution updates both plus removes the checker's then-dead `tomli`
fallback. Nothing in Item A/B semantics changes when the floor moves.

### Authority direction (explicit, because it shapes failure handling)

`constraints/*.txt` is authoritative; `uv.lock` conforms. A check failure is **never** fixed
by editing the constraints file to match the lock — that is a pin change, a trunk decision,
and an automatic MAJOR review finding. The sanctioned responses are: regenerate the lock so
it satisfies the pin; or raise a TD proposing the pin move; or add an exemption directive
with its TD reference. The checker's failure message states these three options verbatim.

## Alternatives considered (and why not)

### Retire `constraints/` and make `uv.lock` the single source

The maximal form of the redundancy argument: delete `constraints/*.txt`, install every
environment from the lock (`uv sync --locked`, plus `--package icon-sc-core --extra gpu`
for the GPU set — the root is a virtual project, so a bare `--extra gpu` errors; matrixed
over Python versions), generate any plain-text per-target pin file with `uv export`, and relocate the
"changing a pin is a trunk decision" boundary to `uv.lock` + the `references/lock.toml`
rationale ledger. Attractive on capability grounds — uv genuinely covers each individual
job — but rejected on four grounds, the first two factual, verified against `uv.lock` on
2026-07-24:

1. **The lock's GPU resolution is not the tested set.** The lock resolves cupy-cuda12x
   **14.1.1** (the `gpu` extra's `>=13.0` floor, newest wins); the trunk decision
   (`gpu-cuda12.txt`) is **13.6.0** with "14.x untested against this pair" recorded as the
   reason. Retiring `gpu-cuda12.txt` with the lock unchanged therefore *moves the effective
   GPU pin* 13.6.0 → 14.1.1 with no reviewable version-line change anywhere — the exact
   silent-drift class this unit exists to make visible, performed once at migration time
   and ratified by deleting the evidence.
2. **A locked Python matrix changes coverage rather than preserving it.** The lock forks on
   `python_full_version`: a 3.12 locked leg installs jax 0.10.2, sphinx 9.1.0, myst-parser
   5.1.0, docutils 0.22.4 — versions the pins record as *not* the tested set — while the
   coverage the constraints matrix actually provides (the **pinned** set proven on 3.12)
   disappears. For the same reason, `uv export` cannot regenerate the constraints files:
   it emits the *lock's* versions, which differ from the pins exactly where it matters
   (jax/sphinx/myst/docutils on ≥3.11; cupy everywhere).
3. **The relocated governance boundary has no tripwire.** Under retirement, nothing in
   resolution holds icon4py at 0.2.0 (the package floors say `>=`), so the pin exists only
   as "don't regenerate the lock carelessly" plus an append-only ledger entry nothing
   checks against the lock — process-only coupling with a 1.18 MB machine-written diff as
   the review surface, strictly *less* mechanical than today. Any cure reintroduces a small
   curated file naming the trunk pins — and that file, given a checker and a CI consumer,
   is `constraints/cpu-ci.txt` under this proposal.
4. **The fresh-resolution surface narrows.** The constraints job is today's only check that
   a consumer-style fresh resolve of the packages' metadata works at the *current* end of
   the range (Item B adds the floor end). Retirement replaces both with installs from a
   frozen lock plus one floors job — a coverage narrowing, not a neutral simplification.

Retirement remains re-proposable later from a clean position: once Item A has held lock and
constraints mechanically equal (or explicitly exempted) for a few work units, "collapse the
two artifacts" becomes a migration between *verified-equal* states instead of a silent
ratification of today's drift. (Two pieces of the retirement design are worth keeping
regardless and are reflected here: `uv export` is the right tool for the *full-closure*
per-target file a future spack/pixi consumer might need — that artifact is derived and
carries no decisions — and the planned `tools/constraints_update.py` regenerator is better
replaced by it if that need ever materializes.)

### `[tool.uv] constraint-dependencies` mirroring the pins

Enforcement-by-construction (uv would apply the pins at every resolution). Rejected for now:
it duplicates every pin in a second file (the exact disease this unit treats, minus the
checker to catch the mirror drifting — the checker would end up verifying the mirror
anyway); it forces the GPU pins into the universal resolution, where
`cupy-cuda12x==13.6.0` changes the lock for every environment (a version move = trunk
decision); and it collapses the per-environment structure the constraints directory exists
to express. Worth revisiting *after* the cupy TD resolves, as a possible second layer — the
checker built here is what would keep that mirror honest.

### Generating `constraints/*.txt` from the lock (`uv export`)

Inverts authority: pins are decisions with rationale comments, not resolution outputs; a
generator would launder resolver drift into the decision record. (Fine for the derived
full-closure artifact, per above; wrong for the decision record itself.)

### Pinning `==` in `[project.dependencies]`

The icon4py cautionary tale: icon4py-common 0.2.0 publishes `gt4py==1.1.10` in its wheel
metadata, which is why nobody downstream can ever test that release against a newer gt4py
without metadata overrides. Package metadata declares compatibility and follows the
artifact; pins are environment-scoped deployment decisions and stay in the repo. (The
repository-layout policy already states the rule: "the repo pins, the packages only
lower-bound.")

## In scope

- **Item A:** `tools/check_pin_consistency.py` with the semantics above, plus pytest
  coverage (fixture lockfiles + constraints files exercising: agreement, hard divergence,
  marker forks, markerless single-resolution entries, name normalization (`netCDF4` vs
  `netcdf4`), exemption directive, unevaluable marker, undefined marker variable, pin
  absent from lock) running in the `fast` partition.
- `# check-env:` headers and the single initial `# lock-diverges:` exemption (cupy) added to
  the two constraints files — comment lines only; **zero version-line changes**.
- **Item B:** the `floors` job in `test-cpu.yml` as specified (3.10, `lowest-direct`,
  `-c cpu-ci.txt`, explicit tooling floors, prerelease allowed).
- Wiring into `tools/run_gate.py` and `lint.yml`; `policies/verification-gates.md` updated
  in the same PR.
- `packaging>=24` and `tomli>=2.0; python_version < '3.11'` added to the `dev` group as
  lower bounds (marker evaluation; TOML parsing on py3.10 — both are ubiquitous
  transitives today, but the checker must not depend on either by accident) — dev-dep
  additions in the TD-27.2 class: raised as a `TD-PENDING` row, not slipped in.
- A `TD-PENDING` presenting the cupy divergence for trunk decision with the three options:
  constrain the lock to 13.6.0, bump the pin to 14.x after work 0020 (gpu-validation)
  proves it, or ratify a standing exemption while GPU installs remain `-c`-only.
- A `TD-PENDING` proposing `icon4py-standalone-driver==0.2.0` be added to `cpu-ci.txt` —
  the one locked icon4py dist the pins don't govern (pulled by the dev `datatest` extra);
  a new member of the pinned set, not a bump, the same class prior units used for
  driver/testing. Until decided, the coverage hole stays named in the inventory, not
  silently closed by this unit.
- If the floors job finds a phantom floor: report verbatim + `TD-PENDING` per floor
  (fix-compat vs bump-floor); no silent floor bumps.

## Out of scope

- **Resolving** any divergence (cupy, or the ≥3.11 forks) — every resolution is a version
  move, i.e. a trunk decision; this unit builds the instruments, not the verdicts.
- **Retiring `constraints/`** — evaluated and rejected above; re-proposable once Item A has
  held the two artifacts verifiably equal (see §Alternatives).
- Promoting secondary-environment warnings to hard failures — the ≥3.11 lock story is now
  proposed to be decided wholesale by 0057 (Python floor → 3.12), whose execution turns
  every one of those warnings into an explicit pin decision.
- **The Python-floor migration itself** — owner-directed, registered as proposal 0057,
  sequenced after this unit (see §Interaction above). Folding it in here would break this
  unit's zero-version-moves acceptance criterion and un-sequence the audit.
- Adopting `[tool.uv] constraint-dependencies`; the committed floors-lock variant (D2
  escalation path, only if the on-the-fly job flakes).
- Floors of the optional extras (`jax`, `mpi`, `gpu`, `native`, gridgen/datatest) — the
  floors job installs no extras; extending coverage to the CPU-importable extras is a
  follow-up.
- A scheduled upstream-drift job (`uv lock --upgrade` dry-run / the layout-§5
  `constraints_update` concept) — the repository-layout policy already envisages it;
  separate unit when wanted.
- Any change to what the existing `locked`/`constraints` CI jobs install; GPU workflow
  changes (still a skeleton pending work 0020).

## Frozen interfaces

None. The checker is a new tool with no importable API under `icon_sc.*`; the floors job is
CI-only; no package metadata bounds, no pins, no lock content, and no test markers change.
Import-linter contracts unaffected (`2 kept, 0 broken`). (Mandatory section per
`policies/document-kinds.md`; restated at spec time.)

## Acceptance criteria

1. **The checker catches what it exists to catch:** with a fixture lock diverging from a
   fixture constraints file, exit non-zero naming file, package, pin, locked version(s), and
   the matched environment; with the divergence exempted by directive, exit zero and count
   the exemption. Both as pytest cases, not manual demonstration.
2. **Marker fidelity:** the jax/sphinx fork shape (one pin, multiple lock entries split on
   `python_full_version`) selects the correct entry per declared environment in tests; a
   markerless (unforked) entry matches every environment; an unevaluable marker or an
   undefined marker variable fails loudly (tests included).
3. **Current tree passes Item A** with exactly one exemption (cupy), two pinned-but-absent
   informational notes (icon4py-atmosphere-advection / -muphys), one locked-but-unpinned
   note (icon4py-standalone-driver, pending its TD), and the secondary-environment
   warnings listed; the run is deterministic and completes in under ~1 s.
4. **The floors job runs green on the declared floors** — or its failures are reported
   verbatim with a `TD-PENDING` per phantom floor; either outcome satisfies the criterion,
   silent floor bumps satisfy nothing. The job demonstrably installs the floors (the
   resolved versions of numpy/xarray/pint/cftime/netcdf4/array-api-compat/cffi are echoed
   in the job log and equal the declared floors) and holds the pinned set at the
   `cpu-ci.txt` versions.
5. **Wired and documented:** `tools/run_gate.py` runs the checker in the fail-fast battery;
   `lint.yml` runs it; `test-cpu.yml` carries the floors job; `policies/verification-gates.md`
   lists command + baseline in the same PR.
6. **Nothing else moved:** no version line in `constraints/*.txt` changed
   (`git diff --word-diff` shows comment/header lines only); `uv.lock` unchanged except for
   the `packaging` dev-group addition's own resolution; full gate battery green with
   baseline counts (`+` only the checker's new tests).
7. Every `TD-PENDING` raised (cupy, `packaging` dev-dep, any phantom floors) has a
   `REGISTRY.md` §3 row in the same PR.

## Decision points for the trunk

- **D1 — floors commitment.** Adopting Item B commits the project to *supporting* the
  declared floors, not merely declaring them. Alternative: declare the floors advisory — in
  which case Item B is dropped and the floors should say so in a comment. Recommendation:
  adopt; unverified floors are a promise the project cannot keep knowingly.
- **D2 — floors variant.** On-the-fly `lowest-direct` (recommended: simplest, no fourth
  version artifact) vs a committed `uv pip compile` floors-lock (reproducible; the
  escalation path if the on-the-fly job flakes).
- **D3 — the cupy divergence** (raised as TD, options in scope list). This decision is
  forced no matter which design wins — under retirement it would have been made silently;
  here it is made explicitly.

## Expected outcome

The review-protocol tripwire on pins gains a mechanical counterpart — lock↔constraints
drift becomes a red gate the day it happens (the icon4py-0.3.0 scenario, the docs-build
Python-bump scenario) instead of an archaeology finding; today's real divergences stop being
invisible and become registered decisions; and the declared base-dependency lower bounds
move from documentary to enforced, with extras' floors a named, registered limitation
rather than an untested claim.

## Residual risk

- *The checker's environment model approximates uv's resolver.* `packaging.markers` evaluates
  the lock's recorded `resolution-markers`, it does not re-run uv's resolution. Mitigated by:
  markers come verbatim from the lock (uv wrote them), fixture tests pin the semantics, and
  the unevaluable-marker path fails loudly instead of guessing.
- *Exemption rot* — divergences parked as exemptions and forgotten. Mitigated by: the
  shrink-only count enforced by the checker itself, the mandatory TD reference per
  directive (a dangling TD reference is itself a finding), and pin-line changes remaining
  covered by the review-protocol version-change tripwire (directive edits are comment-only
  and rely on the checker's enforcement, not the tripwire).
- *Floors-job nondeterminism* — transitives resolve to newest, so PyPI drift can break the
  job for reasons outside any diff (same class as the existing constraints job, narrower
  surface). Mitigated by: D2's committed-variant escalation path, and the failure-handling
  rule that upstream breakage surfaces as a report/TD, never as a silent floor bump.
- *Floors that fail on wheel availability rather than compatibility* (old sdists on new
  toolchains). The 3.10-only design avoids the known case (numpy 1.23.3 × cp312); any
  further such failure is reported as what it is — a floor unsatisfiable in practice is
  still a phantom floor, and the TD decides whether the fix is a bump or a build workaround.
- *False green on constraints files the workspace graph doesn't cover* (future
  `alps-gh200.txt` packages absent from the lock are informational, not failures). Accepted:
  the lock cannot testify about packages it never resolved; those environments are validated
  by their own install paths, and the report says so per file.
