"""Bounded descriptor-relative removal of exact app-owned archive subtrees.

No native engine imports, provider I/O, root chmod, owner-root removal or trash.
The caller holds the persistent owner execution lock and closed DB admission.
"""
from contextlib import ExitStack
import os
import stat
from .native_history import _directory, _private, _uuid, _lock, HistoryUnavailable

MAX_ENTRIES = 4096
MAX_DEPTH = 4


def _same(parent, name, expected):
    current = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if (current.st_dev, current.st_ino, current.st_mode) != (expected.st_dev, expected.st_ino, expected.st_mode):
        raise HistoryUnavailable('Archive cleanup unavailable.')


def _remove(parent, name, budget, depth=0):
    if depth > MAX_DEPTH or budget[0] <= 0:
        raise HistoryUnavailable('Archive cleanup unavailable.')
    budget[0] -= 1
    try:
        info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return
    if stat.S_ISDIR(info.st_mode):
        _private(info, directory=True)
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            _private(os.fstat(fd), directory=True)
            _same(parent, name, os.fstat(fd))
            _same(parent, name, info)
            with os.scandir(fd) as entries:
                for entry in entries:
                    _remove(fd, entry.name, budget, depth+1)
            os.fsync(fd)
            _same(parent, name, info)
            os.rmdir(name, dir_fd=parent)
        finally:
            os.close(fd)
    else:
        _private(info)
        # Pin/check the file without reading bytes or following special files.
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        try:
            _private(os.fstat(fd))
            _same(parent, name, os.fstat(fd))
            _same(parent, name, info)
            os.unlink(name, dir_fd=parent)
        finally:
            os.close(fd)
    os.fsync(parent)


def purge(data_root, owner, preparation, session, worksheets):
    for value in [owner, preparation, *worksheets]:
        _uuid(value)
    if session is not None:
        _uuid(session)
    targets = [('conversations', preparation), ('approvals', preparation)]
    targets += [('worksheets', value) for value in worksheets]
    if session is not None:
        targets.append(('hermes', session))
    budget = [MAX_ENTRIES]
    for branch, target in targets:
        with ExitStack() as stack:
            try:
                parent = stack.enter_context(_directory(data_root, ('users', owner, branch), False))
            except FileNotFoundError:
                continue
            if branch == 'hermes':
                try:
                    directory = stack.enter_context(_directory(data_root, ('users', owner, branch, target), False))
                except FileNotFoundError:
                    continue
                try:
                    stack.enter_context(_lock(directory, 'storage.lock', False))
                except FileNotFoundError:
                    pass  # A killed first write may not have created the lock yet.
            _remove(parent, target, budget)
