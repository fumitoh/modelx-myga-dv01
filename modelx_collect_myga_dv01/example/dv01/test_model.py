"""Integration checks; full 3-date numerical acceptance is run_myga_dv01.py."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'modelx-main'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pytest
from dv01.model import build_model


@pytest.fixture
def model():
    m = build_model(model_name='MYGACollectTest')
    yield m
    m.close()


def test_actual_full_36_months_and_three_state_snapshots(model):
    expected = np.load(Path(__file__).parent / 'fixtures/earlier_three_years.npz')
    actual = model.Actual.collect()
    assert tuple(actual.sum.net_cf) == tuple(range(36))
    np.testing.assert_array_equal(list(actual.sum.net_cf.values()), expected['actual_cf'])
    for row, t in enumerate((0, 12, 24)):
        for col, p in enumerate(model.Actual.policy_ids):
            np.testing.assert_array_equal(actual.individual[p].state[t],
                                          expected['annual_states'][row, col])
    assert not model.Actual.itemspaces


def test_base_and_shock_collect_same_full_output_contract(model):
    expected = np.load(Path(__file__).parent / 'fixtures/earlier_three_years.npz')
    base = model.Valuation.collect(0, -1)
    shocked = model.Valuation.collect(0, 3)  # 5Y
    assert base.sum.liability_pv == expected['base'][0]
    assert len(base.sum.net_cf) == len(shocked.sum.net_cf) == 480
    assert base.sum.liability_pv - shocked.sum.liability_pv == expected['dv01'][0, 3]
    assert model.Outer.cs01(0, 3) == expected['cs01'][0, 3]
    assert not hasattr(base, 'individual') and not hasattr(shocked, 'individual')
    assert not model.Valuation.itemspaces


def test_actual_results_are_inputs_to_normal_valuation_itemspace(model):
    actual = model.Actual.collect()
    policy = model.Valuation(24, 3, -1)
    np.testing.assert_array_equal(policy.state, actual.individual[3].state[24])
    state_before = policy.state.copy()
    result = model.Valuation.collect(24, -1)
    assert model.Valuation(24, 3, -1) is policy
    np.testing.assert_array_equal(policy.state, state_before)
    assert result is model.Valuation.collect(valuation_month=24, shock=-1)


def test_market_reference_invalidates_nested_collect_and_downstream(model):
    model.Outer.base_liability_pv(0)
    model.Outer.actual_cf(1)
    updated = model.ScenarioInputs.annual_spreads.copy()
    updated[0] += .001
    model.ScenarioInputs.annual_spreads = updated
    assert not model.Actual._impl.collect_runner.data
    assert not model.Valuation._impl.collect_runner.data
    assert len(model.Outer.base_liability_pv) == len(model.Outer.actual_cf) == 0
