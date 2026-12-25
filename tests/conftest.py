import site
from pathlib import Path

import pytest

# Local dev convenience: deps vendored to .deps/ (normal setup: `pip install -e .[dev]`).
_deps = Path(__file__).resolve().parents[1] / ".deps"
if _deps.is_dir():
    site.addsitedir(str(_deps))

from traceops.config import Limits  # noqa: E402
from traceops.sandbox import ReadOnlyDB  # noqa: E402
from traceops.seed import seed  # noqa: E402
from traceops.tracing import TraceStore  # noqa: E402


@pytest.fixture
def data_db(tmp_path) -> Path:
    return seed(tmp_path / "data.db")


@pytest.fixture
def db(data_db):
    d = ReadOnlyDB(data_db, Limits())
    yield d
    d.close()


@pytest.fixture
def store(tmp_path) -> TraceStore:
    return TraceStore(tmp_path / "traces.db")
