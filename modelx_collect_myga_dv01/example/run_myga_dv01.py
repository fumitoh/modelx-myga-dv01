"""Run and validate the three-date MYGA collection example (native modelx only)."""
from pathlib import Path
import argparse
from collections import Counter
from contextlib import contextmanager
import json
import platform
import sys
import time
import timeit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'modelx-main'))

import numpy as np
import modelx as mx
from modelx.core.collect import CollectRunner, _key_arg
from dv01.model import build_model, results, VALUATION_MONTHS
from dv01.myga_portfolio import KRD_TENORS


@contextmanager
def monitor_frames():
    original_new = CollectRunner._new_frame
    original_contract = CollectRunner._contract_dependencies
    counts = Counter()
    last = {}
    stats = {'max_active_transient_frames': 0, 'peak_policy_cell_values': 0}

    def create(self, key):
        # Private frames must have been deleted before this Space's next policy.
        assert not self.space.named_itemspaces
        previous = last.get(self.space.name)
        if previous is not None:
            assert not previous._is_valid()
        root = original_new(self, key)
        last[self.space.name] = root.interface
        counts[self.space.name] += 1
        active = sum(len(s.named_itemspaces) for s in self.model.yield_spaces())
        stats['max_active_transient_frames'] = max(stats['max_active_transient_frames'], active)
        return root

    def contract(self, root, caller):
        stats['peak_policy_cell_values'] = max(
            stats['peak_policy_cell_values'], sum(len(c.data) for c in root.cells.values()))
        return original_contract(self, root, caller)

    CollectRunner._new_frame = create
    CollectRunner._contract_dependencies = contract
    try:
        yield counts, stats
        assert all(not item._is_valid() for item in last.values())
    finally:
        CollectRunner._new_frame = original_new
        CollectRunner._contract_dependencies = original_contract


def transient_counts(model):
    result = {}
    for name in ('Actual', 'Valuation'):
        space = getattr(model, name)._impl
        result[name] = {
            'ordinary_itemspaces': len(space.param_spaces),
            'named_itemspaces': len(space.named_itemspaces),
            'dynamic_cache_entries': len(space.dynamic_cache),
            'dynamic_subspaces': len(space._dynamic_subs),
            'cached_collections': len(space.collect_runner.data),
        }
    return result


def compare(reference, observed):
    report = {}
    for name in ('base', 'dv01', 'cs01', 'valuation_cf', 'actual_cf', 'annual_states'):
        expected, value = reference[name], observed[name]
        assert value.shape == expected.shape, (name, value.shape, expected.shape)
        error = float(np.max(np.abs(value - expected)))
        np.testing.assert_allclose(value, expected, atol=3e-9, rtol=0, err_msg=name)
        report[name] = {'shape': list(value.shape), 'max_abs_error': error,
                        'exact': bool(np.array_equal(value, expected))}
    return report


def cache_benchmark(model):
    actual, valuation = model.Actual, model.Valuation
    a, v = actual.collect(), valuation.collect(0, -1)
    normal = model.Outer.base_liability_pv
    normal(0)
    current = CollectRunner.bind_key

    def prior_binding(self, args, kwargs):
        bound = self._signature.bind(*args, **kwargs)
        bound.apply_defaults()
        return tuple(_key_arg(v) for v in bound.arguments.values())

    def measure(func):
        return min(timeit.repeat(func, repeat=5, number=10000)) / 10000 * 1e6

    measurements = {}
    try:
        for label, binder in [('before', prior_binding), ('after', current)]:
            CollectRunner.bind_key = binder
            measurements[label] = {
                'actual_collect_us': measure(lambda: actual.collect()),
                'valuation_collect_us': measure(lambda: valuation.collect(0, -1)),
            }
    finally:
        CollectRunner.bind_key = current
    measurements['ordinary_cached_pv_us'] = measure(lambda: normal(0))
    assert actual.collect() is a
    assert valuation.collect(0) is v
    assert valuation.collect(valuation_month=0, shock=-1) is v
    return measurements


def direct_check(model):
    """Check ordinary policy access, state transfer and private-frame isolation."""
    actual = model.Actual.collect()
    sums = np.zeros(36)
    for p in model.Actual.policy_ids:
        item = model.Actual(p)
        for t in range(36):
            sums[t] += item.net_cf(t)
        for t in VALUATION_MONTHS:
            np.testing.assert_array_equal(item.policy_state(t), actual.individual[p].state[t])
        del model.Actual[p]
    np.testing.assert_array_equal(sums, list(actual.sum.net_cf.values()))

    # Date 24 checks state transfer beyond the initial year. All seven policies
    # are evaluated through the ordinary Dynamic-Space path, one at a time.
    pv = 0.0
    cashflows = np.zeros(480)
    for p in model.Valuation.policy_ids:
        item = model.Valuation(24, p, -1)
        np.testing.assert_array_equal(item.state, actual.individual[p].state[24])
        pv += item.liability_pv()
        for t in range(480):
            cashflows[t] += item.net_cf(t)
        assert model.Valuation.collect(24, -1).sum.liability_pv == model.Outer.base_liability_pv(2)
        assert model.Valuation(24, p, -1) is item
        del model.Valuation[24, p, -1]
    collected = model.Valuation.collect(24, -1)
    assert pv == collected.sum.liability_pv
    np.testing.assert_array_equal(cashflows, list(collected.sum.net_cf.values()))
    return {'actual_all_policies': 'exact', 'year2_base_all_policies': 'exact',
            'annual_state_transfer': 'exact', 'ordinary_itemspaces_preserved': True}


def invalidation_check(model):
    """Change real scenario inputs and confirm both collection levels invalidate."""
    model.Outer.base_liability_pv(0)
    old = model.Actual.collect()
    spreads = model.ScenarioInputs.annual_spreads.copy()
    spreads[0] += .001
    model.ScenarioInputs.annual_spreads = spreads
    assert not model.Actual._impl.collect_runner.data
    assert not model.Valuation._impl.collect_runner.data
    assert len(model.Outer.base_liability_pv) == 0
    new = model.Actual.collect()
    assert new is not old
    assert not np.array_equal(new.individual[1].state[0], old.individual[1].state[0])
    new_pv = model.Outer.base_liability_pv(0)
    # Policy formula edits must also invalidate the now-transient calculation.
    model.Actual.net_cf.formula = model.Actual.net_cf.formula.source.replace(
        "paths['premium'][idx(t)]", "1.01 * paths['premium'][idx(t)]")
    assert not model.Actual._impl.collect_runner.data
    assert not model.Valuation._impl.collect_runner.data
    return {'scenario_reference_invalidates_both_collectors': True,
            'actual_formula_edit_invalidates_downstream_valuation': True,
            'recalculated_pv_after_spread_change': float(new_pv)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'evidence' / 'dv01')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    model = build_model()
    report = {'python': sys.version, 'modelx': mx.__version__, 'numpy': np.__version__,
              'platform': platform.platform(), 'policy_ids': list(model.Actual.policy_ids),
              'valuation_months': list(VALUATION_MONTHS), 'actual_months': 36,
              'inner_months': 480, 'krd_tenors_years': list(KRD_TENORS),
              'timings_seconds': {}}
    try:
        started = time.perf_counter()
        with monitor_frames() as (counts, stats):
            t = time.perf_counter()
            model.Actual.collect()
            report['timings_seconds']['actual'] = time.perf_counter() - t
            print('Actual: 36 months complete', flush=True)
            for y in range(3):
                t = time.perf_counter()
                pv = model.Outer.base_liability_pv(y)
                dv = [float(model.Outer.dv01(y, k)) for k in range(7)]
                cs = [float(model.Outer.cs01(y, k)) for k in range(7)]
                report['timings_seconds'][f'year_{y}'] = time.perf_counter() - t
                print(json.dumps({'year': y, 'base_pv': float(pv), 'dv01': dv, 'cs01': cs}), flush=True)
            values = results(model)
            for y in range(3):
                for shock in range(-1, 7):
                    result = model.Valuation.collect(y * 12, shock)
                    assert len(result.sum.net_cf) == 480
                    assert not hasattr(result, 'individual')
            report['frames_created'] = dict(counts)
            report['lifetime'] = stats
        report['timings_seconds']['calculation_total'] = time.perf_counter() - started
        assert report['frames_created'] == {'Actual': 7, 'Valuation': 168}
        assert report['lifetime']['max_active_transient_frames'] == 1
        report['post_calculation'] = transient_counts(model)
        fixture = np.load(Path(__file__).parent / 'dv01' / 'fixtures' / 'earlier_three_years.npz')
        report['comparison_to_earlier_example'] = compare(fixture, values)
        np.savez_compressed(args.output / 'results.npz', **values)
        report['values'] = {k: values[k].tolist() for k in ('base', 'dv01', 'cs01')}
        collect_node = next(
            node for node in model.Outer.shocked_liability_pv.preds(0, 0)
            if node.obj is model.Valuation._impl.collect_runner.interface)
        assert 'Valuation.collect' in repr(collect_node)
        assert collect_node.value is model.Valuation.collect(0, 0)
        assert any(node.obj is model.Actual._impl.collect_runner.interface
                   for node in collect_node.preds)
        assert collect_node.precedents
        report['dependency_node_inspection'] = {
            'outer_to_valuation_collect': True,
            'valuation_collect_to_actual_collect': True,
            'node_display_and_reference_precedents': True,
        }
        report['cache_benchmark'] = cache_benchmark(model)
        report['direct_checks'] = direct_check(model)
        report['invalidation'] = invalidation_check(model)
        report['post_diagnostics'] = transient_counts(model)
        report['passed'] = True
        (args.output / 'acceptance.json').write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2), flush=True)
    finally:
        model.close()


if __name__ == '__main__':
    main()
