from unittest.mock import MagicMock

import pytest

import database
from conftest import schema_ddl
from migrate import migrations

BASE = "host=localhost port=5432 dbname=paywall_demo_test user=paywall_app"


@pytest.mark.parametrize("value", [
    None, "", " ", BASE.replace("_test", ""), BASE.replace("_test", "_other"),
    BASE.replace("paywall_app", "postgres"), BASE + " port=5432",
    BASE + " service=other", BASE + " options='-c role=other'",
    BASE + " hostaddr=127.0.0.1", BASE.replace("localhost", "remote"),
    BASE.replace("5432", "1234"), BASE + " dbname=paywall_demo_test",
    "postgresql://paywall_app@localhost/paywall_demo_test?host=localhost",
    BASE + " database=other", BASE.replace("localhost", "localhost,remote"),
])
def test_reject_before_connect(monkeypatch, value):
    monkeypatch.setenv("DATABASE_URL", BASE)
    if value is None:
        monkeypatch.delenv("DATABASE_URL_TEST", raising=False)
    else:
        monkeypatch.setenv("DATABASE_URL_TEST", value)
    connect = MagicMock()
    monkeypatch.setattr(database.psycopg, "connect", connect)
    with pytest.raises(RuntimeError, match="DATABASE_URL_TEST"):
        database.get_connection("test")
    connect.assert_not_called()


@pytest.mark.parametrize("change", [
    dict(db="paywall_demo"), dict(actor="other"), dict(login="other"),
    dict(address="10.0.0.1"), dict(port=6543),
])
def test_wrong_live_identity_blocks_destructive_operation(change):
    conn = MagicMock()
    identity = dict(db="paywall_demo_test", actor="paywall_app", login="paywall_app",
                    address="127.0.0.1", port=5432)
    conn.execute.return_value.fetchone.return_value = identity | change
    with pytest.raises(RuntimeError, match="mismatch"):
        schema_ddl(conn, "demo_test_" + "a" * 32, drop=True)
    assert conn.execute.call_count == 1
    assert "current_database()" in conn.execute.call_args.args[0]


@pytest.mark.parametrize("name", ["000_bad.sql", "2_bad.sql", "001_duplicate.sql", "003_gap.sql"])
def test_versions(tmp_path, name):
    (tmp_path / "001_first.sql").touch()
    (tmp_path / name).touch()
    with pytest.raises(RuntimeError):
        migrations(tmp_path)
