"""MYGA with collect() in the actual projection and annual shocked valuations.

Policy/curve arithmetic is retained from the earlier DV01 example. Only the
assembly and output boundary change. The actual projection is 36 months; the
three valuations at months 0, 12, 24 still project a 480-month inner horizon.
"""
from pathlib import Path
import inspect
import numpy as np
import pandas as pd

from . import myga_policy
from .myga_portfolio import (
    DEFAULT_REFERENCE_DIR, FULL_HORIZON, N_POLICIES, STATE_SIZE, issue_state,
)
from .myga_krd import (
    outer_scenario, monthly_outer_scenario, build_outer_ports,
    build_valuation_ports, rediscount_liability,
)

OUTER_MONTHS = 36
VALUATION_MONTHS = (0, 12, 24)


def _split_ports(ports, horizon, policy_ids):
    """Expose prepared buffers to unchanged scalar policy Cells."""
    result = {}
    for p, policy_id in enumerate(policy_ids):
        model_point, paths = {}, {}
        for name, value in ports.items():
            if name in ('portfolio_state', 'crediting_spread', 'mva_admin_spread'):
                continue
            a = np.asarray(value)
            if name == 'discount_factor':
                paths[name] = a
            elif a.size == N_POLICIES * horizon:
                paths[name] = a.reshape(N_POLICIES, horizon)[p]
            elif a.size == N_POLICIES:
                model_point[name] = float(a[p])
            else:
                raise ValueError(f'unexpected input shape {name}: {a.shape}')
        result[policy_id] = {'model_point': model_point, 'paths': paths}
    return result


def prepare_actual_data(annual_curves, annual_spreads, reference_dir, policy_ids):
    curves, spreads = monthly_outer_scenario(
        annual_curves, annual_spreads, months=OUTER_MONTHS)
    state0 = issue_state(curves[0], spreads[0], reference_dir=Path(reference_dir))
    ports, spread_path = build_outer_ports(
        state0, curves, spreads, reference_dir=Path(reference_dir))
    data = _split_ports(ports, OUTER_MONTHS, policy_ids)
    for p, policy_id in enumerate(policy_ids):
        data[policy_id]['state'] = state0.reshape(N_POLICIES, STATE_SIZE)[p]
        data[policy_id]['spread_path'] = spread_path
    return data


def prepare_valuation_data(valuation_month, curve, spread, shock, horizon,
                           reference_dir, policy_ids):
    if shock not in (-1, *range(7)):
        raise ValueError('shock must be -1 (base) or a KRD index 0..6')
    ports = build_valuation_ports(
        valuation_month, np.zeros(N_POLICIES * STATE_SIZE), curve, spread,
        key_index=None if shock == -1 else shock, horizon=horizon,
        reference_dir=Path(reference_dir))
    return _split_ports(ports, horizon, policy_ids)


# These functions are bound in modelx namespaces, not executed as module globals.
def actual_formula(policy_id):
    return {'refs': ScenarioInputs.actual_data()[policy_id]}


def valuation_formula(valuation_month, policy_id, shock=-1):
    curve = ScenarioInputs.annual_curves[valuation_month // 12]
    spread = float(ScenarioInputs.annual_spreads[valuation_month // 12])
    data = ScenarioInputs.valuation_data(valuation_month, tuple(curve), spread, shock)
    return {'refs': {
        'state': Actual.collect().individual[policy_id].state[valuation_month],
        'model_point': data[policy_id]['model_point'],
        'paths': data[policy_id]['paths'],
        'curve': curve, 'spread': spread,
    }}


def actual_credit_rate(t):
    if t == 0:
        return state_value(7)
    j = idx(t)
    if paths['redeclare'][j] > 0.5:
        return max(model_point['gmir'], paths['declaration_yield'][j] - spread_path[t])
    return credit_rate(t - 1)


def _add_policy_cells(space):
    for name, formula in inspect.getmembers(myga_policy, inspect.isfunction):
        if formula.__module__ == myga_policy.__name__:
            space.new_cells(name, formula)


def build_model(*, model_name='MYGACollectDV01', reference_dir=None):
    import modelx as mx
    reference_dir = Path(reference_dir or DEFAULT_REFERENCE_DIR)
    policy_ids = tuple(pd.read_csv(reference_dir / 'model_point_table.csv')
                       .sort_values('point_id')['point_id'].astype(int))
    if len(policy_ids) != N_POLICIES:
        raise ValueError('This benchmark uses the original seven MYGA model points')
    curves, spreads = outer_scenario()
    model = mx.new_model(model_name)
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
        'Actual', formula=actual_formula,
        refs={'policy_ids': policy_ids, 'projection_months': tuple(range(OUTER_MONTHS)),
              'snapshot_months': VALUATION_MONTHS, 'HORIZON': OUTER_MONTHS,
              'np': np, 'mva_admin_spread': .0025, 'ScenarioInputs': inputs},
        collect_over={'policy_id': policy_ids},
        collect_outputs=lambda: {
            'individual': {
                'state': {t: policy_state(t) for t in snapshot_months},
            },
            'sum': {
                'net_cf': {t: net_cf(t) for t in projection_months},
            },
        },
    )
    _add_policy_cells(actual)
    actual.credit_rate.formula = actual_credit_rate

    valuation = model.new_space(
        'Valuation', formula=valuation_formula,
        refs={'policy_ids': policy_ids, 'projection_months': tuple(range(FULL_HORIZON)),
              'HORIZON': FULL_HORIZON, 'np': np, 'mva_admin_spread': .0025,
              'ScenarioInputs': inputs, 'Actual': actual},
        collect_over={'policy_id': policy_ids},
        collect_outputs=lambda: {
            'sum': {
                'liability_pv': liability_pv(),
                'net_cf': {t: net_cf(t) for t in projection_months},
            },
        },
    )
    _add_policy_cells(valuation)

    outer = model.new_space('Outer', refs={
        'Actual': actual, 'Valuation': valuation, 'ScenarioInputs': inputs,
        'rediscount_liability': rediscount_liability,
    })
    for name, formula in {
        'actual_cashflows': 'lambda: Actual.collect().sum.net_cf',
        'actual_cf': 'lambda t: Actual.collect().sum.net_cf[t]',
        'policy_state': 'lambda valuation_month, policy_id: Actual.collect().individual[policy_id].state[valuation_month]',
        'curve': 'lambda y: ScenarioInputs.annual_curves[y]',
        'spread': 'lambda y: float(ScenarioInputs.annual_spreads[y])',
        'base': 'lambda y: Valuation.collect(y * 12, -1)',
        'base_liability_pv': 'lambda y: base(y).sum.liability_pv',
        'base_cashflows': 'lambda y: base(y).sum.net_cf',
        'shocked_liability_pv': 'lambda y, key: Valuation.collect(y * 12, key).sum.liability_pv',
        'dv01': 'lambda y, key: base_liability_pv(y) - shocked_liability_pv(y, key)',
        'cs01': '''def cs01(y, key):
    return base_liability_pv(y) - rediscount_liability(
        base_cashflows(y).values(), curve(y), key_index=key)''',
    }.items():
        outer.new_cells(name, formula)
    return model


def results(model, years=(0, 1, 2)):
    outer = model.Outer
    actual = model.Actual.collect()
    return {
        'years': np.asarray(years),
        'base': np.array([outer.base_liability_pv(y) for y in years]),
        'dv01': np.array([[outer.dv01(y, k) for k in range(7)] for y in years]),
        'cs01': np.array([[outer.cs01(y, k) for k in range(7)] for y in years]),
        'valuation_cf': np.array([list(outer.base_cashflows(y).values()) for y in years]),
        'actual_cf': np.array(list(actual.sum.net_cf.values())),
        'annual_states': np.array([
            [actual.individual[p].state[y * 12] for p in model.Actual.policy_ids]
            for y in years]),
    }
