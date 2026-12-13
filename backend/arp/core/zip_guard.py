"""Zip-bomb size and compression-ratio guard for untrusted Office and `.zip` uploads."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from arp.core.errors import ClientInputError

MAX_UNZIPPED = 200_000_000
MAX_RATIO, RATIO_MIN_SIZE = 100, 10_000_000


class UnsafeArchiveError(ClientInputError):
    """An archive that would inflate past the safe limits."""


def check_zip(source: bytes | Path) -> None:
    """Reject zip archives whose inflated size or compression ratio exceeds safe limits.

    Only the central directory is read. A source that is not a zip archive (or a path that does not exist) passes: each
    caller keeps its own handling of a bad file."""
    try:
        with zipfile.ZipFile(io.BytesIO(source) if isinstance(source, bytes) else source) as z:
            infos = z.infolist()
    except (zipfile.BadZipFile, FileNotFoundError):  # not an archive, or not there: the caller's own handling
        return
    if sum(i.file_size for i in infos) > MAX_UNZIPPED or any(
        i.file_size > RATIO_MIN_SIZE and i.file_size > MAX_RATIO * max(i.compress_size, 1) for i in infos
    ):
        raise UnsafeArchiveError("unreadable file: decompressed size too large")
