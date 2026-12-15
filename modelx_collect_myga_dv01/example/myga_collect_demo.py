"""Run the collect() PoC against the original lifelib MYGA formulas."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modelx-main"))

import modelx as mx  # noqa: E402

MYGA = Path(__file__).resolve().parent / "fixed_deferred_annuity" / "MYGA_US_S"

model = mx.read_model(MYGA)

# The original model has Projection(point_id), but no explicit domain Ref.
# Make the existing model-point-table index available as a normal Reference.
policy_ids = tuple(model.Data.model_point_table().index)

# The original lifelib model is already serialized, so this runnable demo uses a
# derived Projection solely to show the proposed new_space declaration without
# changing any actuarial formulas.
projection = model.new_space(
    "ProjectionCollect",
    bases=model.Projection,
    formula="lambda point_id: None",
    refs={
        "policy_ids": policy_ids,
    },
    collect_over={
        "point_id": policy_ids,
    },
    collect_outputs=(
        'lambda: {'
        '"individual": {"net_cf": {t: net_cf(t) for t in range(10)}}, '
        '"sum": {"net_cf": {t: net_cf(t) for t in range(10)}}'
        '}'
    ),
)

collected = projection.collect()
expected_individual = {
    point_id: {t: model.Projection(point_id).net_cf(t) for t in range(10)}
    for point_id in policy_ids
}
expected_sum = {
    t: sum(model.Projection(point_id).net_cf(t) for point_id in policy_ids)
    for t in range(10)
}

for point_id in policy_ids:
    assert collected.individual[point_id].net_cf == expected_individual[point_id]
assert all(abs(collected.sum.net_cf[t] - expected_sum[t]) < 1e-9 for t in range(10))
assert abs(
    collected.sum.net_cf[1]
    - sum(expected_individual[point_id][1] for point_id in policy_ids)
) < 1e-9
assert len(projection.itemspaces) == 0

print("policy_ids:", policy_ids)
print(
    "individual net_cf t=1:",
    {point_id: collected.individual[point_id].net_cf[1] for point_id in policy_ids},
)
print("summed net_cf t=1:", collected.sum.net_cf[1])
print("matches direct ItemSpace calls: yes")
print("temporary ItemSpaces retained after collect():", len(projection.itemspaces))

model.close()
