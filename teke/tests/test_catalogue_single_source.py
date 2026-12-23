from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'teke' / 'src'))

from ms import core  # noqa: E402


def test_operation_catalogue_has_one_authoritative_path():
    authoritative = ROOT / 'teke' / 'catalogue' / 'operations.json.gz'
    duplicate = ROOT / 'teke' / 'src' / 'ms' / 'data' / 'operations.json.gz'
    assert core._DATA_PATH == authoritative
    assert authoritative.is_file()
    assert not duplicate.exists()
    assert core.get_operation('agent_get_position') is not None
