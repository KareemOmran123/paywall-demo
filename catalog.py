"""PostgreSQL catalog operations. Callers own the transaction, including activation."""

from hashlib import sha256
import re

from psycopg.types.json import Jsonb

from diagnostics import validate_contract
from sessions import RequestError
from storage_files import artifact_name, UnsafePath, validate_script

# The original unqualified endpoints have exactly one compatibility mapping.
LEGACY_SELECTION = ("fragmentation", 2)
ELIGIBLE = """
    FROM diagnostic_categories c
    JOIN diagnostic_products p ON p.category_code = c.code
    JOIN diagnostic_script_versions v ON v.product_code = p.code
    WHERE c.active AND p.active AND v.active AND v.published_at IS NOT NULL
"""


def selection(code, version):
    if code is None and version is None:
        return None
    if not isinstance(version, str) or not re.fullmatch("[1-9][0-9]{0,9}", version):
        raise RequestError(400, "Invalid diagnostic version.")
    try:
        artifact_name(code, int(version))
    except UnsafePath:
        raise RequestError(400, "Invalid diagnostic selection.") from None
    return code, int(version)


def listing(conn):
    rows = conn.execute("""
        SELECT c.code AS category, c.name AS category_name, c.description AS category_description,
               p.code, p.name, p.description, p.price_minor, p.currency, v.version
    """ + ELIGIBLE + " ORDER BY c.display_order, c.code, p.name, p.code")
    categories = {}
    for row in rows:
        code = row["category"]
        if code not in categories:
            categories[code] = dict(code=code, name=row["category_name"],
                                    description=row["category_description"], products=[])
        categories[code]["products"].append({field: row[field] for field in (
            "code", "name", "description", "price_minor", "currency", "version")})
    return {"categories": list(categories.values())}


def available(conn):
    return conn.execute("SELECT 1 " + ELIGIBLE + " LIMIT 1").fetchone() is not None


def selected(conn, storage, code, version):
    # Hold the eligibility and price stable through download or report commit.
    row = conn.execute("""
        SELECT p.name, p.price_minor, p.currency, v.*
    """ + ELIGIBLE + " AND p.code = %s AND v.version = %s FOR SHARE OF c, p, v",
                       (code, version)).fetchone()
    if not row:
        raise RequestError(409, "Diagnostic no longer active. Choose a current version.")
    try:
        validate_contract(row["evaluator"], row["processing"])
        return row, storage.read_script(row)
    except (ValueError, OSError):
        raise RequestError(503, "Diagnostic unavailable. Please retry later.") from None


# Management operations run inside the local operator's transaction.
def create_category(conn, code, name, order, description=""):
    conn.execute("""
        INSERT INTO diagnostic_categories(code, name, display_order, description)
        VALUES (%s, %s, %s, %s)
    """, (code, name, order, description))


def update_category(conn, code, name, order, description, active):
    if not conn.execute("""
        UPDATE diagnostic_categories SET name=%s, display_order=%s, description=%s,
            active=%s, updated_at=clock_timestamp() WHERE code=%s
    """, (name, order, description, active, code)).rowcount:
        raise ValueError("Unknown category")


def _validate_price(price_minor):
    if type(price_minor) is not int or not 1 <= price_minor <= 2147483647:
        raise ValueError("Expected positive USD cents")


def create_product(conn, code, category, name, description, price_minor):
    _validate_price(price_minor)
    conn.execute("""
        INSERT INTO diagnostic_products(code, category_code, name, description, price_minor)
        VALUES (%s, %s, %s, %s, %s)
    """, (code, category, name, description, price_minor))


def update_product(conn, code, name, description, price_minor, active):
    _validate_price(price_minor)
    if not conn.execute("""
        UPDATE diagnostic_products SET name=%s, description=%s, price_minor=%s,
            active=%s, updated_at=clock_timestamp() WHERE code=%s
    """, (name, description, price_minor, active, code)).rowcount:
        raise ValueError("Unknown product")


def add_draft(conn, storage, code, version, filename, data, evaluator, processing):
    # The original name is only validated. It is never persisted or joined to a path.
    if (not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.sql", filename)
            or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])\.sql", filename)):
        raise ValueError("Unsafe SQL filename")
    validate_contract(evaluator, processing)
    name = artifact_name(code, version)
    validate_script(data)
    # A failed file write must roll back the draft even if a caller recovers.
    with conn.transaction():
        row = conn.execute("""
            INSERT INTO diagnostic_script_versions
                (product_code, version, artifact_name, artifact_sha256, evaluator, processing)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING *
        """, (code, version, name, sha256(data).digest(), evaluator, Jsonb(processing))).fetchone()
        storage.save_script(row, data)


def _verified_version(conn, storage, code, version):
    row = conn.execute("""
        SELECT * FROM diagnostic_script_versions
        WHERE product_code=%s AND version=%s FOR UPDATE
    """, (code, version)).fetchone()
    if not row:
        raise ValueError("Unknown version")
    validate_contract(row["evaluator"], row["processing"])
    validate_script(storage.read_script(row))
    return row


def publish(conn, storage, code, version):
    if _verified_version(conn, storage, code, version)["published_at"]:
        raise ValueError("Version already published")
    conn.execute("""
        UPDATE diagnostic_script_versions SET published_at=clock_timestamp()
        WHERE product_code=%s AND version=%s
    """, (code, version))


def activate(conn, storage, code, version):
    conn.execute("SELECT code FROM diagnostic_products WHERE code=%s FOR NO KEY UPDATE", (code,))
    row = _verified_version(conn, storage, code, version)
    if not row["published_at"]:
        raise ValueError("Publish the version first")
    if row["active"]:
        return
    conn.execute("""
        UPDATE diagnostic_script_versions SET active=false WHERE product_code=%s AND active
    """, (code,))
    conn.execute("""
        UPDATE diagnostic_script_versions SET active=true, activated_at=clock_timestamp()
        WHERE product_code=%s AND version=%s
    """, (code, version))
