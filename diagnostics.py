"""Trusted, fictional evaluators. Nothing here executes SQL."""

import json


def identifier(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 128
            or not value.isprintable()):
        raise ValueError("Invalid identifier")
    return value


def unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate field")
    return data


def validate_contract(evaluator, processing):
    if evaluator == "fragmentation-v1" and processing == {"source": "diagnostics"}:
        return
    if (evaluator == "security-v1" and isinstance(processing, dict)
            and processing.keys() == {"critical_score_deduction", "warning_score_deduction"}
            and all(type(value) is int and 0 <= value <= 100 for value in processing.values())):
        return
    raise ValueError("Unsupported diagnostic contract")


def analyze(body, settings, *, code="fragmentation", version=1, evaluator="fragmentation-v1"):
    data = json.loads(body.decode("utf-8-sig"), object_pairs_hook=unique_fields)
    if not isinstance(data, dict):
        raise ValueError("Expected diagnostic object")
    if "diagnostic_code" in data or "diagnostic_version" in data:
        if (data.pop("diagnostic_code", None) != code
                or type(data.get("diagnostic_version")) is not int
                or data.pop("diagnostic_version") != version):
            raise ValueError("Wrong product or version")
    elif code != "fragmentation" or version not in (1, 2) or evaluator != "fragmentation-v1":
        raise ValueError("Missing product or version")

    metadata = {}
    if "database_name" in data:
        metadata["database_name"] = identifier(data.pop("database_name"))
    if evaluator == "fragmentation-v1":
        observations, issues, commands = fragmentation(data, settings)
        metadata["table_count"] = len(observations)
    elif evaluator == "security-v1":
        observations, issues, commands = security(data)
        metadata["check_count"] = len(observations)
    else:
        raise ValueError("Unsupported evaluator")
    critical = sum(item["severity"] == "Critical" for item in observations)
    warnings = sum(item["severity"] == "Warning" for item in observations)
    score = 100 - critical * settings["critical_score_deduction"] - warnings * settings["warning_score_deduction"]
    return {
        "diagnostic_code": code, "diagnostic_version": version,
        "generator_version": 1, "result_schema_version": 1,
        "metadata": metadata, "scoring": settings.copy(), "observations": observations,
        "health_score": max(0, score), "critical_issues": critical, "warnings": warnings,
        "issues": issues, "repair_commands": commands,
    }


def fragmentation(data, settings):
    if data.keys() != {"tables"} or not isinstance(data["tables"], list):
        raise ValueError("Expected diagnostic tables")

    observations, issues, commands = [], [], []
    for table in data["tables"]:
        if not isinstance(table, dict) or table.keys() - {"table_name", "object_id", "fragmentation"}:
            raise ValueError("Invalid table")
        name = identifier(table.get("table_name"))
        if "$(" in name:
            raise ValueError("SQLCMD substitution is not supported")
        if "object_id" in table:
            oid = table["object_id"]
            if type(oid) is not int or not -(2**31) <= oid < 2**31:
                raise ValueError("Invalid object ID")
        fragmentation = table.get("fragmentation")
        if type(fragmentation) not in (int, float) or not 0 <= fragmentation <= 100:
            raise ValueError("Invalid fragmentation")
        if fragmentation >= settings["critical_threshold"]:
            severity, recommendation = "Critical", "REBUILD"
        elif fragmentation >= settings["warning_threshold"]:
            severity, recommendation = "Warning", "REORGANIZE"
        else:
            severity, recommendation = "Healthy", None
        observations.append(dict(table, severity=severity, recommendation=recommendation))
        if recommendation:
            issues.append(f"{name}: {fragmentation}% fragmentation ({severity})")
            safe_name = name.replace("]", "]]")
            commands.append(f"ALTER INDEX ALL ON [dbo].[{safe_name}] {recommendation};")

    return observations, issues, commands


# No permission, principal, SQL fragment or database identifier comes from JSON.
SECURITY_CHECKS = {
    "public_write_access": ("Critical", "Public role has excessive write permissions",
                            "REVOKE UPDATE ON [dbo].[DemoOrders] FROM [public];"),
    "excessive_owners": ("Critical", "DemoReader has unnecessary owner privileges",
                         "ALTER ROLE [db_owner] DROP MEMBER [DemoReader];"),
    "trustworthy_enabled": ("Warning", "TRUSTWORTHY is enabled",
                            "ALTER DATABASE CURRENT SET TRUSTWORTHY OFF;"),
    "guest_access": ("Warning", "Guest access is enabled", "REVOKE CONNECT FROM [guest];"),
}


def security(data):
    checks = data.get("checks")
    if (data.keys() != {"checks"} or not isinstance(checks, dict)
            or checks.keys() != SECURITY_CHECKS.keys()
            or any(type(value) is not bool for value in checks.values())):
        raise ValueError("Expected four boolean security checks")
    observations, issues, commands = [], [], []
    for key, (severity, finding, command) in SECURITY_CHECKS.items():
        flagged = checks[key]
        observations.append(dict(check=key, flagged=flagged,
                                 severity=severity if flagged else "Healthy",
                                 recommendation=command if flagged else None))
        if flagged:
            issues.append(f"{finding} ({severity})")
            commands.append(command)
    return observations, issues, commands


def repair_script(report_id, result):
    lines = [
        "-- Database Repair Script",
        f"-- Report ID: {report_id}",
        f"-- Diagnostic: {result['diagnostic_code']} v{result['diagnostic_version']}",
        "-- Generated by Paywall Demo",
        "-- DEMONSTRATION PURPOSES ONLY",
        "-- All commands are disabled for safety",
        "",
    ]
    for command in result["repair_commands"]:
        lines.extend(f"-- {line}" for line in command.splitlines())
    if not result["repair_commands"]:
        lines.append("-- No repair commands required under demo rules.")
    return "\n".join(lines).encode()
