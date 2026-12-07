"""Advisory flock coordination for the supported macOS local-filesystem deployment."""
import fcntl
import os
import stat
from contextlib import contextmanager
from pathlib import Path
from .exceptions import StorageError


class CollectionLock:
    """Open the same permanent inode for every acquisition; never unlink this file.

    Non-reentrant: a callback holding this lock must not call back into its repository.
    All participating processes must obey this advisory protocol.
    """
    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def hold(self, *, exclusive):
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        except OSError as exc:
            raise StorageError("Cannot open the permanent collection lock") from exc
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise StorageError("Lock must be a regular file")
            fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            yield
        finally:
            # close also releases flock after an exception; the OS releases it on process death.
            os.close(fd)
