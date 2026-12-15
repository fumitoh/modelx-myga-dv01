# Source and fixture provenance

Sources are the supplied snapshots, not an assertion about the current GitHub HEAD.

- `modelx-main (1).zip` — SHA256 `2437b9ab28e542387285858f74a1eccacf69e51351de382ed4c5ac16d5c59e4a`
- `lifelib-main (1).zip` — SHA256 `1f51e8af4007f5476a3474038f3a22a1a1bc8c169e215a62bbaaa97b2a8060b5`
- `modelx_collect_proposal_single_loop_param.zip` — SHA256 `81988a5e39011daf5bc5de2b09b3a3761d02a7924b8283e21ab2b55ae506bd07`
- `modelx_dynamic_space_collect_native.zip` — SHA256 `48250f3ae818bf1d57440c0c4f34494b34fe273713af700b277d7bc3e55411fc`

## Earlier numerical reference

`example/dv01/fixtures/earlier_three_years.npz` is a compact selection from the
earlier native-collect package: `implementation/tests/fixtures/baseline_actual.npz`
and `baseline_valuations.npz`. It retains valuation rows 0..2, actual cashflows
0..35, and state rows 0..2. State shape is converted from `(3, 63)` to `(3, 7, 9)`.
No reference result is generated from the newly migrated model. The numerical
acceptance runner compares fresh calculations against these archived arrays.

## Retained calculations

The policy and curve/data-preparation functions come from the earlier DV01
example, not from a compiler rewrite. Function ASTs were checked unchanged.
`myga_portfolio.py` has a relocated default data directory and omitted obsolete
builder aliases; `myga_krd.py` omits obsolete model-builder/projection wrappers.
Docstrings are updated for the current architecture. Public policy identifiers
now use actual table IDs 1..7 rather than the earlier internal positions 0..6.

`example/fixed_deferred_annuity/` is retained from the previous original-lifelib
proposal attachment. The numeric input CSVs agree byte-for-byte with the earlier
DV01 reference. The original lifelib serialized model remains unchanged.

## Reproduction

The full modelx patch applies to the originally attached `modelx-main (1).zip`.
The incremental patch applies to the prior single-loop-parameter proposal.
The package is self-contained for native example execution after installing
its declared Python dependencies. It includes no compiler source or binaries.
