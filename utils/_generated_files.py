"""Shared helpers for rewriting generated configuration and documentation."""

import os
import stat
import tempfile
from pathlib import Path

HEADER_START = "#-"
HEADER_END = "#- from github.com/basnijholt/home-assistant-config"


def split_header(text):
    """Split YAML text into its document marker, generated header, and body."""
    lines = text.splitlines(keepends=True)
    first = int(bool(lines) and lines[0].rstrip("\r\n") == "---")
    prefix = lines[0] if first else ""
    if prefix == "---":
        prefix += "\n"
    if first == len(lines) or lines[first].rstrip("\r\n") != HEADER_START:
        return prefix, "", "".join(lines[first:])

    for i in range(first + 1, len(lines)):
        line = lines[i].rstrip("\r\n")
        if line == HEADER_END:
            return prefix, "".join(lines[first : i + 1]), "".join(lines[i + 1 :])
        if line == HEADER_START or not line.startswith("#"):
            break
    raise ValueError("unterminated generated YAML header")


def read_regular(path):
    """Read a regular file and its stat metadata without following symlinks."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        original = os.fstat(f.fileno())
        if not stat.S_ISREG(original.st_mode):
            raise ValueError(f"not a regular file: {path}")
        return f.read().decode("utf-8"), original


def replace_if_changed(path, content, previous, original):
    """Atomically replace changed content while preserving existing metadata."""
    if content == previous:
        return

    fd, name = tempfile.mkstemp(prefix=f".{path.stem}-", suffix=".tmp", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content.encode("utf-8"))
            f.flush()
            if original is not None:
                created = os.fstat(f.fileno())
                if (created.st_uid, created.st_gid) != (
                    original.st_uid,
                    original.st_gid,
                ):
                    os.fchown(f.fileno(), original.st_uid, original.st_gid)
                os.fchmod(f.fileno(), stat.S_IMODE(original.st_mode))

        try:
            current = path.lstat()
        except FileNotFoundError:
            current = None
        if _identity(current) != _identity(original):
            raise RuntimeError(f"file changed while generating: {path}")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _identity(info):
    """Return the file identity and change time, or None for a missing file."""
    if info is None:
        return None
    return info.st_dev, info.st_ino, info.st_ctime_ns
