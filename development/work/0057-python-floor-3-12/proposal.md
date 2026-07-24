**Status:** proposed (owner-directed 2026-07-24: drop support for any Python version < 3.12).
Sequenced **after** 0056 — the migration is the first real customer of 0056's instruments
(the lock↔constraints checker audits the pin moves; the floors job proves the new floors).

# 0057 — Raise the Python floor to 3.12

**After:** 0056 · **Architecture:** n/a (platform/support policy; no `icon_sc.*` API change) · **Policies:** `policies/verification-gates.md` (baselines), `policies/coding-conventions.md` (target version)

## Goal

Raise `requires-python` from `>=3.10` to `>=3.12` across the workspace root
(`>=3.12,<3.15` — the upper bound stays gt4py-1.1.10-derived) and all three packages;
migrate CI, docs, tooling configuration, the lockfile, and the affected pins/floors to a
3.12-only world — every version move made explicitly, as a registered trunk decision,
under 0056's checker.

## Why

Owner decision (2026-07-24), and the timing is right on the merits: CPython 3.10 reaches
end-of-life 2026-10; the lock's Python forks (jax, sphinx, myst-parser, docutils, numpy,
scipy each resolved 2–3× across `python_full_version` splits) collapse to a single
resolution per package; ruff/mypy targets move to `py312`/`3.12` unlocking modern syntax
(PEP 695 type parameters, `Self` without gymnastics); and the 3.12 story stops being the
half-tested secondary environment 0056 has to warn about — it becomes the only story.

## Consequence inventory (established 2026-07-24; the spec firms each item)

1. **Metadata:** root `requires-python = ">=3.10,<3.15"` → `">=3.12,<3.15"`; each package
   `>=3.10` → `>=3.12`. A published-compatibility-claim change on all three distributions —
   frozen-interface-class, TD-signed.
2. **The lock regenerates and its ≥3.11 forks become the only resolutions** (snapshot per
   0056 §Problem Gap 1, dated 2026-07-24 — re-verify at spec time rather than trusting
   either document's copy). The dev environment moves to jax 0.10.2, sphinx 9.1.0,
   myst-parser 5.1.0 and docutils 0.22.4 — each contradicting a current `cpu-ci.txt` pin
   (jax==0.6.2, sphinx==8.1.3, myst-parser==4.0.1, docutils==0.21.2) — and numpy moves
   2.2.6 → 2.4.6, which has **no** pin: that move is governed by item 7's fp-risk
   protocol, not by a pin decision. **Each of the four pin contradictions needs an
   explicit trunk decision:** bump the pin to the 3.12-resolved version (and test it), or
   constrain the lock down to the pin. TD-27.2 is a single row deciding sphinx **and**
   myst-parser **and** docutils **and** furo plus the dev-group floors; the migration
   touches only the first three, so it gets a **partial** supersession — new TD rows for
   the sphinx/myst/docutils decisions with a register annotation on TD-27.2, while the
   furo pin (single-resolution 2025.12.19, unmoved by the floor) and the dev-group floors
   remain governed by it — never a wholesale `superseded(…)` that would orphan the live
   furo decision. 0056's checker is the audit: green before the migration, every
   divergence during it resolved by a registered decision, green after with zero new
   exemptions.
3. **This locked-3.12 combination has never run in CI.** The constraints matrix proved the
   *pinned* set on 3.12; the *locked* set on 3.12 (jax 0.10.2, sphinx 9.x, numpy 2.4.6) is
   unexercised. The full gate battery — including the data partitions — must pass under it
   before merge.
4. **Floors move where cp312 wheels demand it:** `numpy>=1.23.3` → `>=1.26` (1.26.0 is the
   first numpy with 3.12 wheels); `cftime` and `netcdf4` floors rise to their first
   cp312-wheel releases (≈1.6.3 / ≈1.6.5 — exact values verified at spec time). Pure-Python
   floors (`xarray>=2024.1`, `pint>=0.23`, `array-api-compat>=1.4`) and `cffi>=1.16`
   (3.12-capable) can stand. 0056's floors job then runs on 3.12 against the new floors —
   the proof the bumped claims are real.
5. **CI/docs:** every workflow currently requesting Python 3.10 (`lint.yml`,
   `test-cpu.yml` locked / examples / core-standalone, `test-gpu.yml`, `test-mpi.yml`,
   `docs.yml`) moves to 3.12 — `lint.yml` included: it runs `uv sync --locked`, which
   errors outright once `requires-python` excludes its interpreter, and it hosts 0056's
   pin checker;
   the constraints matrix `["3.10","3.12"]` → `["3.12", <newest supported>]` (decision
   point below). The docs build's sphinx follows the decision in item 2.
6. **Tooling config:** ruff `target-version = "py310"` → `"py312"`; mypy
   `python_version = "3.10"` → `"3.12"`; 0056's `# check-env:` headers move to the new
   matrix; the checker's `tomli` fallback becomes dead (tomllib is stdlib ≥3.11) and is
   removed.
7. **Numerical risk, named up front:** the locked numpy moves 2.2.6 → 2.4.6. This corpus is
   ULP-sensitive (the AVX-512 SIMD-dispatch episode, issue #11); a numpy bump can perturb
   fp goldens even with no tolerance or reduction-order change anywhere. Any golden that
   moves is investigated under the no-tolerance-creep rule — a divergence is a finding to
   root-cause (dispatch path? algorithm change upstream?), never a tolerance to widen.

## Sequencing

0056 lands first. Rationale: the migration moves pins and the lock — precisely the changes
0056 makes mechanically visible; running it without the checker reproduces the silent-drift
pattern 0056 exists to end, and running the floors job before the floors move would test
bounds this unit is about to change. The one-PR-per-unit rule holds: 0056's PR is
version-neutral; this unit's PR carries every version move, each tied to its TD row.

## In scope (when assigned)

Items 1–6 above; the TD set for the pin moves (including TD-27.2 supersession); the full
gate run under the 3.12 locked environment with baselines updated
(`policies/verification-gates.md` keep-current rule); `envs/` and README Python-version
mentions swept.

## Out of scope

- gt4py/icon4py pin changes (the pair stays 1.1.10/0.2.0 — nothing about the Python floor
  forces it, and it remains a separate trunk decision).
- The upper bound (`<3.15`, gt4py-derived) and any GPU-runner work (0020).
- Adding a 3.13/3.14 support claim beyond what the chosen CI matrix actually tests.

## Frozen interfaces

The `requires-python` bounds on the three published packages are the frozen-interface-class
change this unit exists to make; no `icon_sc.*` signature changes. (Restated at spec time.)

## Acceptance sketch (firmed at spec time)

1. Full gate battery green on the regenerated 3.12 lock, data partitions included; counts
   reconciled against the baseline table; any fp-golden movement root-caused (item 7).
2. 0056 checker green with **zero new exemptions**: every pin either bumped by TD or the
   lock constrained to it — no divergence parked.
3. 0056 floors job green on 3.12 with the new floors; the resolved floor versions echoed in
   the job log equal the declared floors.
4. `pip install` metadata of all three packages refuses py3.11 and accepts py3.12
   (spot-checked in CI).
5. Every version move in the PR maps to a `TD-PENDING`/`REGISTRY.md` §3 row; TD-27.2
   partially superseded per item 2 (sphinx/myst/docutils rows with a register annotation;
   furo and the dev-group floors stay governed by it), never overwritten or
   wholesale-superseded.

## Decision points for the trunk

- **D1 — pin strategy for the collapsing forks** (item 2): bump pins to the 3.12-resolved
  versions (recommended — they become the tested reality; keeping jax 0.6.2 on a 3.12-only
  project means constraining the lock down to a version chosen for a Python version we no
  longer support) vs constrain the lock down to today's pins.
- **D2 — CI Python matrix**: `["3.12"]` alone vs `["3.12","3.14"]` (recommended: keep a
  two-point matrix; the second point is the forward-compatibility canary the 3.10/3.12
  matrix used to provide).
- **D3 — timing**: immediately after 0056 merges (recommended; 3.10 EOL is 2026-10) vs
  batched with the 0020 GPU work.

## Residual risk

- *The unexercised locked-3.12 stack fails the gate* (jax 0.10.2 or sphinx 9.x break
  something real). That is the migration doing its job — the failure surfaces in this
  unit's PR, not on a user's machine; fallback is D1's constrain-down alternative for the
  offending package, recorded as a TD.
- *fp-golden drift from numpy 2.4.6* (item 7): root-cause protocol, no tolerance creep;
  worst case the goldens are regenerated under a TD with the old/new values recorded — a
  decision, not a quiet re-baseline.
- *A floor with no cp312 wheel and no working build path* — then the floor rises further
  than sketched, which is a smaller compatibility claim, honestly made.
