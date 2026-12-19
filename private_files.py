"""Publish a new private text file without exposing partial writes or replacing a path."""

import os
import tempfile
from pathlib import Path


def publish_private(path, write, *, numbered=False):
    """Call write(stream) once. Only generated names may receive a collision suffix."""
    path = Path(path)
    temp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                       dir=path.parent, prefix=".private-", delete=False)
    try:
        with temp:
            write(temp)
            temp.flush()
            os.fsync(temp.fileno())
        target = path
        number = 1
        while True:
            try:
                os.link(temp.name, target)
                return str(target)
            except FileExistsError:
                if not numbered:
                    raise
                number += 1
                target = path.with_name(f"{path.stem}_{number}{path.suffix}")
    finally:
        Path(temp.name).unlink(missing_ok=True)
