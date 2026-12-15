I tried this on a small nested-valuation example based on lifelib's MYGA model. An independent actual projection rolls seven policies forward for 36 months. At months 0, 12 and 24, the resulting policy states feed a base liability valuation and seven key-rate-shocked valuations for DV01. CS01 is calculated by rediscounting the base cashflows without changing them. Both the actual and inner projections use `collect()`; the inner valuation horizon remains 480 months.

Following your suggestion, I tried a smaller API based on ordinary Dynamic Spaces rather than a separate Isolated Space.

The idea is to make the policy loop and the values that cross the loop boundary explicit in the `new_space` declaration, while leaving normal ItemSpace access unchanged.

For example, the actual projection retains individual policy states but only aggregate monthly cashflows. These are declaration excerpts; the input-resolution formulas and existing recursive policy Cells are in the attachment. `policy_ids` comes from the MYGA model-point table and is exposed as a normal Reference, rather than a hard-coded domain.

```python
Actual = model.new_space(
    "Actual",
    formula=actual_formula,  # actual_formula(policy_id)
    refs={
        # existing refs ...
        "policy_ids": policy_ids,
        "projection_months": tuple(range(36)),
        "snapshot_months": (0, 12, 24),
    },
    collect_over={
        "policy_id": policy_ids,
    },
    collect_outputs=lambda: {
        "individual": {
            "state": {
                t: policy_state(t)
                for t in snapshot_months
            },
        },
        "sum": {
            "net_cf": {
                t: net_cf(t)
                for t in projection_months
            },
        },
    },
)
```

`collect_outputs` is an ordinary modelx formula evaluated in the ItemSpace namespace. This means it can select specific values from parameterized Cells without introducing any special extraction functions. For example, only the policy states at months 0, 12 and 24 are retained, rather than the full policy calculation.

The two sections specify how the selected values cross the policy boundary:

- `individual` retains the value for every policy;
- `sum` adds the value to a running portfolio total, so the individual policy values do not need to be retained for that output.

Either section can be omitted. An output can also appear in both when both policy-level and portfolio-level results are needed.

Normal access remains unchanged:

```python
Actual(3).net_cf(1)
```

The optional RAM-saving path is explicit:

```python
actual = Actual.collect()
actual.individual[3].state[24]
actual.sum.net_cf[1]
```

If the Dynamic Space has additional parameters besides the parameter being looped over, those parameters remain arguments to `collect()`.

For example, the inner valuation has `valuation_month`, `policy_id` and `shock` parameters:

```python
Valuation = model.new_space(
    "Valuation",
    formula=valuation_formula,  # valuation_formula(valuation_month, policy_id, shock=-1)
    refs={
        # existing refs, including Actual ...
        "policy_ids": policy_ids,
        "projection_months": tuple(range(480)),
    },
    collect_over={
        "policy_id": policy_ids,
    },
    collect_outputs=lambda: {
        "sum": {
            "liability_pv": liability_pv(),
            "net_cf": {
                t: net_cf(t)
                for t in projection_months
            },
        },
    },
)
```

The ordinary `valuation_formula` resolves the current market inputs and obtains the policy's starting state from:

```python
Actual.collect().individual[policy_id].state[valuation_month]
```

Normal access is:

```python
Valuation(24, 3, -1).liability_pv()
```

while the collected portfolio calculation is:

```python
result = Valuation.collect(24, -1)
result.sum.liability_pv
result.sum.net_cf[1]
```

Here `collect()` supplies `policy_id` from `policy_ids`, while `valuation_month` and `shock` remain normal Dynamic Space arguments. Conceptually, `collect()` has the same arguments as the Dynamic Space except for the single parameter declared in `collect_over`. That loop parameter is also the only key used under `result.individual`; the other Dynamic Space parameters are supplied through `collect()` and do not become result keys.

The inner valuation collects both PV and cashflows unconditionally, for base and shocked calls. There is no demand-based output elimination in this PoC.

Conceptually, `collect()` does:

```text
for policy_id in policy_ids:
    create temporary ItemSpace with the supplied arguments and policy_id
    evaluate collect_outputs()
    detach its returned values
    store any individual output under policy_id
    add sum values to the corresponding running totals
    delete the ItemSpace
```

The structure returned for each individual policy is preserved. For example, `Actual.collect().individual[3].state[24]` contains policy 3's state at month 24, while `Actual.collect().sum.net_cf[1]` is the portfolio cashflow at month 1.

The collected values can then be used directly by ordinary downstream modelx formulas. For example:

```python
def actual_cf(t):
    return Actual.collect().sum.net_cf[t]


def base_liability_pv(y):
    return Valuation.collect(y * 12, -1).sum.liability_pv


def dv01(y, key):
    return (
        base_liability_pv(y)
        - Valuation.collect(y * 12, key).sum.liability_pv
    )
```

So this does not require rewriting the liability model as NumPy/vectorized calculations. Each policy can remain an ordinary modelx ItemSpace with normal scalar/recursive formulas.

`collect()` only makes the portfolio loop and the small set of values crossing that loop explicit. The outer model can aggregate or otherwise use those collected values with normal Python/modelx formulas.

For an ALM model, for example, the aggregated liability cashflow for the current period can be passed to the asset-side calculation without vectorizing the underlying policy model. This example uses a prescribed market path, not endogenous asset-liability feedback; it does not parallelize across dependent time steps.

Dependency paths from deleted ItemSpaces are contracted onto the cached `collect()` result, so ordinary downstream modelx Cells still invalidate and recalculate when referenced inputs change. This also applies when the inner valuation depends on states returned by `Actual.collect()`.

I think this syntax could also give `modelx-cython` a useful optimization boundary. The compiler knows:

- the loop parameter and its domain;
- the remaining Dynamic Space parameters supplied to each run;
- exactly which values leave each policy calculation;
- which outputs need individual storage and which only need a reduction.

This means `collect()` could later be lowered to a native loop, reuse one worker/scratch allocation instead of creating/freeing a C ItemSpace for every policy, keep only running accumulators for `sum` outputs, and run independent policies in parallel where appropriate.

None of those `modelx-cython` changes are included in this PoC.

The attached package builds on the supplied `modelx-main` snapshot and applies the API to the earlier MYGA DV01 example. Only native modelx runtime/API support and the example assembly are changed; Python export and `modelx-cython` are untouched.

The modelx core tests pass (`969 passed, 2 skipped`). All three base PVs, all 21 DV01 and 21 CS01 values, actual and base-valuation cashflows, and annual policy states match the earlier reference exactly. Both projections leave no temporary ItemSpaces retained after `collect()`. The diagnostics also check formula/input invalidation and fast retrieval of cached collection results.
