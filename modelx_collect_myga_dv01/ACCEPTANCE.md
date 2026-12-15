# Acceptance: MYGA collect() DV01, three annual dates

## Implemented scope

Uses the latest single-loop-parameter proposal as the runtime starting point.
Both projections use the same ordinary `new_space` plus `collect_over` and
`collect_outputs` API. Actual horizon: **36 months**. Annual valuation dates:
**0, 12, 24**. Each of the 24 portfolio valuations (3 base + 21 shocked) returns
PV and **all 480 inner monthly cashflows unconditionally**. CS01 rediscounts
only the base cashflows. Native modelx only.

## Numerical acceptance

Compared with the first three years of the saved earlier full-run reference:

| Quantity | Values compared | Maximum absolute difference |
|---|---:|---:|
| Base liability PV | 3 | **0 (exact)** |
| DV01 | 3 x 7 | **0 (exact)** |
| CS01 | 3 x 7 | **0 (exact)** |
| Base-valuation monthly cashflows | 3 x 480 | **0 (exact)** |
| Actual monthly cashflows | 36 | **0 (exact)** |
| Annual state components | 3 x 7 x 9 | **0 (exact)** |

| Valuation month | Base liability PV | 5Y DV01 | 5Y CS01 |
|---:|---:|---:|---:|
| 0 | -2442.750427105202 | 284.450937239977 | 270.681186528323 |
| 12 | 646967.325029951055 | 153.538926910143 | 161.286306954222 |
| 24 | 620590.287672247970 | 37.659613344353 | 44.802533154609 |

The actual cashflows/states and all seven ordinary year-2 policy valuations were
also checked against direct `Actual(policy_id)` / `Valuation(24, policy_id, -1)`
calls, independently of collection, with exact agreement. A normally accessed
persistent ItemSpace remains the same object after collection.

The original 10-year run was **not** rerun. In particular, the year-4 5Y diagnostic
is outside the requested three-date scope. Its corrected forward-rate formula
is retained unchanged, not replaced with a different shock convention.

## Lifetime and dependencies

For the main three-date run, instrumentation recorded:

- **7 Actual and 168 Valuation** temporary policy ItemSpaces created.
- **At most one active temporary ItemSpace** at a time in this example.
- Previous policy interfaces are invalid before the next policy is created.
- After calculation: zero ordinary/named ItemSpaces, dynamic-cache entries, or
  dynamic-subspace registrations in either calculation Space.
- Retained collection caches: **1 Actual and 24 Valuation** results.
- Up to **25,418 policy Cell values** were active in one policy calculation;
  those working caches are deleted rather than accumulating over policies.

The actual output retains only individual states and aggregate cashflows.
Valuation retains only portfolio sums. It does not retain individual policy
cashflow output dictionaries. Prepared input arrays, retained output data and
the ordinary modelx dependency graph still occupy memory; no claim is made of
constant total RAM or immediate RSS return to the operating system.

Changing a real scenario spread Reference invalidates Actual, Valuation and
cached downstream Outer Cells. Recalculation produces the updated starting
states and PV. Editing an Actual policy formula also invalidates both collection
levels. Tests additionally cover a dependency used only by an earlier, already
deleted policy, output-formula changes, derived-template changes, default
argument changes, explicit cache clearing and failure cleanup.

## Issues found and fixed

The prior minimal collector could return stale values after policy/output Cell
formula edits, because the ordinary mutation mechanism had no live ItemSpaces
left to invalidate. The collector now remembers template IDs (not trees) and
participates in the existing ItemSpace invalidation policy. Parameter-formula
changes and explicit `clear_all()` also update/clear collection state.
A missing inspection interface on the collection node was also fixed, so
ordinary downstream `preds()` / `precedents()` / `succs()` can display and
traverse the contracted dependencies.

Cached calls previously re-ran `inspect.Signature.bind` and `apply_defaults` on
every access. A common all-positional shortcut now reuses a precomputed binding
layout. Keywords, arity errors and defaults are regression-tested. Cached calls
still go through the executor and create normal downstream dependency edges.

## Cached retrieval measurements

Same-process microbenchmark, minimum of five repeats of 10,000 external calls;
only old/new key binding is switched. These are local engineering measurements,
not a portable performance guarantee or a whole-model speedup.

| Cached call | Previous binding | New binding |
|---|---:|---:|
| `Actual.collect()` | 1.604 us | 0.390 us |
| `Valuation.collect(0, -1)` | 2.390 us | 0.449 us |

Ordinary cached `Outer.base_liability_pv(0)`: 0.369 us.
The instrumented three-date calculation took 57.20 seconds in this run;
that is an observation, not a before/after throughput comparison.

## Tests

- Complete modelx core: **969 passed, 2 skipped**, including **19 collection tests**.
- MYGA integration: **4 passed**.
- Three-date numerical/lifetime/direct-call/invalidation runner: **passed**.
- Previous original-lifelib MYGA demonstration: **passed** for all seven points.
- Ordinary export/serialization regressions: **367 passed, 3 skipped**. The
  external lifelib-catalog export module is explicitly excluded; this verifies
  ordinary existing behavior, not export of the new `collect()` declaration.

Logs and JSON reports are in `evidence/`. Python 3.13.5; see `environment.json`
for exact installed library versions.

## Source scope

Modelx source changes against the originally supplied snapshot are limited to
`core/api.py`, `core/parent.py`, `core/space.py`, the new `core/collect.py`,
`core/itemspaces.py`, and `tests/core/space/test_collect.py`.

No exporter, serializer or modelx-cython code is changed. Serialization of the
collection declaration, exported-Python collect execution, hybrid/full Cython
execution, parallelism and native scratch reuse remain out of scope.

Policy and retained curve/data helper function ASTs are identical to the earlier
DV01 example; obsolete builder wrappers were omitted. Input CSVs used by those
helpers are byte-identical to the earlier reference. See `PROVENANCE.md` and
`evidence/retained_formula_audit.json`.

## Final package verification

The full three-date runner was rerun from a clean extraction of the package.
Numerical, lifetime, direct-call, reference/formula invalidation and dependency-
node inspection checks passed again. Packaged source files were verified
byte-identical to this tested extraction; only evidence/docs/checksums were
refreshed afterwards. The full patch reapplies to the original snapshot and
passes all 19 collection tests there; the incremental patch also applies cleanly.
