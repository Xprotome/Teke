import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_fst_c_abi_header_compiles_with_gcc():
    gcc = shutil.which('gcc')
    if gcc is None:
        pytest.skip('GCC is required for the C parser toolchain')
    subprocess.run(
        [gcc, '-std=c11', '-Wall', '-Wextra', '-Werror', '-fsyntax-only',
         '-I', str(ROOT / 'lib' / 'fst' / 'include'),
         str(ROOT / 'lib' / 'fst' / 'tests' / 'header_smoke.c')],
        check=True,
        cwd=ROOT,
    )
