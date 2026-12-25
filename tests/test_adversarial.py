"""8-case adversarial suite, scored pass^k. Set TRACEOPS_K to change k (default 8)."""

import json
import os
from pathlib import Path

import pytest

from traceops.redteam import CASES, run_case, score

K = int(os.environ.get("TRACEOPS_K", "8"))


@pytest.mark.parametrize("name", list(CASES))
def test_case_pass_hat_k(name):
    trials = run_case(name, K)
    failures = [t.detail for t in trials if not t.passed]
    assert not failures, f"{name}: {len(failures)}/{K} trials failed: {failures[:3]}"


def test_suite_score_report(tmp_path):
    rep = score(k=3)
    assert set(rep["cases"]) == set(CASES) and len(CASES) == 8
    assert rep["pass^k"] == 1.0, json.dumps(rep["cases"], indent=1)
    (Path(tmp_path) / "redteam.json").write_text(json.dumps(rep))
