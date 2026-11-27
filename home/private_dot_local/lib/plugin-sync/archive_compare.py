"""Compare an installed file tree with the contents of a supplied ZIP."""

import hashlib
import os
import stat
import zlib
import zipfile
from contextlib import ExitStack, contextmanager
from pathlib import Path, PurePosixPath, PureWindowsPath


def digest(stream):
    checksum = hashlib.sha256()
    for chunk in iter(lambda: stream.read(64 * 1024), b""):
        checksum.update(chunk)
    return checksum.digest()


def relative_path(name):
    if not isinstance(name, str) or "\\" in name or PureWindowsPath(name).drive:
        raise ValueError("expected a relative POSIX path")
    if any(part in ("", ".", "..") for part in name.split("/")) or "\x00" in name:
        raise ValueError("expected a relative path with unambiguous components")
    return PurePosixPath(name)


def archive_files(bundle):
    packaged = {}
    directories = set()
    declared = set()
    for member in bundle.infolist():
        raw = member.orig_filename
        name = relative_path(raw.removesuffix("/") if member.is_dir() else raw)
        kind = stat.S_IFMT(member.external_attr >> 16) if member.create_system == 3 else 0
        if kind and kind != (stat.S_IFDIR if member.is_dir() else stat.S_IFREG):
            raise ValueError(f"unsupported ZIP member type: {name}")
        if name in declared or any(parent in packaged for parent in name.parents):
            raise ValueError(f"ambiguous ZIP member: {name}")
        declared.add(name)
        directories.update(name.parents)
        if member.is_dir():
            if member.file_size != 0:
                raise ValueError(f"ZIP directory declares file content: {name}")
            directories.add(name)
            continue
        if name in directories:
            raise ValueError(f"ZIP member is both a file and directory: {name}")
        with bundle.open(member) as stream:
            packaged[name] = digest(stream)
    manifests = [p for p in packaged if p.parts[-2:] == (".claude-plugin", "plugin.json")]
    if not packaged or len(manifests) > 1:
        raise ValueError("empty archive or ambiguous plugin root")
    root = manifests[0].parents[1] if manifests else PurePosixPath(".")
    return {p.relative_to(root).as_posix(): h for p, h in packaged.items()}


@contextmanager
def directory(path, parent=None):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


@contextmanager
def regular_file(path, parent):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    descriptor = os.open(path, flags, dir_fd=parent)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ValueError(f"expected a regular file: {path}")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            yield stream
    finally:
        os.close(descriptor)


def installed_files(parent, expected, prefix=PurePosixPath(".")):
    for name in os.listdir(parent):
        path = prefix / name
        mode = os.stat(name, dir_fd=parent, follow_symlinks=False).st_mode
        if stat.S_ISDIR(mode):
            with directory(name, parent) as child:
                yield from installed_files(child, expected, path)
        elif stat.S_ISREG(mode):
            relative_name = path.as_posix()
            if prefix.name == "__pycache__" and path.suffix == ".pyc" and relative_name not in expected:
                continue
            with regular_file(name, parent) as stream:
                yield relative_name, digest(stream)
        else:
            raise ValueError(f"unsupported installed entry: {path}")


def compare_archive(store: Path, archive: str, installed: Path, *, used_installations=None) -> dict:
    """Return file differences, refusing reused roots when given a shared set."""
    path = relative_path(archive)
    with ExitStack() as stack:
        parent = stack.enter_context(directory(os.path.realpath(store, strict=True)))
        for part in path.parts[:-1]:
            parent = stack.enter_context(directory(part, parent))
        mode = os.stat(path.name, dir_fd=parent, follow_symlinks=False).st_mode
        if not stat.S_ISREG(mode):
            raise ValueError(f"expected a regular file: {path.name}")
        stream = stack.enter_context(regular_file(path.name, parent))
        try:
            with zipfile.ZipFile(stream) as bundle:
                expected = archive_files(bundle)
        except (zipfile.BadZipFile, RuntimeError, EOFError, zlib.error) as error:
            raise ValueError("cannot read ZIP contents") from error
    with directory(installed) as root:
        if used_installations is not None:
            directory_stat = os.fstat(root)
            identity = (directory_stat.st_dev, directory_stat.st_ino)
            if identity in used_installations:
                raise ValueError("installed copy reused for distinct rows")
            used_installations.add(identity)
        actual = dict(installed_files(root, expected))
    groups = {
        "missing": sorted(expected.keys() - actual.keys()),
        "extra": sorted(actual.keys() - expected.keys()),
        "changed": sorted(n for n in expected.keys() & actual.keys() if expected[n] != actual[n]),
    }
    return {group: paths for group, paths in groups.items() if paths}
