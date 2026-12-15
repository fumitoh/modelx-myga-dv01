"""Illustrative declaration only; the original lifelib MYGA formulas are unchanged."""

# Existing MYGA model-point domain, made explicit once as a Reference.
policy_ids = tuple(Data.model_point_table().index)

Projection = model.new_space(
    "Projection",
    formula=lambda point_id: None,
    refs={
        # ... existing Projection refs ...
        "policy_ids": policy_ids,
    },
    collect_over={
        "point_id": policy_ids,
    },
    collect_outputs=lambda: {
        # Keep individual policy values where needed for inspection/debugging.
        "individual": {
            "net_cf": {t: net_cf(t) for t in range(10)},
        },
        # Sum-only values can be reduced while each temporary ItemSpace is active.
        "sum": {
            "net_cf": {t: net_cf(t) for t in range(10)},
        },
    },
)
