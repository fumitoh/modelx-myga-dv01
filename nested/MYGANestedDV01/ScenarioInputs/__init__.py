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

def actual_data():
    return prepare_actual_data(annual_curves, annual_spreads, reference_dir, policy_ids)


def valuation_data(valuation_month, curve, spread, shock):
    return prepare_valuation_data(valuation_month, curve, spread, shock, HORIZON, reference_dir, policy_ids)


# ---------------------------------------------------------------------------
# References

policy_ids = ("Pickle", 1)

annual_curves = ("Pickle", 2)

annual_spreads = ("Pickle", 3)

HORIZON = 480

prepare_actual_data = ("Pickle", 4)

prepare_valuation_data = ("Pickle", 5)

reference_dir = "modelx_collect_myga_dv01/example/fixed_deferred_annuity"