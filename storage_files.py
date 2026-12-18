"""Server-controlled paths only. Treat links, junctions and file aliases as unsafe."""

from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import tempfile
from uuid import UUID

LIVE = Path(__file__).absolute().parent / "storage"
LOCATIONS = {"upload": ("uploads", ".json"), "repair": ("repair_scripts", ".sql")}


class UnsafePath(OSError):
    pass


class InvalidFile(OSError):
    pass


def check_path(path, *, directory=False):
    for part in [*reversed(path.parents), path]:
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise UnsafePath()
        if part != path or directory:
            if not stat.S_ISDIR(info.st_mode):
                raise UnsafePath()
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise UnsafePath()
    if path.resolve() != path:
        raise UnsafePath()
    return path


def disposable_root(root):
    check_path(root, directory=True)
    if (root.parent != Path(tempfile.gettempdir()).absolute()
            or not re.fullmatch(r"paywall_test_[0-9a-f]{32}", root.name)
            or root.is_relative_to(LIVE.resolve())
            or LIVE.resolve().is_relative_to(root)):
        raise UnsafePath()
    return root


class Storage:
    def __init__(self, target, root):
        self.target = target
        self.root = Path(root).absolute()
        check_path(self.root, directory=True)
        if target == "test":
            disposable_root(self.root)
        elif target != "development" or self.root != LIVE:
            raise UnsafePath()
        for name in ("uploads", "repair_scripts", "diagnostic_scripts"):
            folder = check_path(self.root / name, directory=True)
            folder.mkdir(exist_ok=True)

    def diagnostic(self):
        return check_path(self.root / "diagnostic_scripts" / "diagnostic.sql")

    def path(self, file, *, staged=False):
        key = file["storage_key"]
        if not isinstance(key, UUID) or key.version != 4 or file["kind"] not in LOCATIONS:
            raise UnsafePath()
        folder, suffix = LOCATIONS[file["kind"]]
        name = key.hex + suffix + (".part" if staged else "")
        return check_path(self.root / folder / name)

    def stage(self, file, data):
        output = self.path(file, staged=True).open("xb")
        try:
            with output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
        except OSError:
            # Exclusive creation succeeded and no database insert has started.
            self.path(file, staged=True).unlink(missing_ok=True)
            raise

    def read(self, file, *, staged=False):
        path = self.path(file, staged=staged)
        if path.stat().st_size != file["expected_size"]:
            raise InvalidFile()
        data = path.read_bytes()
        if len(data) != file["expected_size"] or sha256(data).digest() != file["sha256"]:
            raise InvalidFile()
        return data

    def publish(self, file):
        # Windows rename refuses to overwrite an existing file. A previous
        # transaction may have already moved it before losing its connection.
        try:
            self.read(file)
        except FileNotFoundError:
            self.read(file, staged=True)
            self.path(file, staged=True).rename(self.path(file))
            self.read(file)

    def delete(self, file):
        self.path(file).unlink(missing_ok=True)
        self.path(file, staged=True).unlink(missing_ok=True)
