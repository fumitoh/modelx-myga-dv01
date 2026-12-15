"""Write the two nested models as modelx models, next to this script.

    python write_models.py MODELX_DIR ZIP_EXAMPLE_DIR

MODELX_DIR       a modelx source directory
ZIP_EXAMPLE_DIR  the ``example`` directory of the original package

It builds MYGANestedDV01 with model_nested.py and MYGANestedDV01X with
model_nested_export.py, and writes each with Model.write() into a directory of the
model's name, replacing the one that is there.

One Reference is changed before writing. build_model() stores the directory of the
input CSV files as an absolute path, which would be the path on this machine. The
written models have it relative to the root of the repository instead. So a written
model is run from the root of the repository, or ScenarioInputs.reference_dir is
assigned after reading it.
"""
import os
import sys
from pathlib import Path

modelx_dir, example_dir = sys.argv[1:3]
here = Path(__file__).resolve().parent
sys.path.insert(0, str(Path(modelx_dir).resolve()))
sys.path.insert(0, str(Path(example_dir).resolve()))
sys.path.insert(0, str(here))

import modelx as mx
import model_nested
import model_nested_export
from dv01.myga_portfolio import DEFAULT_REFERENCE_DIR

reference_dir = Path(os.path.relpath(DEFAULT_REFERENCE_DIR, here.parent)).as_posix()
print(f'modelx {mx.__version__} from {Path(mx.__file__).parent}')
print('ScenarioInputs.reference_dir =', reference_dir)

for module in (model_nested, model_nested_export):
    model = module.build_model()
    model.ScenarioInputs.reference_dir = reference_dir
    model.write(here / model.name, backup=False)
    print(f'{module.__name__}.py -> {(here / model.name).relative_to(here.parent)}')
    model.close()
