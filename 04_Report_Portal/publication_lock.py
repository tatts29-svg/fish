"""Coordinate scoped reads with the final multi-file portal publication."""
import fcntl
import os
from contextlib import contextmanager


@contextmanager
def published_files(directory, *, writing=False):
    # The directory inode survives the atomic replacement of every output.
    # Closing this descriptor also releases the lock if the process exits.
    directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory_fd, fcntl.LOCK_EX if writing else fcntl.LOCK_SH)
        yield
    finally:
        os.close(directory_fd)
