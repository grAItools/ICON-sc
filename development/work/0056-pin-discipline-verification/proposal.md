**Status:** proposed (living until graduated → spec 0056; number allocated in `REGISTRY.md` §1).
Revised 2026-07-24 after an independent counter-review recommending retirement of
`constraints/` (preserved verbatim in `artifacts/independent-review-constraints-retirement.md`;
evaluated point-by-point in §Alternatives below — its floors-gap finding is adopted as Item B,
its retirement recommendation is rejected on evidence). Slug was
`lock-constraints-consistency` before the revision widened scope; renamed pre-graduation
(nothing merged under the old name).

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
  bounds actually honored (`uv pip install --resolution lowest-direct`), closing the gap
  that today **no CI path tests the floors at all**.

Neither item changes any pin, any dependency bound, or the authority order: constraints
files remain the decision record; the lock must conform or the divergence must carry an
explicit, trunk-visible exemption.

## Problem

### Gap 1 — lock↔constraints drift is invisible

The repo holds two artifacts that both name dependency versions with nothing comparing them:

- `constraints/*.txt` — the curated, trunk-gated pin decisions ("the tested working set per
  environment"; changing a version is a trunk decision, AGENTS.md; any change is an automatic
  MAJOR review finding, `policies/review-protocol.md`).
- `uv.lock` — the universal workspace resolution that `uv sync --locked` actually installs.

The coupling between them is **process only**: `review-protocol.md` flags changes to each
file, but no gate ever asserts they agree. They already disagree, and the divergences entered
`main` silently — no review round ever saw a diff that *showed* the disagreement, because it
lives in the cross-product of two files no diff covers. Inventory as of 2026-07-24:

| Package | Pin | `uv.lock` resolves | Class |
|---|---|---|---|
| gt4py | 1.1.10 (`cpu-ci.txt`) | 1.1.10 (single) | agrees |
| icon4py-* (8 dists) | 0.2.0 (`cpu-ci.txt`) | 0.2.0 (single) | agrees |
| icon-grid-generator | 0.3.2 (`cpu-ci.txt`) | 0.3.2 (single) | agrees |
| furo | 2025.12.19 (`cpu-ci.txt`) | 2025.12.19 (single) | agrees |
| **cupy-cuda12x** | **13.6.0** (`gpu-cuda12.txt`: "14.x untested against this pair") | **14.1.1** (single; pulled by the `gpu` extra, `>=13.0`) | **diverges outright** — `uv sync --extra gpu` installs the explicitly-untested major |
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
   the lock (`uv sync --frozen`) on python 3.10, which happens to select the 8.1.3 fork. A
   workflow bump to 3.12 would build the published site with sphinx 9.x — a signed-off pin
   bypassed with no reviewable version-line change anywhere.

### Gap 2 — the declared floors are documentary (independent-review finding, adopted)

The packages declare lower bounds the project implicitly promises to support:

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
and nothing would notice until a downstream user resolves to it. Credit where due: this gap
was identified by the independent review (artifact §4), including the correct tool choice —
`lowest-direct`, not `lowest`, which drives *transitive* deps to ancient uninstallable
combinations and produces false failures.

## Approach

### Item A — `tools/check_pin_consistency.py`

A small stdlib-plus-`packaging` script (pattern of `tools/names_audit.py` /
`spec_freeze_guard.py`), run from the repo root, exit non-zero on any finding:

1. **Parse** every `constraints/*.txt`: `name==version` lines (the only requirement form the
   files use), comments preserved for directives (below). Parse `uv.lock` (TOML —
   `tomllib`, `tomli` fallback on py3.10) into `{name: [(version, resolution-markers)]}`.
2. **Target environments per file**, declared in the file itself via a header directive so
   the file stays self-describing, e.g.
   `# check-env: python_version=3.10 sys_platform=linux platform_machine=x86_64` (repeatable;
   `cpu-ci.txt` declares 3.10 **and** 3.12 — the versions its CI matrix actually tests;
   `gpu-cuda12.txt` declares 3.10). Adding comment lines to constraints files is not a
   version change and does not trip the review-protocol tripwire.
3. **Evaluate**: for each pinned package and each declared environment, select the lock
   entry whose `resolution-markers` match that environment (`packaging.markers`); the
   selected version must equal the pin. A package pinned but absent from the lock is
   reported (informational — e.g. a future `alps-gh200.txt` package outside the workspace
   graph); a lock entry whose markers cannot be evaluated **fails loudly** rather than
   passing silently.
4. **Exemptions are inline, explained, and shrink-only.** A divergence is tolerated only by
   a directive on the pin's own line:
   `cupy-cuda12x==13.6.0  # lock-diverges: 14.1.1 (universal graph); GPU installs go through -c only — TD-56.x`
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

### Item B — the `floors` CI job (new coverage; adopted from the independent review)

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
- **Python 3.10 only.** The floors are coherent only at the python floor: `numpy==1.23.3`
  ships no cp312 wheels, so a 3.12 floors leg would fail on wheel availability, not on any
  real compatibility claim. (The `>=` floors implicitly mean "at the oldest supported
  python"; testing floors on newer pythons requires per-python floors, which is scope creep
  with no current consumer.)
- **`--prerelease=allow` stays on** (gt4py → `dace>=2.0.0a3`), mirroring the workspace
  setting.
- **On-the-fly first, committed floors-lock as escalation.** Transitives still resolve to
  newest, so the job has the same (narrower) PyPI-drift nondeterminism as the existing
  constraints job. If it proves flaky, the escalation is a committed
  `uv pip compile --resolution lowest-direct` output installed with `uv pip sync` — a
  fourth version artifact that Item A's checker would then also cover. Start simple; the
  independent review recommends the committed variant from day one — presented as decision
  point D2 for the trunk.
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

### Interaction with proposal 0057 (python floor → 3.12; owner-directed 2026-07-24)

The owner has directed dropping support for python < 3.12 — registered as proposal 0057,
sequenced **after** this unit, because the migration is precisely the event these
instruments exist to audit (pins and lock move together, each move a registered decision,
checker green on both sides; the floors job then proves the *bumped* floors on 3.12). This
unit stays python-floor-agnostic by construction: the primary environment and the matrix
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

### Retire `constraints/` entirely (independent review, 2026-07-24 — the counter-proposal)

The review (artifact, §5/§8) recommends: delete `constraints/*.txt`, make `uv.lock` the
single blessed CPU/GPU resolution (`uv sync --locked [--extra gpu]`, matrixed over
3.10/3.12), generate any plain-text pin file via `uv export`, relocate the pin-governance
boundary to `uv.lock` + `references/lock.toml`, and add the floors job. **Adopted from it:**
the floors gap and job design (Item B, §4 of the artifact — its strongest finding, correct
in every checkable detail); the honest characterization of what the constraints job resolves
("pinned set frozen + unpinned stack newest" — folded into Gap 2); the observation that
`references/lock.toml` already holds pin *rationale* (Item A's exemption directives
reference TDs, whose rows point back at the ledger); and the fact that the planned
`tools/constraints_update.py` regenerator is better replaced by `uv export` tooling if the
full-closure need ever materializes. **Rejected: the retirement itself**, on four grounds —
the first two factual, verified against `uv.lock` this session:

1. **"`uv sync --locked --extra gpu` is the blessed GPU resolution" blesses an untested
   version.** The lock resolves cupy-cuda12x **14.1.1** (the `gpu` extra's `>=13.0` floor,
   newest wins); the trunk decision (`gpu-cuda12.txt`) is **13.6.0** with "14.x untested
   against this pair" recorded as the reason. The review's §6 claims "no dependency version
   moves: `uv.lock` byte-identical" — but retiring `gpu-cuda12.txt` while keeping the lock
   byte-identical *moves the effective GPU pin* 13.6.0 → 14.1.1 with no reviewable
   version-line change anywhere. That is not a no-op migration; it is the exact silent-drift
   class this unit exists to make visible, performed once at migration time and ratified by
   deletion of the evidence.
2. **"Matrix `uv sync --locked` over 3.10/3.12 — no coverage lost" is false.** The lock
   forks on `python_full_version`: a 3.12 locked leg installs jax 0.10.2, sphinx 9.1.0,
   myst-parser 5.1.0, docutils 0.22.4 — versions the pins record as *not* the tested set —
   while the coverage the constraints matrix actually provides (the **pinned** set proven on
   3.12) disappears. Same error, smaller print: "`uv export` would reproduce `cpu-ci.txt`
   verbatim" — export emits the *lock's* versions, which differ from the pins exactly where
   it matters (jax/sphinx/myst/docutils on ≥3.11; cupy everywhere). The review examined
   both files and never diffed them; its §2 capability table is built on the assumption
   they agree, and they don't.
3. **The relocated governance boundary has no tripwire.** Under retirement, "the trunk pair
   is pinned" means: nothing in resolution holds icon4py at 0.2.0 (the floors say `>=`), so
   the pin exists only as "don't regenerate the lock carelessly" plus an append-only ledger
   entry nothing checks against the lock — process-only coupling with a 1.18 MB diff as the
   review surface, i.e. strictly *less* mechanical than today. The review half-concedes
   this: its own sub-question 3 floats "a slimmed `constraints/PINS.md` kept purely as a
   review surface with no CI role" — the curated small file, resurrected, minus the checker
   that would keep it true. That file *with* a checker and a CI consumer is precisely
   `constraints/cpu-ci.txt` under this proposal.
4. **The fresh-resolution surface would narrow to the floors point.** The constraints job is
   today's only check that a consumer-style fresh resolve of the packages' metadata works at
   the *current* end of the range (Item B adds the floor end). Retirement replaces both with
   installs from a frozen lock plus one floors job — defensible, but a coverage narrowing
   the review's "no regression" section does not mention.

One process note: the review numbers its decisions TD-54.1/54.2; the `TD-54.x` origin is
already consumed by work unit 0054's register rows. Any decision adopted from it is
renumbered under this unit (`TD-56.x`).

**Where this lands:** the disagreement is not about mechanism inventory — the review's uv
capability mapping is accurate as far as it goes — but about what the divergences mean. The
review treats lock↔constraints disagreement as evidence the files are redundant; the
evidence shows the *lock diverging from decisions whose rationale is written down*, which is
an argument for a checker, not for deleting the decision record. Retirement remains
re-proposable later from a clean position: once Item A holds lock and constraints
mechanically equal (or explicitly exempted) for a few work units, "collapse the two
artifacts" becomes a migration between *verified-equal* states instead of a silent
ratification of today's drift.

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
generator would launder resolver drift into the decision record. (For the *full-closure*
per-target file a future spack/pixi consumer might need, `uv export` is the right tool —
that artifact is derived, carries no decisions, and is out of scope until the consumer
exists; the independent review is right that the HPC story is aspirational today, which
cuts against hand-maintaining anything *for* it.)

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
  marker forks, exemption directive, unevaluable marker, pin absent from lock) running in
  the `fast` partition.
- `# check-env:` headers and the single initial `# lock-diverges:` exemption (cupy) added to
  the two constraints files — comment lines only; **zero version-line changes**.
- **Item B:** the `floors` job in `test-cpu.yml` as specified (3.10, `lowest-direct`,
  `-c cpu-ci.txt`, explicit tooling floors, prerelease allowed).
- Wiring into `tools/run_gate.py` and `lint.yml`; `policies/verification-gates.md` updated
  in the same PR.
- `packaging>=24` added to the `dev` group as a lower bound (marker evaluation; ubiquitous
  transitive, but the checker must not depend on it by accident) — a dev-dep addition in the
  TD-27.2 class: raised as a `TD-PENDING` row, not slipped in.
- A `TD-PENDING` presenting the cupy divergence for trunk decision with the three options:
  constrain the lock to 13.6.0, bump the pin to 14.x after work 0020 (gpu-validation)
  proves it, or ratify a standing exemption while GPU installs remain `-c`-only.
- If the floors job finds a phantom floor: report verbatim + `TD-PENDING` per floor
  (fix-compat vs bump-floor); no silent floor bumps.

## Out of scope

- **Resolving** any divergence (cupy, or the ≥3.11 forks) — every resolution is a version
  move, i.e. a trunk decision; this unit builds the instruments, not the verdicts.
- **Retiring `constraints/`** — evaluated and rejected above; re-proposable once Item A has
  held the two artifacts verifiably equal (see §Alternatives).
- Promoting secondary-environment warnings to hard failures — the ≥3.11 lock story is now
  proposed to be decided wholesale by 0057 (python floor → 3.12), whose execution turns
  every one of those warnings into an explicit pin decision.
- **The python-floor migration itself** — owner-directed, registered as proposal 0057,
  sequenced after this unit (see §Interaction above). Folding it in here would break this
  unit's zero-version-moves acceptance criterion and un-sequence the audit.
- Adopting `[tool.uv] constraint-dependencies`; the committed floors-lock variant (D2
  escalation path, only if the on-the-fly job flakes).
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
   `python_full_version`) selects the correct entry per declared environment in tests; an
   unevaluable marker fails loudly (test included).
3. **Current tree passes Item A** with exactly one exemption (cupy) and the
   secondary-environment warnings listed; the run is deterministic and completes in under
   ~1 s.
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
  declared floors, not merely declaring them (the independent review's TD framing, correct).
  Alternative: declare the floors advisory — in which case Item B is dropped and the floors
  should say so in a comment. Recommendation: adopt; unverified floors are a promise the
  project cannot keep knowingly.
- **D2 — floors variant.** On-the-fly `lowest-direct` (recommended here: simplest, no fourth
  version artifact) vs committed `uv pip compile` floors-lock (the review's recommendation:
  reproducible; escalation path if the on-the-fly job flakes).
- **D3 — the cupy divergence** (raised as TD, options in scope list). This decision is
  forced no matter which design wins — under retirement it would have been made silently;
  here it is made explicitly.

## Expected outcome

The review-protocol tripwire on pins gains a mechanical counterpart — lock↔constraints
drift becomes a red gate the day it happens (the icon4py-0.3.0 scenario, the docs-python
bump scenario) instead of an archaeology finding; today's real divergences stop being
invisible and become registered decisions; and the declared lower bounds move from
documentary to enforced, closing the one genuine coverage gap both analyses of
`constraints/` agree on.

## Residual risk

- *The checker's environment model approximates uv's resolver.* `packaging.markers` evaluates
  the lock's recorded `resolution-markers`, it does not re-run uv's resolution. Mitigated by:
  markers come verbatim from the lock (uv wrote them), fixture tests pin the semantics, and
  the unevaluable-marker path fails loudly instead of guessing.
- *Exemption rot* — divergences parked as exemptions and forgotten. Mitigated by: shrink-only
  count, mandatory TD reference per directive (a dangling TD reference is itself a finding),
  and the review-protocol MAJOR tripwire already covering every edit to these files.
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
