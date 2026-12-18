from pathlib import Path
from uuid import uuid4

import pytest

from storage_files import LIVE, Storage, UnsafePath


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
