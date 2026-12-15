"""MYGA DV01 with Valuation nested in Actual, in a form that model.export() can run.

model_nested.py passes the inputs of each ItemSpace (``paths``, ``model_point``,
``state``, ``spread``, ``spread_path``) as References that the Space formula
returns. The exporter of modelx 0.33.0 does not carry such References, so the
exported model fails with ``'_c_Actual' object has no attribute 'paths'``.

Here the Space formulas return nothing, and each of those inputs is a Cells
without parameters instead. A formula therefore calls it:

    paths['redeclare'][j]   becomes   paths()['redeclare'][j]
    model_point['gmir']     becomes   model_point()['gmir']
    state[k]                becomes   state()[k]
    spread                  becomes   spread()
    spread_path[t]          becomes   spread_path()[t]

That is the only change to the policy formulas. It is applied to the source of
the zip's ``myga_policy.py`` when the model is built, so that file stays as it is.

    MYGANestedDV01X
    ├── ScenarioInputs
    ├── Actual[policy_id]
    │     model_point(), paths(), state(), spread_path()      inputs of this policy
    │     the 58 policy Cells, results()
    │     └── Valuation[valuation_month, shock=-1]
    │           curve(), spread(), prepared(), model_point(), paths(), state()
    │           the 58 policy Cells
    └── Outer
          portfolio(), actual_cf(t), base_liability_pv(y), dv01(y, key), cs01(y, key), ...

Put the zip's ``example`` directory on ``sys.path`` before importing this module,
and before importing a package exported from the model: the exported package
pickles the data-preparation functions by reference.
"""
from pathlib import Path
import inspect
import re

import numpy as np
import pandas as pd

from dv01 import myga_policy
from dv01.model import (
    OUTER_MONTHS, VALUATION_MONTHS,
    prepare_actual_data, prepare_valuation_data, actual_credit_rate,
)
from dv01.myga_portfolio import DEFAULT_REFERENCE_DIR, FULL_HORIZON, N_POLICIES
from dv01.myga_krd import outer_scenario, rediscount_liability
from model_nested import SHOCKS, results, portfolio, results_table

# The inputs that were References returned by a Space formula and are now Cells.
INPUT_CELLS = ('paths', 'model_point', 'state', 'spread_path', 'spread')
_INPUT_NAME = re.compile(r'\b(%s)\b(?!\s*\()' % '|'.join(INPUT_CELLS))


def call_inputs(formula):
    """The source of a policy formula with each input name turned into a call."""
    return _INPUT_NAME.sub(r'\1()', inspect.getsource(formula))


# The functions below are formulas: modelx runs them in the namespace of a Space.
# In a Cells of Actual[policy_id].Valuation[valuation_month, shock], policy_id is
# the argument of the enclosing ItemSpace, and _space._parent._parent is that
# ItemSpace: _space._parent is the Space Actual[policy_id].Valuation.

ACTUAL_INPUTS = {
    'model_point': 'lambda: ScenarioInputs.actual_data()[policy_id]["model_point"]',
    'paths': 'lambda: ScenarioInputs.actual_data()[policy_id]["paths"]',
    'state': 'lambda: ScenarioInputs.actual_data()[policy_id]["state"]',
    'spread_path': 'lambda: ScenarioInputs.actual_data()[policy_id]["spread_path"]',
}

VALUATION_INPUTS = {
    'curve': 'lambda: ScenarioInputs.annual_curves[valuation_month // 12]',
    'spread': 'lambda: float(ScenarioInputs.annual_spreads[valuation_month // 12])',
    'prepared': '''def prepared():
    return ScenarioInputs.valuation_data(
        valuation_month, tuple(curve()), spread(), shock)[policy_id]''',
    'model_point': 'lambda: prepared()["model_point"]',
    'paths': 'lambda: prepared()["paths"]',
    'state': 'lambda: _space._parent._parent.policy_state(valuation_month)',
}


def _add_cells(space, inputs):
    for name, formula in inputs.items():
        space.new_cells(name, formula)
    for name, formula in inspect.getmembers(myga_policy, inspect.isfunction):
        if formula.__module__ == myga_policy.__name__:
            space.new_cells(name, call_inputs(formula))


def build_model(*, model_name='MYGANestedDV01X', reference_dir=None):
    import modelx as mx
    reference_dir = Path(reference_dir or DEFAULT_REFERENCE_DIR)
    policy_ids = tuple(int(i) for i in pd.read_csv(reference_dir / 'model_point_table.csv')
                       .sort_values('point_id')['point_id'])
    if len(policy_ids) != N_POLICIES:
        raise ValueError('This benchmark uses the original seven MYGA model points')
    curves, spreads = outer_scenario()
    model = mx.new_model(model_name)

    # Unchanged from model.py.
    inputs = model.new_space('ScenarioInputs', refs={
        'policy_ids': policy_ids, 'annual_curves': curves, 'annual_spreads': spreads,
        'HORIZON': FULL_HORIZON, 'reference_dir': str(reference_dir.resolve()),
        'prepare_actual_data': prepare_actual_data,
        'prepare_valuation_data': prepare_valuation_data,
    })
    inputs.new_cells('actual_data', '''def actual_data():
    return prepare_actual_data(annual_curves, annual_spreads, reference_dir, policy_ids)''')
    inputs.new_cells('valuation_data', '''def valuation_data(valuation_month, curve, spread, shock):
    return prepare_valuation_data(valuation_month, curve, spread, shock, HORIZON, reference_dir, policy_ids)''')

    actual = model.new_space(
        'Actual', formula=lambda policy_id: None,
        refs={'projection_months': tuple(range(OUTER_MONTHS)),
              'snapshot_months': VALUATION_MONTHS, 'shocks': SHOCKS,
              'inner_months': tuple(range(FULL_HORIZON)), 'HORIZON': OUTER_MONTHS,
              'np': np, 'mva_admin_spread': .0025, 'ScenarioInputs': inputs},
    )
    _add_cells(actual, ACTUAL_INPUTS)
    actual.credit_rate.formula = call_inputs(actual_credit_rate).replace(
        'def actual_credit_rate(', 'def credit_rate(')
    actual.new_cells('results', results)

    valuation = actual.new_space(
        'Valuation', formula=lambda valuation_month, shock=-1: None,
        refs={'HORIZON': FULL_HORIZON, 'np': np, 'mva_admin_spread': .0025,
              'ScenarioInputs': inputs},
    )
    _add_cells(valuation, VALUATION_INPUTS)

    outer = model.new_space('Outer', refs={
        'Actual': actual, 'ScenarioInputs': inputs, 'policy_ids': policy_ids,
        'snapshot_months': VALUATION_MONTHS, 'shocks': SHOCKS,
        'rediscount_liability': rediscount_liability,
    })
    outer.new_cells('portfolio', portfolio)
    for name, formula in {
        'actual_cashflows': 'lambda: portfolio()["net_cf"]',
        'actual_cf': 'lambda t: actual_cashflows()[t]',
        'curve': 'lambda y: ScenarioInputs.annual_curves[y]',
        'spread': 'lambda y: float(ScenarioInputs.annual_spreads[y])',
        'liability_pv': '''def liability_pv(y, key):
    return float(portfolio()["liability_pv"][snapshot_months.index(y * 12), shocks.index(key)])''',
        'base_liability_pv': 'lambda y: liability_pv(y, -1)',
        'base_cashflows': 'lambda y: portfolio()["base_net_cf"][snapshot_months.index(y * 12)]',
        'shocked_liability_pv': 'lambda y, key: liability_pv(y, key)',
        'dv01': 'lambda y, key: base_liability_pv(y) - shocked_liability_pv(y, key)',
        'cs01': '''def cs01(y, key):
    return base_liability_pv(y) - rediscount_liability(
        base_cashflows(y), curve(y), key_index=key)''',
    }.items():
        outer.new_cells(name, formula)
    return model
