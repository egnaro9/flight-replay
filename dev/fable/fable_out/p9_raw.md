=== FILE: tests/conftest.py ===
```python
"""Shared fixtures. Adds the repo root and the tests directory to sys.path."""
import os
import sys
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")

REPO = Path(__file__).resolve().parents[1]
for _p in (str(REPO), str(Path(__file__).resolve().parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402

import synth  # noqa: E402


@pytest.fixture(scope="session")
def repo_root():
    return REPO


@pytest.fixture(scope="session")
def ascent():
    """Truth of a 