"""One tracker per database: a lock file held for as long as tracking runs.

Two trackers writing the same database (say, the web GUI and `steam-tracker run`)
would record every session twice. The operating system releases the lock when the
process exits, so a crash never leaves a stale lock behind.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import IO


class TrackerLocked(RuntimeError):
    """Another process is already tracking with this database."""


class InstanceLock:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._file: IO[str] | None = None

    @classmethod
    def for_database(cls, db_path: Path | str) -> InstanceLock | None:
        if str(db_path) in ("", ":memory:"):
            return None
        return cls(Path(str(db_path) + ".lock"))

    def acquire(self) -> bool:
        if self._file is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, "a+", encoding="utf-8")  # noqa: SIM115 - kept open while locked
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()))
        handle.flush()
        self._file = handle
        return True

    def holder(self) -> str | None:
        """PID written by the process holding the lock (best effort)."""
        try:
            return self.path.read_text(encoding="utf-8").strip() or None
        except OSError:
            return None

    def release(self) -> None:
        handle, self._file = self._file, None
        if handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            handle.close()
