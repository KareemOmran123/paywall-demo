"""Local operator actions. Only the explicitly listed fields cross the HTTP boundary."""

import base64
import json
import os
import re
from tempfile import NamedTemporaryFile
from threading import Lock

import psycopg

import catalog
from diagnostics import unique_fields
from sessions import RequestError
from storage_files import check_path, InvalidFile

SETTINGS = {
    "reports": ("unpaid_expiry_seconds",),
    "uploads": ("max_size_mb",),
    "diagnostics": ("critical_threshold", "warning_threshold",
                    "critical_score_deduction", "warning_score_deduction"),
}
CONFIG_LOCK = Lock()


def settings(config):
    return {key: config[group][key] for group, keys in SETTINGS.items() for key in keys}


def save_settings(path, load, validate, values):
    with CONFIG_LOCK:
        check_path(path)
        config = load()
        if values.keys() != settings(config).keys():
            raise ValueError
        for group, keys in SETTINGS.items():
            config[group].update({key: values[key] for key in keys})
        try:
            validate(config)
        except RuntimeError:
            raise RequestError(400, "Check setting ranges and keep critical above warning.") from None

        output = NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
        try:
            with output:
                json.dump(config, output, indent=2)
                output.write("\n")
                output.flush()
                os.fsync(output.fileno())
            os.replace(output.name, path)
        except Exception:
            os.unlink(output.name)
            raise


def overview(app, saved):
    with app.connect() as conn:
        categories = conn.execute("""
            SELECT code, name, description, display_order, active
            FROM diagnostic_categories ORDER BY display_order, code
        """).fetchall()
        products = conn.execute("""
            SELECT code, category_code, name, description, price_minor, active
            FROM diagnostic_products ORDER BY category_code, code
        """).fetchall()
        versions = conn.execute("""
            SELECT product_code, version, evaluator, processing, active,
                   published_at IS NOT NULL AS published
            FROM diagnostic_script_versions ORDER BY product_code, version DESC
        """).fetchall()
    return dict(categories=categories, products=products, versions=versions,
                settings=settings(saved), running=settings(app.config))


def apply(app, body, path, load, validate):
    try:
        fields = json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields)
        if not isinstance(fields, dict):
            raise ValueError
        action = fields.pop("action")
        if action == "settings":
            save_settings(path, load, validate, fields)
        else:
            with app.connect() as conn:
                change_catalog(conn, app.storage, action, fields)
    except psycopg.IntegrityError:
        raise RequestError(409, "Check for duplicate entries or missing catalog references.") from None
    except (ValueError, KeyError, RecursionError, InvalidFile):
        raise RequestError(400, "Invalid fields, script or version state.") from None
    return {"saved": True}


def change_catalog(conn, storage, action, fields):
    def take(key, kind=str):
        value = fields.pop(key)
        if type(value) is not kind:
            raise ValueError
        if kind is str and not value.isprintable():
            raise ValueError
        return value

    def code(key):
        value = take(key)
        if not re.fullmatch("[a-z][a-z0-9-]{0,47}", value):
            raise ValueError
        return value

    product = code("code")
    if action in ("create_category", "update_category", "create_product", "update_product"):
        name = take("name").strip()
        description = take("description").strip()
        category = action.endswith("category")
        if not 1 <= len(name) <= (100 if category else 120) or len(description) > 500:
            raise ValueError
        if category:
            order = take("display_order", int)
            if not 0 <= order <= 2147483647:
                raise ValueError
            if action == "create_category":
                catalog.create_category(conn, product, name, order, description)
            else:
                catalog.update_category(conn, product, name, order, description, take("active", bool))
        else:
            price = take("price_minor", int)
            if not description or not 50 <= price <= 99_999_999:
                raise ValueError
            if action == "create_product":
                catalog.create_product(conn, product, code("category_code"), name, description, price)
            else:
                catalog.update_product(conn, product, name, description, price, take("active", bool))
    elif action in ("draft", "publish", "activate"):
        version = take("version", int)
        if not 1 <= version <= 2147483647:
            raise ValueError
        if action == "draft":
            filename = take("filename")
            data = base64.b64decode(take("data"), validate=True)
            evaluator = take("evaluator")
            processing = take("processing", dict)
            if fields:
                raise ValueError
            catalog.add_draft(conn, storage, product, version, filename, data, evaluator, processing)
        elif action == "publish":
            catalog.publish(conn, storage, product, version)
        else:
            # The historical seed returns table names, not the required JSON.
            if product == "fragmentation" and version == 1:
                raise ValueError
            catalog.activate(conn, storage, product, version)
    else:
        raise ValueError
    if fields:
        raise ValueError
