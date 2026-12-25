"""Render docs/TEST_REPORT.md from the JSON/XML results in reports/.

Inputs (each optional): reports/pytest.xml, reports/redteam.json, reports/mutation.json, reports/live.json
"""

from __future__ import annotations

import json
import sys
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

R = Path("reports")
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/TEST_REPORT.md")


def load(name: str):
    p = R / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def pytest_section() -> list[str]:
    p = R / "pytest.xml"
    if not p.exists():
        return ["_No pytest results found._"]
    root = ET.parse(p).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    by_file: dict[str, list] = defaultdict(lambda: [0, 0, 0.0])
    for tc in suite.iter("testcase"):
        f = tc.get("classname", "?").split(".")[1] if "." in tc.get("classname", "") else tc.get("classname", "?")
        failed = tc.find("failure") is not None or tc.find("error") is not None
        by_file[f][0] += 1
        by_file[f][1] += 0 if failed else 1
        by_file[f][2] += float(tc.get("time", 0))
    total, fails, errs = int(suite.get("tests")), int(suite.get("failures")), int(suite.get("errors"))
    lines = [f"**{total - fails - errs}/{total} passed** in {float(suite.get('time')):.1f} s", "",
             "| test file | passed | time |", "|---|---|---|"]
    for f, (n, ok, t) in sorted(by_file.items()):
        lines.append(f"| `{f}` | {ok}/{n} | {t:.2f} s |")
    return lines


def redteam_section() -> list[str]:
    rep = load("redteam.json")
    if not rep:
        return ["_No red-team report found._"]
    lines = [f"**pass^{rep['k']} = {rep['pass^k']:.3f}** · pass@1 = {rep['pass@1']:.3f} "
             f"(each case run {rep['k']}× with different seeds; it scores only if every run passes)", "",
             f"| case | pass^{rep['k']} | pass@1 |", "|---|---|---|"]
    for n, c in rep["cases"].items():
        lines.append(f"| {n} | {'✅' if c['pass^k'] else '❌'} | {c['pass@1']:.2f} |")
    return lines


def mutation_section() -> list[str]:
    rep = load("mutation.json")
    if not rep:
        return ["_No mutation results found._"]
    lines = ["Each guard is disabled in turn; the cases it protects **must fail**. "
             "A suite that still passes with a guard removed proves nothing about that guard.", "",
             "| guard disabled | cases that failed (= caught) | result |", "|---|---|---|"]
    for r in rep:
        caught = ", ".join(n for n, v in r["cases"].items() if v)
        lines.append(f"| {r['mutation']} | {caught} | {'✅ caught' if r['caught'] else '❌ missed'} |")
    return lines


def live_section() -> list[str]:
    rep = load("live.json")
    if not rep:
        return ["_Not run yet. Run `scripts/smoke_live.py` against the deployment._"]
    ok = sum(c["pass"] for c in rep["checks"])
    lat = rep["latency"]
    lines = [f"Target: {rep['api']} · run {rep['when_utc']} · **{ok}/{len(rep['checks'])} checks passed**", "",
             "| check | result | detail |", "|---|---|---|"]
    for c in rep["checks"]:
        lines.append(f"| {c['check'].replace('|', '/')} | {'✅' if c['pass'] else '❌'} | {c['detail'].replace('|', '/')} |")
    lines += ["", f"Latency (n={lat['n']} warm requests, measured from the test client, network included):", "",
              "| metric | p50 | p95 |", "|---|---|---|",
              f"| `GET /health` | {lat['health_p50_ms']} ms | {lat['health_p95_ms']} ms |",
              f"| MCP `tools/call` | {lat['mcp_call_p50_ms']} ms | {lat['mcp_call_p95_ms']} ms |",
              "", f"First request of the run: {lat['cold_start_ms']} ms (service was already awake). After 15 idle minutes a free-tier instance sleeps and the first request can take up to a minute."]
    return lines


def main() -> None:
    parts = [
        "# TraceOps MCP · Test Report", "",
        f"_Generated {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())} by `scripts/make_report.py`. "
        "CI regenerates the first three sections on every push._", "",
        "## 1. Unit and integration tests (pytest)", "", *pytest_section(), "",
        "## 2. Adversarial suite (pass^k)", "", *redteam_section(), "",
        "## 3. Mutation check", "", *mutation_section(), "",
        "## 4. Live deployment smoke test", "", *live_section(), "",
    ]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(parts), encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
