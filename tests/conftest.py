import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobagent.config import load_profile  # noqa: E402


@pytest.fixture(scope="session")
def profile():
    return load_profile()
