import json
from pathlib import Path

import pytest

from diagnostics import analyze, repair_script, validate_contract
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


SECURITY = Path("samples/security-v1.json").read_bytes()
DEDUCTIONS = {"critical_score_deduction": 25, "warning_score_deduction": 10}


def assess(body):
    return analyze(body, DEDUCTIONS, code="security", version=1, evaluator="security-v1")


@pytest.mark.parametrize("name", ["fragmentation-v2", "security-v1"])
def test_downloadable_example_matches_json_without_executing_sql(name):
    script = (Path("storage/diagnostic_scripts") / (name + ".sql")).read_text(encoding="utf-8")
    select, = [line for line in script.splitlines() if line and not line.startswith("--")]
    assert select.startswith("SELECT N'") and select.endswith("' AS diagnostic_json;")
    sample = (Path("samples") / (name + ".json")).read_bytes()
    assert json.loads(select.split("'")[1]) == json.loads(sample)
    if name == "fragmentation-v2":
        assert analyze(sample, RULES, version=2)["health_score"] == 70


def test_security_rules_and_healthy_boundaries():
    result = assess(SECURITY)
    assert (result["health_score"], result["critical_issues"], result["warnings"]) == (40, 2, 1)
    assert [item["severity"] for item in result["observations"]] == ["Critical", "Critical", "Warning", "Healthy"]
    assert "permissions" in result["issues"][0] and "owner" in result["issues"][1]
    assert "TRUSTWORTHY" in result["issues"][2]
    assert result["scoring"] == DEDUCTIONS
    data = json.loads(SECURITY)
    for value, score in [(True, 30), (False, 100)]:
        data["checks"] = dict.fromkeys(data["checks"], value)
        result = assess(json.dumps(data).encode())
        assert result["health_score"] == score
        assert len(result["issues"]) == len(result["repair_commands"]) == (4 if value else 0)
        assert all(not line or line.startswith(b"-- ") for line in repair_script("demo", result).splitlines())


@pytest.mark.parametrize("body", [
    b"{}", b"[]", b"null", b"broken", b"\xff", b'{"tables":[]}',
    SECURITY.replace(b'"security"', b'"fragmentation"'),
    SECURITY.replace(b'"diagnostic_version": 1', b'"diagnostic_version": true'),
    SECURITY.replace(b'"diagnostic_version": 1', b'"diagnostic_version": 1.0'),
    SECURITY.replace(b'"diagnostic_version": 1,', b''),
    SECURITY.replace(b'"diagnostic_code": "security",', b''),
    SECURITY.replace(b'"checks":', b'"extra":0,"checks":'),
    SECURITY.replace(b'"checks":', b'"checks":{},"checks":'),
    SECURITY.replace(b'"guest_access": false', b'"other": true'),
    SECURITY.replace(b'"guest_access":', b'"guest_access":true,"guest_access":'),
    SECURITY.replace(b'"DemoDB"', b'"a\\nb"'),
    SECURITY.replace(b'"DemoDB"', b'"' + b'x' * 129 + b'"'),
] + [SECURITY.replace(b'false', v) for v in (b'0', b'1', b'null', b'NaN', b'"false"', b'{}', b'[]')])
def test_security_rejects_malformed_outputs(body):
    with pytest.raises(ValueError):
        assess(body)


@pytest.mark.parametrize("name", ["a\nDROP", "a\rGO", "a\x00b", "a\u2028b", "$(command)", "X"*129])
def test_unsafe_repair_identifier(name):
    with pytest.raises(ValueError):
        analyze(json.dumps({"tables": [{"table_name": name, "fragmentation": 99}]}).encode(), RULES)


def test_comment_and_bracket_escaping():
    table = {"table_name": "T]; DROP TABLE X; --", "fragmentation": 99}
    result = analyze(json.dumps({"tables": [table]}).encode(), RULES)
    script = repair_script("demo", result)
    assert b"-- ALTER INDEX ALL ON [dbo].[T]]; DROP TABLE X; --] REBUILD;" in script
    assert all(not line or line.startswith(b"-- ") for line in script.splitlines())


@pytest.mark.parametrize("evaluator,rules", [
    ("untrusted", {}), ("fragmentation-v1", {"source": "../file"}),
    ("security-v1", {}), ("security-v1", dict(DEDUCTIONS, other="expr")),
] + [("security-v1", dict(DEDUCTIONS, warning_score_deduction=n)) for n in (-1, True, 1.5, 101, "1")])
def test_reject_untrusted_processing(evaluator, rules):
    with pytest.raises(ValueError):
        validate_contract(evaluator, rules)
