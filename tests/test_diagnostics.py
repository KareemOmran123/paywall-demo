import json
from pathlib import Path

import pytest

from diagnostics import analyze, repair_script
from server import CONFIG

RULES = CONFIG["diagnostics"]


@pytest.mark.parametrize("name,score,critical,warnings", [
    ("database_ouput.json", 70, 1, 1), ("scoring_test.json", 50, 2, 1)
])
def test_samples(name, score, critical, warnings):
    result = analyze((Path("samples") / name).read_bytes(), RULES)
    assert (result["health_score"], result["critical_issues"], result["warnings"]) == (score, critical, warnings)
    assert result["observations"][-1]["severity"] == "Healthy"
    assert len(result["repair_commands"]) == len(result["issues"]) == critical + warnings
    script = repair_script("demo", result)
    assert all(not line or line.startswith(b"-- ") for line in script.splitlines())


def test_thresholds_and_floor():
    tables = [{"table_name": "a]b", "fragmentation": n} for n in [29.9, 30, 69.99, 70] + [100]*5]
    result = analyze(json.dumps({"tables": tables}).encode(), RULES)
    assert result["health_score"] == 0
    assert result["warnings"] == 2 and result["critical_issues"] == 6
    assert "[a]]b] REORGANIZE;" in result["repair_commands"][0]
    assert result["repair_commands"][2].endswith("REBUILD;")


@pytest.mark.parametrize("body", [
    b"bad", b"\xff", b"[]", b"{}", b'{"tables":null}', b'{"tables":[[]]}',
    b'{"tables":[{}]}', b'{"tables":[],"tables":[]}', b'{"tables":[],"other":1}',
    b'{"tables":[{"table_name":"a\\nb","fragmentation":2}]}',
    b'{"tables":[{"table_name":null,"fragmentation":2}]}',
    b'{"tables":[{"table_name":"a","object_id":true,"fragmentation":0}]}',
] + [b'{"tables":[{"table_name":"a","fragmentation":' + v + b'}]}'
     for v in (b"true", b"false", b"NaN", b"Infinity", b"1e999", b"-1", b"101", b'"30"', b"null")])
def test_bad_upload(body):
    with pytest.raises(ValueError):
        analyze(body, RULES)
