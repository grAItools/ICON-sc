# Independent review: retire `constraints/` (received 2026-07-24, verbatim)

Provenance: written by an independent coding agent reviewing the same question
(why does `constraints/` exist; is it redundant with `uv.lock` + PEP 735 + uv
resolution strategies). Preserved verbatim as the counter-proposal evaluated in
`../proposal.md` §Alternatives. Its factual claims are checked there; this copy
exists so the evaluation is verifiable. Note: its `TD-54.x` ids collide with work
unit 0054's existing register rows and would be renumbered under this unit's
origin (`TD-56.x`) were any of them adopted.

---

## 0. Executive summary

`constraints/` (two files today — `cpu-ci.txt`, `gpu-cuda12.txt`) was set up by work unit
0001 as the pinned-working-set store, with `pyproject.toml:1-2` codifying the split
"pins live in `constraints/`; packages declare lower bounds only." The question raised in
review: does it still earn its place now that `uv.lock` is committed and uv exposes
per-strategy resolution and lockfile export?

**Verdict: for resolution and testing the files are largely redundant, and one function
they were assumed to provide — testing the declared lower bounds — they do not provide at
all.** Every job maps to a uv-native mechanism (§2). Two residual, non-redundant reasons
to keep them exist (§3), both *governance/ergonomic*, not *resolution*, and both
relocatable. The declared `>=` floors are currently unverified by any CI path (§4); the
correct tool is `--resolution lowest-direct`, which is additive to — not provided by —
`constraints/`.

Recommendation: retire the hand-maintained `constraints/*.txt`, make `uv.lock` the single
blessed CPU/GPU resolution, add a `lowest-direct` floors job, and *generate* any
plain-text per-target pin file with `uv export` rather than hand-maintaining it — relocating
the pin-change trunk boundary to `uv.lock` + `references/lock.toml`. Two trunk decisions in
§8 (TD-54.1 floors testing; TD-54.2 retire `constraints/`). Migration sizing in §7: small
(~2 CI jobs, 3 files removed, one AGENTS.md hard-rule reword, `references/lock.toml` ledger
note) — no pin moves, so `uv.lock` and every registry `(name, version)` stay byte-identical.

## 1. What `constraints/` does today

Inventory (`da53d96`):

- `constraints/cpu-ci.txt` — pins the trunk pair `gt4py==1.1.10`, `icon4py-*==0.2.0`,
  plus `jax==0.6.2`, `icon-grid-generator==0.3.2`, and the docs stack (`sphinx==8.1.3`,
  `myst-parser==4.0.1`, `furo==2025.12.19`, `docutils==0.21.2`).
- `constraints/gpu-cuda12.txt` — the same pair plus `cupy-cuda12x==13.6.0`.
- `constraints/README.md` — "packages declare lower bounds; these files pin exact working
  sets. Changing a pin is a trunk decision."

The **only** live consumer is the `constraints` job in `.github/workflows/test-cpu.yml:22-44`:
`uv pip install -e … -c constraints/cpu-ci.txt` across a Python 3.10/3.12 matrix, then the
acceptance-5 `import icon4py.model.common` and pytest. `gpu-cuda12.txt` is referenced only
in a *comment* in `test-gpu.yml:3` (the GPU workflow is still a skeleton). The other
test-cpu jobs — `locked` (`uv sync --locked`), `examples-smoke`, `core-standalone` — do
**not** read `constraints/`. `tools/README.md` advertises a `constraints_update.py`
regenerator, but that tool **does not exist yet** (`tools/` has `names_audit`, `run_gate`,
`spec_freeze_guard` only) — it is a planned S01 follow-up (report-0001 §Follow-ups).

**What the constraints job actually resolves.** A `-c` file only *bounds* the packages it
names. `cpu-ci.txt` pins the trunk pair but says nothing about `numpy`, `xarray`, `pint`,
`cftime`, `netcdf4`, `array-api-compat`, `cffi` — so those float to their **newest**
compatible version (default = highest). The job therefore tests "trunk pair frozen +
ordinary stack newest," which is *not* the lock, and — critically — is the opposite of the
packages' declared `>=` floors. For the trunk pair the floor `>=0.2.0` and the pin `==0.2.0`
are the same point, so nothing there is a range to test; for everything else the floors go
untested (§4).

## 2. Capability mapping — every job has a uv-native mechanism

| Purpose | uv-native mechanism (0.11.6, verified) | Needs `constraints/`? |
|---|---|---|
| Blessed "highest" CPU resolution | `uv sync --locked` (already the `locked` job) | No |
| Blessed GPU/CUDA resolution | `uv sync --locked --extra gpu` — `cupy-cuda12x` is already in `uv.lock` under `marker = "extra == 'gpu'"` (`uv.lock:2178`) | No |
| Multi-Python (3.10/3.12) | matrix `uv sync --locked` (the lock is universal across markers) — no coverage lost | No |
| Test declared `>=` floors | `uv pip install --resolution lowest-direct -e packages/…` (or a committed `uv pip compile --resolution lowest-direct` output synced with `--locked`) | No — a *new* job, not a constraints file (§4) |
| Per-target plain-text pin file (non-uv consumer: spack/pixi/pip) | `uv export --format requirements.txt [--extra gpu] --no-emit-project` — generated in CI, not hand-maintained | No — it is *derived from* `uv.lock` |

The last row is the crux of the original observation. `uv export` re-emits `uv.lock` as a
pip-consumable pinned file; the pinned lines in `cpu-ci.txt` (`gt4py==1.1.10`,
`icon4py-*==0.2.0`, …) are already present in `uv.lock` and would be reproduced verbatim.
**`cpu-ci.txt` is, functionally, a hand-maintained `uv export` of a curated subset.** The
GPU set is one `uv export --extra gpu` away, because `cupy` is already locked under the
`gpu` extra.

## 3. What does NOT fall out of uv-native (the honest residuals)

Being scrupulous, two things do not regenerate automatically — and note both are
*documentation/governance* functions, not *resolution* ones:

1. **A human-reviewable pin-governance artifact.** `uv.lock` is 1.18 MB of machine output;
   "did the gt4py pin change?" is not reviewable in that diff. A 6-line commented file with
   rationale is. This is real — but it is **already half-relocated**: `references/lock.toml`
   is the append-only provenance ledger that records the *why* of each pin (report-0001
   §Pin decision writes the icon4py-0.2.0 rationale there). So the "why" has a home
   (`lock.toml`) and the "exact set" has a home (`uv.lock`); `constraints/` sits between two
   homes that each already exist. The governance boundary can be relocated: pin the trunk
   pair with a lock-time posture (the floors already declare `>=0.2.0`; the *upper* side is
   the lock) and keep the rationale + "changing a pin is a trunk decision" rule pointing at
   `lock.toml`.

2. **One resolution the lock cannot simultaneously hold.** A single `uv.lock` is *one*
   resolution strategy (extras/groups are multiplexed via markers, but strategy is not). It
   cannot be highest *and* lowest-direct *and* "pair-frozen-stack-floating" at once. The
   constraints job tests that third resolution — a mild forward-drift signal (does the frozen
   pair still work against a fresh newest ordinary stack?). It is dubious to want (flaky by
   construction; drifts with PyPI) and, if wanted, is better expressed as a scheduled
   `uv lock --upgrade` dry-run than as a bespoke text file.

Neither residual is a *resolution capability* uv lacks; both are conveniences, and both are
relocatable. The case *for keeping* `constraints/` therefore reduces to "a small curated
governance file is nicer to review than a lock diff" plus "a future non-uv HPC consumer will
want a plain-text pin file" — and the HPC story is still aspirational (`envs/README.md`: the
spack/pixi target is not exercised yet), which if anything weakens the keep case.

## 4. The floors gap — nothing tests the declared lower bounds

The packages declare floors the project implicitly promises to support:

```
icon-sc-core:  numpy>=1.23.3  xarray>=2024.1  pint>=0.23  cftime>=1.6  netcdf4>=1.6
icon-sc-icon:  array-api-compat>=1.4  numpy>=1.23.3  netcdf4>=1.6
icon-sc-bridges: cffi>=1.16
```

`--resolution lowest`/`lowest-direct` appears **nowhere** in the repo (verified by grep over
`.github/`, `pyproject.toml`, `packages/*/pyproject.toml`, `tools/`, `development/policies/`).
No CI path installs these deps at their floors — `locked` uses the lock (highest-ish),
`constraints` floats them to newest. **The floors are documentary and unverified today.**

The correct tool is **`lowest-direct`** (not `lowest`): `lowest` drives *transitive* deps to
their minimums too, routinely producing ancient uninstallable combinations and false
failures; `lowest-direct` pins *direct* deps to their declared floors and resolves transitives
normally — the honest "are my `>=` claims real?" check. It targets exactly the ordinary stack
above; the trunk pair (floor == pin, a single point) is naturally excluded by continuing to
constrain it to `==` during the lowering. Two known frictions: (a) `prerelease = "allow"`
(gt4py → `dace>=2.0.0a3`) must stay on for the floors resolve; (b) it is a *separate*
resolution from the committed lock — either an unlocked `uv pip install --resolution
lowest-direct`, or a committed `uv pip compile --resolution lowest-direct` output synced with
`--locked` in its own job (the reproducible variant, and the one that ties back to the
lock-first direction of this proposal).

This gap is the strongest reason the change is worth making now: retiring `constraints/`
without adding a floors job would leave floor-testing exactly where it is (nowhere); the two
moves belong in one work unit.

## 5. Proposed target design

1. **`uv.lock` is the single blessed resolution** for CPU and GPU. The `locked` job stays;
   add a `--extra gpu` locked leg to the GPU workflow when the device runner lands. Matrix
   `uv sync --locked` over 3.10/3.12 to preserve the multi-Python check the constraints job
   provided.
2. **Add a `floors` job**: `uv pip install --resolution lowest-direct -e packages/icon-sc-core
   -e packages/icon-sc-icon -e packages/icon-sc-bridges --prerelease=allow` (trunk pair held
   at `==` via a tiny inline constraint or `--constraint` on just those lines), then the
   acceptance-5 import + `pytest -m "not gpu and not mpi"`. This is the only genuinely new
   coverage.
3. **Delete `constraints/`** (`cpu-ci.txt`, `gpu-cuda12.txt`, `README.md`). Replace the
   `constraints` job with the `floors` job (2). Drop the `test-gpu.yml:3` comment reference.
4. **Plain-text pin files become generated, not stored.** If/when a spack/pixi/HPC consumer
   needs one, CI emits it with `uv export --format requirements.txt [--extra gpu]
   --no-emit-project -o …` as a build artifact — never hand-maintained, never drifting from
   the lock. The planned `tools/constraints_update.py` is obviated (it would have
   hand-regenerated what `uv export` emits).
5. **Relocate the pin-governance boundary.** The AGENTS.md hard rule "gt4py/icon4py pins are
   set in work unit 001's `constraints/`; changing them is a trunk decision" is reworded to
   point at `uv.lock` + `references/lock.toml`: a pin change is a `uv.lock` diff whose
   rationale is recorded as a new `lock.toml` ledger entry and signed off as a TD. The
   `pyproject.toml:1-2` "pins live in `constraints/`" comment is updated likewise.

## 6. What stays true (no regression)

- The "packages declare lower bounds only" discipline is *unchanged* — it is now actually
  enforced (job 2) instead of asserted.
- The trunk pair is still pinned; the pin just lives in `uv.lock` (its blessed upper) +
  `lock.toml` (its rationale) instead of a third file that duplicated the lock.
- No dependency version moves: `uv.lock` and the registry `(name, version)` set are
  byte-identical before/after (same class of no-op as TD-53.2's rename, which explicitly
  left `constraints/` untouched precisely because pins did not move).
- import-linter, mypy, ruff, the datatest/gridgen extras, and every non-`constraints` CI job
  are untouched.

## 7. Migration sizing

Small — work-unit scale well below 0035/0050. Surfaces the migration must carry:

- `.github/workflows/test-cpu.yml`: replace the `constraints` job with the `floors` job
  (~10 lines); optionally matrix `locked` over 3.10/3.12.
- `.github/workflows/test-gpu.yml`: drop the line-3 `constraints/gpu-cuda12.txt` comment;
  reference the `--extra gpu` locked leg instead.
- Remove `constraints/` (3 files).
- `AGENTS.md` hard-rule reword (trunk-gated edit — part of TD-54.2).
- `pyproject.toml:1-2` + `pyproject.toml:8` comment rewords (the "constraints/README.md"
  cross-reference).
- `constraints/README.md`, `tools/README.md`, `envs/README.md` cross-references swept.
- `references/lock.toml`: append a ledger entry recording the governance relocation (the
  pin values are unchanged; the entry records *where the boundary now lives*).
- One new `TD-PENDING` pair → two `REGISTRY.md` §3 rows (added with the executing work unit's
  merge).

## 8. Decision points for the owner

TD-PENDING: TD-54.1 — Adopt `--resolution lowest-direct` floors testing as a CI job (the
declared `>=` bounds on numpy/xarray/pint/cftime/netcdf4/array-api-compat/cffi are currently
unverified); this commits the project to supporting those floors. Alternative: declare the
floors advisory and drop them to `==`-adjacent documentation.

TD-PENDING: TD-54.2 — Retire the hand-maintained `constraints/*.txt`; make `uv.lock` the
single blessed CPU/GPU resolution, generate any plain-text per-target pin file via
`uv export`, and relocate the "changing a pin is a trunk decision" boundary from
`constraints/` to `uv.lock` + `references/lock.toml` (rewording the AGENTS.md hard rule and
`pyproject.toml:1-2`). Alternative: keep `constraints/` as the curated governance artifact
and accept the duplication with `uv.lock`.

Finer sub-questions folded into the two TDs, for the owner to steer:

1. **Floors job resolution mode**: on-the-fly `uv pip install --resolution lowest-direct`
   (simplest) vs a committed `uv pip compile --resolution lowest-direct` lock synced with
   `--locked` (reproducible, lock-consistent). Recommend the committed variant.
2. **GPU plain-text file**: generate-on-demand via `uv export --extra gpu` (recommended) vs
   retain a hand-maintained `gpu-cuda12.txt` until the HPC target is actually exercised.
3. **Governance home**: `references/lock.toml` as the sole rationale ledger (recommended,
   it already holds the 0001 pin rationale) vs a slimmed `constraints/PINS.md` kept purely as
   a review surface with no CI role.
