"""MYGA DV01 with Valuation nested in Actual, in plain modelx (no collect()).

A rework of ``example/dv01/model.py`` of modelx_collect_myga_dv01_three_steps.zip.
The policy formulas, the scenario and the input preparation are the zip's own and
are imported unchanged. Only the Space tree and the aggregation change:

    MYGANestedDV01
    ├── ScenarioInputs                               as before
    ├── Actual[policy_id]                            36-month actual projection
    │     the 58 policy Cells of myga_policy.py
    │     results()                                  everything this policy hands over
    │     └── Valuation[valuation_month, shock=-1]   480-month valuation of this policy
    │           the 58 policy Cells of myga_policy.py
    └── Outer
          portfolio()                                one visit per policy
          actual_cf(t), base_liability_pv(y), dv01(y, key), cs01(y, key), ...

A valuation takes its starting state from the ItemSpace that encloses it,
``Actual[policy_id].policy_state(valuation_month)``. Nothing is kept from one
policy for another, so no ``individual`` output is needed.

Put the zip's ``example`` directory on ``sys.path`` before importing this module.
"""
from pathlib import Path
import inspect

import numpy as np
import pandas as pd

from dv01 import myga_policy
from dv01.model import (
    OUTER_MONTHS, VALUATION_MONTHS,
    prepare_actual_data, prepare_valuation_data,
    actual_formula, actual_credit_rate,
)
from dv01.myga_portfolio import DEFAULT_REFERENCE_DIR, FULL_HORIZON, N_POLICIES
from dv01.myga_krd import outer_scenario, rediscount_liability

SHOCKS = (-1, 0, 1, 2, 3, 4, 5, 6)      # -1 is the base run, 0..6 are the key rates


# The functions below are formulas: modelx runs them in the namespace of a Space.

def valuation_formula(valuation_month, shock=-1):
    # _space is Actual[policy_id].Valuation here, so its parent is Actual[policy_id].
    # policy_id is the argument of that enclosing ItemSpace.
    actual = _space._parent
    curve = ScenarioInputs.annual_curves[valuation_month // 12]
    spread = float(ScenarioInputs.annual_spreads[valuation_month // 12])
    data = ScenarioInputs.valuation_data(valuation_month, tuple(curve), spread, shock)
    return {'refs': {
        'state': actual.policy_state(valuation_month),
        'model_point': data[policy_id]['model_point'],
        'paths': data[policy_id]['paths'],
        'curve': curve, 'spread': spread,
    }}


def results():
    """Everything one policy hands over: its own cashflows and its valuations."""
    return {
        # (36,) actual net cashflow by month
        'net_cf': np.array([net_cf(t) for t in projection_months]),
        # (3, 8) liability PV by valuation month and by base or key rate
        'liability_pv': np.array([[Valuation[m, k].liability_pv() for k in shocks]
                                  for m in snapshot_months]),
        # (3, 480) net cashflow of the base valuation by valuation month
        'base_net_cf': np.array([[Valuation[m, -1].net_cf(t) for t in inner_months]
                                 for m in snapshot_months]),
    }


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


def _add_policy_cells(space):
    for name, formula in inspect.getmembers(myga_policy, inspect.isfunction):
        if formula.__module__ == myga_policy.__name__:
            space.new_cells(name, formula)


def build_model(*, model_name='MYGANestedDV01', reference_dir=None):
    import modelx as mx
    reference_dir = Path(reference_dir or DEFAULT_REFERENCE_DIR)
    policy_ids = tuple(pd.read_csv(reference_dir / 'model_point_table.csv')
                       .sort_values('point_id')['point_id'].astype(int))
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

    # Actual[policy_id]: the same Space as before, without the collect declaration.
    actual = model.new_space(
        'Actual', formula=actual_formula,
        refs={'projection_months': tuple(range(OUTER_MONTHS)),
              'snapshot_months': VALUATION_MONTHS, 'shocks': SHOCKS,
              'inner_months': tuple(range(FULL_HORIZON)), 'HORIZON': OUTER_MONTHS,
              'np': np, 'mva_admin_spread': .0025, 'ScenarioInputs': inputs},
    )
    _add_policy_cells(actual)
    actual.credit_rate.formula = actual_credit_rate
    actual.new_cells('results', results)

    # Valuation is now a child of Actual, and policy_id is no longer its parameter.
    valuation = actual.new_space(
        'Valuation', formula=valuation_formula,
        refs={'HORIZON': FULL_HORIZON, 'np': np, 'mva_admin_spread': .0025,
              'ScenarioInputs': inputs},
    )
    _add_policy_cells(valuation)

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


def results_table(model, years=(0, 1, 2)):
    """The arrays that model.results() of the original returns, from the nested model."""
    outer = model.Outer
    return {
        'years': np.asarray(years),
        'base': np.array([outer.base_liability_pv(y) for y in years]),
        'dv01': np.array([[outer.dv01(y, k) for k in range(7)] for y in years]),
        'cs01': np.array([[outer.cs01(y, k) for k in range(7)] for y in years]),
        'valuation_cf': np.array([outer.base_cashflows(y) for y in years]),
        'actual_cf': np.array(outer.actual_cashflows()),
        'annual_states': np.array([
            [model.Actual[p].policy_state(y * 12) for p in outer.policy_ids]
            for y in years]),
    }
