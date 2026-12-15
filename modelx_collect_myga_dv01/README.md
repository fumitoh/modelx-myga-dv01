# modelx collect(): MYGA DV01 example, three annual dates

Native-modelx proposal for issue #276. Start with `github_comment.md` for the
proposal, `example/dv01/model.py` for the assembly, and `ACCEPTANCE.md` for results.

The attachment includes the modelx snapshot with the proposal applied, a patch
against the original supplied modelx snapshot, the earlier MYGA numerical helpers
and policy formulas, the original lifelib CSVs/model, and reproducible checks.
No compiler or Python-export implementation is changed.

## Run

Use Python 3.10 or later for this example (tested with Python 3.13.5):

```bash
python -m pip install -r requirements.txt
python example/run_myga_dv01.py
```

The runner explicitly imports the bundled modelx source. It computes **only three
outer valuation dates: months 0, 12, 24**. It writes numerical results and diagnostics
to `evidence/dv01/`. There are no network calls or compiler dependencies at run time.
The precomputed evidence is included; rerunning replaces it with local measurements.

```bash
# Runtime regression tests (19 collect-specific tests, included in core)
PYTHONPATH=modelx-main python -m pytest -q modelx-main/modelx/tests/core

# Focused MYGA integration tests
python -m pytest -q example/dv01/test_model.py

# Previous original-lifelib demonstration remains available
python example/myga_collect_demo.py
```

On Windows, set `PYTHONPATH` using the shell's environment-variable syntax, or
install the bundled source with `python -m pip install -e modelx-main` first.

## Example structure

```text
ScenarioInputs                    existing numeric input/curve preparation
Actual(policy_id)                 independent 36-month actual projection
    collect().individual[id].state[month]  at months 0, 12, 24
    collect().sum.net_cf[month]            months 0..35
Valuation(valuation_month, policy_id, shock=-1)
    starting state <- Actual.collect().individual[id].state[valuation_month]
    collect(valuation_month, shock).sum.liability_pv
    collect(valuation_month, shock).sum.net_cf[month]  480 monthly outputs
Outer                             ordinary downstream modelx Cells
    actual_cf(t), base_liability_pv(y), dv01(y, key), cs01(y, key)
```

`Actual` and `Valuation` declare `collect_over={"policy_id": policy_ids}`.
`policy_ids` is a normal live Reference, derived from the input table, with the
original identifiers **1..7**, not zero-based array positions. The declaration
binds that Reference by object identity; there is no textual domain-name lookup.

`collect_outputs` runs as an ordinary zero-argument Cell in the temporary
ItemSpace. It returns optional `individual` and `sum` sections. Each policy tree
is deleted after its declared results are detached/accumulated. Ordinary
`Actual(3)` and `Valuation(24, 3, -1)` calls continue to create persistent,
traceable ItemSpaces; collection does not reuse or delete those instances.

The individual-result key contains only the loop parameter, never the remaining
parameters supplied to `collect(...)`. Sum-only valuation results do not retain
policy-output lists. Both PV and all 480 cashflow values are collected for **every**
base and shocked valuation; no conditional output elimination is implemented.

## Scenario and risk conventions retained from the earlier example

The original ten-year exogenous scenario is retained, not compressed into three
years: flat sovereign curves at 1%, 2%, 3%, ... and crediting spreads increasing
from 50 to 150 basis points over annual dates 0..9. The actual projection uses
only the first 36 monthly observations, with the earlier annual-to-monthly
interpolation unchanged. Each inner valuation sees only its current annual curve
and current spread; projected rates are forwards implied by that curve.

Seven triangular +1 bp key-rate shocks are applied at 1, 2, 3, 5, 10, 15 and 20
**years of tenor**. DV01 is base liability PV minus the fully rerun shocked PV.
CS01 changes only discounting of base cashflows. The corrected forward-yield
shock construction from the earlier example is unchanged.

The 480-month inner horizon is unchanged. Only the actual projection and number
of outer valuation dates are shortened. Months 36..119 of the actual projection
and outer years 3..9 are not evaluated. In particular, the year-4 diagnostic is
not rerun in this three-date package.

This is not a full endogenous asset-liability simulation. It illustrates how
portfolio outputs and per-policy states can feed ordinary outer modelx logic
without vectorizing recursive policy formulas. NumPy/pandas remain in the
existing input preparation, state-array representation and validation; this is
not a claim that they are absent from the application.

## Runtime fixes made while exercising the example

1. All-positional cached collection calls use a precomputed signature/default
   shortcut. Keyword calls and invalid arities retain normal signature binding.
   Every call still passes through the modelx executor, including a cache hit,
   so downstream dependency edges are recorded normally.
2. A collection records a small set of template IDs, not its discarded policy
   trees. The existing ItemSpace mutation mechanism uses these IDs to invalidate
   collected results after policy/output formula or template edits. This fixes
   stale collection caches after formula changes.
3. Collection nodes now expose a small callable inspection view, so ordinary
   `preds()` / `precedents()` / `succs()` display and traversal work.
4. Parameter-formula/default changes and explicit `Space.clear_all()` now refresh
   the collection signature or clear its cached result and downstream nodes.

Native policy/helper arithmetic is unchanged. `evidence/retained_formula_audit.json`
checks function AST identity against the earlier example.

## Scope and limitations

No `model.export` support for the new declaration, modelx-cython lowering,
parallelism, native scratch reuse, or collection-declaration serialization is
added. Ordinary export/serialization regression tests still pass.

Only one parameter is collected. Domains must be finite, ordered, nonempty,
re-iterable and contain unique hashable coordinates. Output mode/key structure
must be stable across policies. Modelx invalidation follows traced dependencies;
in-place mutation of an array/dict is not automatically observable. Reassign the
corresponding Reference or clear caches. Unhashable call arguments are
identity-keyed (the example's public collection arguments are integers).

Individual snapshots, portfolio sums, prepared scenario input arrays and the
ordinary outer graph remain cached. The RAM-saving claim concerns **temporary
policy calculation trees**, not constant total process memory. Python's allocator
need not return released memory to the operating system immediately.

## Package contents

- `github_comment.md`: raw Markdown for the discussion.
- `modelx-main/`: supplied modelx baseline plus the runtime/API patch and tests.
- `patch/modelx_collect_proposal.patch`: full modelx-only patch against baseline.
- `patch/runtime_since_single_loop.patch`: incremental runtime/test patch.
- `example/dv01/`: migrated MYGA assembly, retained policy/curve helpers, tests,
  and three-date fixtures derived from the earlier full-run reference.
- `example/run_myga_dv01.py`: numerical, lifetime, direct-call, invalidation and
  cached-call validation.
- `example/fixed_deferred_annuity/`: unchanged original lifelib model/inputs.
- `evidence/`: actual test logs, numerical arrays and measurements.
- `BASELINE.md`, `PROVENANCE.md`: source and fixture provenance.
- `SHA256SUMS.txt`: checksums for the final package contents.
