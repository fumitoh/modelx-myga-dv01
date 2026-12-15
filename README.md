# MYGA DV01 example for modelx

A nested-valuation example built on lifelib's MYGA model. An actual projection rolls
seven policies forward for 36 months. At months 0, 12 and 24 each policy gets a base
liability valuation and seven key-rate-shocked valuations over 480 months, which gives
21 DV01s and 21 CS01s.

| Directory | What it holds |
|---|---|
| `modelx_collect_myga_dv01/` | The original package, unchanged. It uses the `collect()` prototype. |
| `nested/` | The same model with `Valuation` nested in `Actual`, in plain modelx. |

## The original package

`modelx_collect_myga_dv01/` is the content of `modelx_collect_myga_dv01_three_steps.zip`,
which alexeybaran attached to
[a comment on modelx issue 276](https://github.com/fumitoh/modelx/issues/276#issuecomment-5799076808)
on 2026-09-23. It is extracted without change: 687 files, and all 686 entries of its
own `SHA256SUMS.txt` verify. Its `README.md` and `ACCEPTANCE.md` describe it.

- `example/dv01/` is the model: `model.py` assembles it, `myga_policy.py` has the 58
  policy formulas, and `myga_krd.py` and `myga_portfolio.py` prepare the scenario and
  the inputs.
- `example/dv01/fixtures/earlier_three_years.npz` has the reference results.
- `modelx-main/` is a modelx 0.33.0 snapshot with the `collect()` prototype applied.
  The original model needs it.

Its Space tree is flat. `Valuation` is a sibling of `Actual` and gets each policy's
starting state from the results that `Actual.collect()` keeps:

```text
MYGACollectDV01
├── ScenarioInputs
├── Actual[policy_id]                                 collects over policy_id
├── Valuation[valuation_month, policy_id, shock=-1]   collects over policy_id
└── Outer
```

## The nested model

```text
MYGANestedDV01
├── ScenarioInputs                               as in the original
├── Actual[policy_id]                            36-month actual projection
│     the 58 policy Cells
│     results()                                  everything this policy hands over
│     └── Valuation[valuation_month, shock=-1]   480-month valuation of this policy
│           the 58 policy Cells
└── Outer
      portfolio()                                one visit per policy
      actual_cf(t), base_liability_pv(y), dv01(y, key), cs01(y, key), ...
```

- `Valuation` has no `policy_id` parameter. It takes the policy from the
  `Actual[policy_id]` that encloses it.
- A valuation reads its starting state from that enclosing ItemSpace,
  `policy_state(valuation_month)`. No state is kept from one policy for another.
- There is no `collect()`. `Actual.results()` returns one policy's cashflows and its
  24 liability PVs, and `Outer.portfolio()` adds them up over the policies.
- The scenario, the input preparation and the policy formulas are imported from
  `modelx_collect_myga_dv01/example/dv01/`.

| File | What it is |
|---|---|
| `nested/model_nested.py` | The nested model. Each ItemSpace gets its inputs as References that the Space formula returns, as in the original. It runs in modelx but not exported. |
| `nested/model_nested_export.py` | The nested model in a form that `model.export()` can run. |
| `nested/check_nested.py` | Runs either model and compares it with the reference results. |
| `nested/MYGANestedDV01/` | The model that `model_nested.py` builds, as modelx writes it. |
| `nested/MYGANestedDV01X/` | The model that `model_nested_export.py` builds, as modelx writes it. |
| `nested/write_models.py` | Builds the two models and writes them. |

### What the exportable form changes

The exporter of modelx 0.33.0 does not carry References that a Space formula returns,
so the export of `model_nested.py` fails at its first use with
`'_c_Actual' object has no attribute 'paths'`. In `model_nested_export.py` the Space
formulas return nothing, and each of those inputs is a Cells without parameters. A
formula calls it:

| In `myga_policy.py` | In the exportable model |
|---|---|
| `paths['redeclare'][j]` | `paths()['redeclare'][j]` |
| `model_point['gmir']` | `model_point()['gmir']` |
| `state[k]` | `state()[k]` |
| `spread` | `spread()` |
| `spread_path[t]` | `spread_path()[t]` |

This changes 29 of the 59 formulas, by inserting `()` in 50 places and nothing else.
The rewrite is applied to the source of `myga_policy.py` when the model is built, so
that file stays as it is.

### The written models

`nested/MYGANestedDV01/` and `nested/MYGANestedDV01X/` are the two models written with
`Model.write()`. Their Spaces and formulas can be read as files, and
`modelx.read_model()` opens them without the scripts that build them. From the root of
the repository:

```python
import sys
sys.path.insert(0, "modelx_collect_myga_dv01/modelx-main")   # or use an installed modelx
sys.path.insert(0, "modelx_collect_myga_dv01/example")       # the models unpickle functions of dv01
import modelx as mx

model = mx.read_model("nested/MYGANestedDV01")
print(model.Outer.dv01(0, 3))     # 284.45093723997707, the 5Y DV01 at month 0
```

- **One Reference differs from what the scripts build.** `build_model()` stores the
  directory of the input CSV files as an absolute path. In the written models
  `ScenarioInputs.reference_dir` is relative to the root of the repository, so run
  from there, or assign it after reading.
- **The models unpickle functions of the original package.** The data-preparation
  functions and `rediscount_liability` are References, which modelx pickles by
  reference, so `modelx_collect_myga_dv01/example` must be on `sys.path`.
- **Either modelx writes the same files.** The bundled snapshot and modelx `main` at
  commit `6b79bdb` wrote byte-identical models.

## Running

Python 3.10 or later with numpy, pandas, networkx, asttokens and libcst. The commands
run from the root of the repository. The first argument is a modelx source directory:
the bundled snapshot works, and so does a checkout of modelx `main`.

The nested model in modelx, with every ItemSpace held:

```bash
python nested/check_nested.py modelx_collect_myga_dv01/modelx-main modelx_collect_myga_dv01/example
```

The same, one policy at a time, deleting each policy's ItemSpace after its visit:

```bash
python nested/check_nested.py modelx_collect_myga_dv01/modelx-main modelx_collect_myga_dv01/example --stream
```

The exportable model: export it into a directory and run the exported package:

```bash
python nested/check_nested.py modelx_collect_myga_dv01/modelx-main modelx_collect_myga_dv01/example --model exportable --export /path/to/output
```

The exported package alone, with modelx not imported (add `--stream` for one policy at
a time):

```bash
python nested/check_nested.py modelx_collect_myga_dv01/modelx-main modelx_collect_myga_dv01/example --package /path/to/output
```

A written model, read instead of built. `--read` goes with `--stream` and `--export`
too:

```bash
python nested/check_nested.py modelx_collect_myga_dv01/modelx-main modelx_collect_myga_dv01/example --read nested/MYGANestedDV01
```

To write the two models again:

```bash
python nested/write_models.py modelx_collect_myga_dv01/modelx-main modelx_collect_myga_dv01/example
```

## Results

In every run below, all six reference quantities are bit-for-bit equal to
`earlier_three_years.npz`: the base PVs, the 21 DV01s, the 21 CS01s, the cashflows of
the base valuations, the actual cashflows and the annual policy states.

Measured with modelx `main` at commit `6b79bdb`, Python 3.13.18 and numpy 2.5.3:

| Run | Time | Peak memory | ItemSpaces held at most |
|---|---:|---:|---|
| `model_nested.py` in modelx, everything held | 53.8 s | 4,121 MB | 7 `Actual`, 168 `Valuation` |
| `model_nested.py` in modelx, one policy at a time | 71.7 s | 758 MB | 1 `Actual`, 24 `Valuation` |
| `model_nested_export.py` in modelx, everything held | 66.4 s | 4,498 MB | 7 `Actual`, 168 `Valuation` |
| Exported package, everything held | 3.5 s | 318 MB | 7 `Actual`, 168 `Valuation` |
| Exported package, one policy at a time | 2.8 s | 303 MB | 1 `Actual`, 24 `Valuation` |

Each written model was read back and checked in the same way, with the bundled
snapshot and with modelx `main`, and `MYGANestedDV01X` was also exported after
reading. All of those runs match the reference bit for bit as well.

## Limits

- **Not run under an ItemSpace cap.** In the one-policy-at-a-time runs the check
  script deletes each policy's ItemSpace. The model does not.
- **The exported package needs a higher recursion limit.** `pv(t)` calls `pv(t + 1)`
  for 480 months, which exceeds Python's default of 1,000 frames. The check script
  sets `sys.setrecursionlimit(100_000)`. modelx raises the limit itself when it is
  imported.
- **The exported package imports the original helpers.** The data-preparation
  functions are References, which the export pickles by reference, so
  `modelx_collect_myga_dv01/example` must be on `sys.path`.
- **Nesting relies on the prescribed scenario.** Each policy can be projected to the
  end on its own. If DV01 fed back into the liabilities through the assets, all
  policies would have to advance date by date, and nesting by policy would not apply.
- **A nested Space reaches its enclosing ItemSpace through `_space._parent`**, not
  through a Reference to `Actual`. modelx binds such a Reference to the static Space
  ([modelx issue 297](https://github.com/fumitoh/modelx/issues/297)).
