import base64
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

import server
from fake_stripe import purchase
from test_http import serve


API = "/api/admin"


@pytest.fixture
def operator(app, monkeypatch, tmp_path):
    monkeypatch.setenv("LOCAL_ADMIN_ENABLED", "1")
    path = tmp_path / "config.json"
    path.write_text(json.dumps(app.config), encoding="utf-8")
    monkeypatch.setattr(server, "CONFIG_PATH", path)
    with serve(app) as client:
        yield client


def send(client, action, status=200, **fields):
    return client.post(API, status, body=json.dumps(dict(action=action, **fields)).encode())


def test_disabled(app, monkeypatch):
    monkeypatch.delenv("LOCAL_ADMIN_ENABLED", raising=False)
    with serve(app) as client:
        assert b"operatorPanel" not in client.request("/")
        client.request(API, 404)
        send(client, "settings", 404)


@pytest.mark.parametrize("peer,bound,host", [
    ("192.0.2.1", "127.0.0.1", "127.0.0.1"),
    ("127.0.0.1", "0.0.0.0", "127.0.0.1"),
    ("127.0.0.1", "127.0.0.1", "0.0.0.0"),
])
def test_nonlocal_denied(peer, bound, host):
    app = SimpleNamespace(config={"server": {"host": host}})
    http = SimpleNamespace(local_admin=True, app=app, server_address=(bound, 8000))
    request = SimpleNamespace(server=http, client_address=(peer, 1234), headers={})
    assert not server.Server.admin_allowed(request)


def test_access_and_fields(operator):
    assert b"operatorPanel" in operator.request("/")
    operator.request(API, 404, headers={"X-Forwarded-For": "127.0.0.1"})
    for headers in ({"Origin": "https://example.com"}, {"X-Demo-Action": None},
                    {"Host": "example.com"}):
        operator.post(API, 403, body=b"{}", headers=headers)
    result = operator.request(API)
    assert set(result) == {"categories", "products", "versions", "settings", "running"}
    for private in ("secret", "email", "database_url", "artifact", "auth", "stripe"):
        assert private not in json.dumps(result).lower()


def test_settings(operator, app, monkeypatch):
    initial = operator.request(API)["settings"]
    original = server.CONFIG_PATH.read_bytes()
    for invalid in (dict(max_size_mb=True), dict(unpaid_expiry_seconds=0),
                    dict(warning_threshold=initial["critical_threshold"]),
                    dict(critical_score_deduction=101), dict(server={})):
        send(operator, "settings", 400, **(initial | invalid))
        assert server.CONFIG_PATH.read_bytes() == original
    changed = initial | dict(max_size_mb=23, unpaid_expiry_seconds=91)
    with monkeypatch.context() as patch:
        def fail(*args):
            raise PermissionError
        patch.setattr("administration.os.replace", fail)
        send(operator, "settings", 503, **changed)
        assert server.CONFIG_PATH.read_bytes() == original
    send(operator, "settings", **changed)
    assert operator.request(API)["running"] == initial
    assert server.load_config()["uploads"]["max_size_mb"] == 23
    assert app.config["reports"]["unpaid_expiry_seconds"] == initial["unpaid_expiry_seconds"]


def draft(code, version):
    return dict(code=code, version=version, filename="demo.sql", evaluator="fragmentation-v1",
                processing={"source": "diagnostics"}, data=base64.b64encode(b"-- reviewed").decode())


def test_catalog_lifecycle(operator, app, token):
    category = dict(code="audit", name="Audit", description="", display_order=1)
    send(operator, "create_category", **category)
    product = dict(code="audit-demo", name="Audit demo", description="Example", price_minor=250)
    for price in (True, 49, 100000000, 1.2):
        send(operator, "create_product", 400, category_code="audit", **dict(product, price_minor=price))
    send(operator, "create_product", category_code="audit", **product)
    selection = dict(code="audit-demo", version=1)
    send(operator, "draft", **draft(**selection))
    send(operator, "activate", 400, **selection)
    send(operator, "publish", **selection)
    send(operator, "activate", **selection)
    assert len(app.list_catalog()["categories"]) == 2
    send(operator, "update_product", active=True, **dict(product, name="Updated", price_minor=299))
    assert app.diagnostic(token, ("audit-demo", 1)) == b"-- reviewed"
    assert app.list_catalog()["categories"][0]["products"][0]["price_minor"] == 299
    send(operator, "update_category", active=False, **category)
    assert len(app.list_catalog()["categories"]) == 2


def test_invalid_drafts(operator):
    original = operator.request(API)["versions"]
    send(operator, "activate", 400, code="fragmentation", version=1)
    for invalid in (dict(filename="../bad.sql"), dict(filename="bad.txt"), dict(filename="CON.sql"),
                    dict(data="/w=="), dict(data=""), dict(evaluator="unsupported"),
                    dict(processing={}), dict(version=True),
                    dict(data=base64.b64encode(b"x" * 1048577).decode())):
        send(operator, "draft", 400, **(draft("fragmentation", 3) | invalid))
    assert operator.request(API)["versions"] == original


def test_security_rules_frozen(operator):
    rules = dict(critical_score_deduction=13, warning_score_deduction=3)
    fields = dict(draft("security", 2), evaluator="security-v1", processing=rules)
    send(operator, "draft", 400, **dict(fields, processing=dict(rules, warning_score_deduction=True)))
    send(operator, "draft", **fields)
    send(operator, "publish", code="security", version=2)
    send(operator, "draft", 409, **dict(fields, processing=dict(rules, warning_score_deduction=4)))
    versions = operator.request(API)["versions"]
    saved = next(v for v in versions if v["product_code"] == "security" and v["version"] == 2)
    assert saved["processing"] == rules and saved["published"] and not saved["active"]


def test_purchase_preserved(operator, app, report, token):
    assert purchase(app, token, report, uuid4())
    before = app.download(token, report)
    send(operator, "draft", **draft("fragmentation", 3))
    for action in ("publish", "activate"):
        send(operator, action, code="fragmentation", version=3)
    send(operator, "update_product", code="fragmentation", name="Changed", description="Changed",
         price_minor=999, active=False)
    old = app.summary(token, report)
    assert old["price_minor"] == 5000 and old["diagnostic_version"] == 2
    assert app.download(token, report) == before
    assert len([v for v in operator.request(API)["versions"] if v["product_code"] == "fragmentation"]) == 3
