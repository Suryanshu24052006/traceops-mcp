from pathlib import Path

import pytest

from traceops.config import Limits
from traceops.sandbox import ReadOnlyDB
from traceops.seed import seed
from traceops.tracing import TraceStore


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
