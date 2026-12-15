"""Run a nested MYGA DV01 model and compare it with the zip's reference results.

    python check_nested.py MODELX_DIR ZIP_EXAMPLE_DIR
                           [--model nested|exportable | --read MODEL_DIR]
                           [--export DIR | --package DIR] [--stream]

MODELX_DIR       a modelx source checkout (no collect() needed)
ZIP_EXAMPLE_DIR  the ``example`` directory of modelx_collect_myga_dv01_three_steps.zip

--model       nested: model_nested.py (the default). exportable: model_nested_export.py.
--read MODEL_DIR
              Read a written model, such as MYGANestedDV01, instead of building one.
              A written model finds its input files from the root of the repository,
              so run from there.
--export DIR  Export the model into DIR and run the exported package, not modelx.
--package DIR Run the package that --export wrote into DIR. modelx is not imported.
--stream      Take results() from one policy at a time and delete that policy's
              ItemSpace before the next. Without it the model's own Outer Cells are
              evaluated, so every ItemSpace stays in memory.
"""
import argparse
import importlib
import resource
import sys
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('modelx_dir')
parser.add_argument('example_dir')
parser.add_argument('--model', choices=('nested', 'exportable'), default='nested')
parser.add_argument('--read', metavar='MODEL_DIR')
parser.add_argument('--export', metavar='DIR')
parser.add_argument('--package', metavar='DIR')
parser.add_argument('--stream', action='store_true')
args = parser.parse_args()

if not args.package:
    sys.path.insert(0, str(Path(args.modelx_dir).resolve()))
sys.path.insert(0, str(Path(args.example_dir).resolve()))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
from model_nested import results_table
from dv01.myga_krd import rediscount_liability

NAMES = ('base', 'dv01', 'cs01', 'valuation_cf', 'actual_cf', 'annual_states')


def peak_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def itemspaces(space):
    """The ItemSpaces a Space holds, in modelx or in an exported package."""
    exported = getattr(space, '_mx_itemspaces', None)
    return exported if exported is not None else space.itemspaces


def held(model):
    outer = itemspaces(model.Actual)
    return len(outer), sum(len(itemspaces(item.Valuation)) for item in outer.values())


def stream(model):
    """One policy at a time: take results(), keep the sums, delete the ItemSpace."""
    years, policy_ids = (0, 1, 2), model.Outer.policy_ids
    total, states, most = None, [], (0, 0)
    for i in policy_ids:
        item = model.Actual[i]
        r = item.results()
        states.append([np.array(item.policy_state(y * 12)) for y in years])
        total = dict(r) if total is None else {n: total[n] + r[n] for n in r}
        most = max(most, held(model))
        del model.Actual[i]
    pv = total['liability_pv']
    curves = model.ScenarioInputs.annual_curves
    return {
        'base': pv[:, 0].copy(),
        'dv01': pv[:, [0]] - pv[:, 1:],
        'cs01': np.array([[pv[y, 0] - rediscount_liability(
            total['base_net_cf'][y], curves[y], key_index=k) for k in range(7)] for y in years]),
        'valuation_cf': total['base_net_cf'],
        'actual_cf': total['net_cf'],
        'annual_states': np.array(states).transpose(1, 0, 2),
    }, most


reference = np.load(Path(args.example_dir) / 'dv01' / 'fixtures' / 'earlier_three_years.npz')
print(f'numpy {np.__version__}, Python {sys.version.split()[0]}')
if args.package:
    names = [d.name for d in Path(args.package).iterdir() if (d / '_mx_model.py').exists()]
    assert len(names) == 1, names
    sys.path.insert(0, str(Path(args.package).resolve()))
    # The exported formulas are plain recursive methods: pv(t) calls pv(t + 1) for 480
    # months. Python's default limit of 1,000 frames is too low. modelx raises the limit
    # when it is imported; a script that runs the package alone has to do it itself.
    sys.setrecursionlimit(100_000)
    model = importlib.import_module(names[0]).mx_model
    print(f'running: the exported package {names[0]}; modelx imported: {"modelx" in sys.modules}')
else:
    import modelx as mx
    print(f'modelx {mx.__version__} from {Path(mx.__file__).parent}')
    if args.read:
        model = mx.read_model(args.read)
        print(f'model: {model.name}, read from {args.read}')
    else:
        if args.model == 'exportable':
            from model_nested_export import build_model
        else:
            from model_nested import build_model
        model = build_model()
        print(f'model: {model.name}, built by {build_model.__module__}.py')
    if args.export:
        target = Path(args.export).resolve() / (model.name + '_nomx')
        start = time.perf_counter()
        model.export(target)
        print(f'exported to {target} in {time.perf_counter() - start:.1f} s')
        model.close()
        sys.path.insert(0, str(target.parent))
        model = importlib.import_module(target.name).mx_model
        print('running: the exported package')
    else:
        print('running: modelx')
print('mode:', 'stream, one policy at a time' if args.stream else 'Outer Cells, everything held')

start = time.perf_counter()
if args.stream:
    observed, most = stream(model)
    after = held(model)
else:
    observed = results_table(model)
    most = after = held(model)
seconds = time.perf_counter() - start

print(f'time {seconds:.1f} s, peak memory {peak_mb():,.0f} MB')
print(f'ItemSpaces held at most: {most[0]} Actual, {most[1]} Valuation; at the end: {after[0]}, {after[1]}')
print(f'{"quantity":15s} {"shape":12s} {"max abs diff":>14s}  exact')
ok = True
for name in NAMES:
    expected, value = reference[name], np.asarray(observed[name])
    assert value.shape == expected.shape, (name, value.shape, expected.shape)
    diff = float(np.max(np.abs(value - expected)))
    exact = bool(np.array_equal(value, expected))
    ok = ok and diff <= 3e-9          # the tolerance the zip's own runner uses
    print(f'{name:15s} {str(value.shape):12s} {diff:14.3e}  {exact}')
print('5Y DV01 by valuation month:', [float(x) for x in np.asarray(observed['dv01'])[:, 3]])
if args.package:
    print('modelx imported during the run:', 'modelx' in sys.modules)
print('PASSED' if ok else 'FAILED')
sys.exit(0 if ok else 1)
