from pathlib import Path
from uuid import uuid4

import pytest

import catalog
from storage_files import InvalidFile, LIVE, MAX_SCRIPT_BYTES, Storage, UnsafePath, validate_script


def test_only_disposable_storage(root):
    for unsafe in [LIVE, LIVE / "uploads", LIVE.parent, root / "..", Path(".")]:
        with pytest.raises(UnsafePath):
            Storage("test", unsafe)
    store = Storage("test", root)
    for kind, key in [("../uploads", uuid4()), ("repair", "../path")]:
        with pytest.raises(UnsafePath):
            store.path(dict(kind=kind, storage_key=key))


def test_linked_storage_rejected(root, tmp_path):
    store = Storage("test", root)
    uploads = root / "uploads"
    uploads.rmdir()
    if hasattr(Path, "is_junction") and root.drive:
        import _winapi
        _winapi.CreateJunction(str(tmp_path), str(uploads))
    else:
        uploads.symlink_to(tmp_path, target_is_directory=True)
    try:
        file = dict(kind="upload", storage_key=uuid4())
        for operation in (lambda: store.stage(file, b"data"), lambda: store.delete(file),
                          lambda: store.read(file)):
            with pytest.raises(UnsafePath):
                operation()
        assert not list(tmp_path.iterdir())
    finally:
        if uploads.is_symlink():
            uploads.unlink()
        else:
            uploads.rmdir()


@pytest.mark.parametrize("name", [
    "../x.sql", "C:\\other.sql", "folder/name.sql", "NUL.sql", "cOm1.sql", "x.sql.exe",
    "file.sql:other", "x\n.sql", "CON.sql", "A"*101 + ".sql", "", None,
])
def test_unsafe_script_names_rejected_before_database_or_disk(root, name):
    storage = Storage("test", root)
    with pytest.raises(ValueError, match="filename"):
        catalog.add_draft(None, storage, "audit", 1, name, b"-- example", "fragmentation-v1", {"source":"diagnostics"})
    with pytest.raises(UnsafePath):
        storage.script_path(dict(product_code="audit", version=1, artifact_name=name))
    assert not list((root / "diagnostic_scripts").iterdir())


def test_script_content_boundaries_and_exclusive_create(root):
    from hashlib import sha256

    for content in (b"", b"   ", b"\x00", b"\xff", b"A" * (MAX_SCRIPT_BYTES + 1)):
        with pytest.raises(InvalidFile):
            validate_script(content)
    validate_script(b"A" * MAX_SCRIPT_BYTES)
    storage = Storage("test", root)
    data = b"-- original"
    row = dict(product_code="audit", version=1, artifact_name="audit-v1.sql", artifact_sha256=sha256(data).digest())
    storage.save_script(row, data)
    storage.save_script(row, data)
    with pytest.raises(InvalidFile):
        storage.save_script(dict(row, artifact_sha256=sha256(b"other").digest()), b"other")
    assert storage.read_script(row) == data
    with pytest.raises(UnsafePath):
        storage.script_path(dict(row, product_code="../audit", artifact_name="../audit-v1.sql"))
    (root / "alias.sql").hardlink_to(storage.script_path(row))
    with pytest.raises(UnsafePath):
        storage.read_script(row)
