# modelx: pseudo-python
# This file is part of a modelx model.
# It can be imported as a Python module, but functions defined herein
# are model formulas and may not be executable as standard Python.

from modelx.serialize.jsonvalues import *

_formula = None

_bases = []

_allow_none = None

_spaces = []

# ---------------------------------------------------------------------------
# Cells

def portfolio():
    """The sum of results() over the policies, taking each policy once."""
    total = None
    for i in policy_ids:
        r = Actual[i].results()
        if total is None:
            total = dict(r)
        else:
            total = {name: total[name] + r[name] for name in r}
    return total


actual_cashflows = lambda: portfolio()["net_cf"]

actual_cf = lambda t: actual_cashflows()[t]

curve = lambda y: ScenarioInputs.annual_curves[y]

spread = lambda y: float(ScenarioInputs.annual_spreads[y])

def liability_pv(y, key):
    return float(portfolio()["liability_pv"][snapshot_months.index(y * 12), shocks.index(key)])


base_liability_pv = lambda y: liability_pv(y, -1)

base_cashflows = lambda y: portfolio()["base_net_cf"][snapshot_months.index(y * 12)]

shocked_liability_pv = lambda y, key: liability_pv(y, key)

dv01 = lambda y, key: base_liability_pv(y) - shocked_liability_pv(y, key)

def cs01(y, key):
    return base_liability_pv(y) - rediscount_liability(
        base_cashflows(y), curve(y), key_index=key)


# ---------------------------------------------------------------------------
# References

Actual = ("Interface", ("..", "Actual"), "auto")

ScenarioInputs = ("Interface", ("..", "ScenarioInputs"), "auto")

policy_ids = ("Pickle", 1)

snapshot_months = ("Pickle", 7)

shocks = ("Pickle", 8)

rediscount_liability = ("Pickle", 10)