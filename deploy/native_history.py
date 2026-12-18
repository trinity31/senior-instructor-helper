"""Isolated local native transcript storage; never imports the native engine here."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import selectors
import signal
import stat
import subprocess
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
MAX_PACKET = 2_000_000
MAX_OUTPUT = 8_000_000
TIMEOUT = 20
_POOL = threading.BoundedSemaphore(4)
EMPTY = {'pairs': [], 'history': []}


class HistoryUnavailable(Exception):
    pass


class HistoryBusy(HistoryUnavailable):
    pass


def _uuid(value):
    if not isinstance(value, str) or str(uuid.UUID(value)) != value:
        raise ValueError('invalid UUID')
    return value


def _private(st, directory=False):
    if (st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) != (0o700 if directory else 0o600)
            or not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode))
            or (not directory and st.st_nlink != 1)):
        raise HistoryUnavailable('Native history unavailable.')


@contextmanager
def _directory(root, parts, create):
    """Walk without following links; retain the descriptor through child exit."""
    path = Path(os.path.abspath(root))
    original = Path(root)
    if '..' in original.parts:
        raise HistoryUnavailable('Native history unavailable.')
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        components = list(path.parts[1:]) + list(parts)
        private_from = len(path.parts) - 2
        for i, name in enumerate(components):
            if create and i >= private_from:
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            new = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = new
            if i == private_from:
                # data_root is a trusted app-selected container and may also
                # hold public assets. Never chmod it; every child we own is0700.
                info = os.fstat(fd)
                if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o002:
                    raise HistoryUnavailable('Native history unavailable.')
            elif i > private_from:
                _private(os.fstat(fd), directory=True)
        yield fd
    finally:
        os.close(fd)


def _guard_files(directory):
    for name in os.listdir(directory):
        _private(os.stat(name, dir_fd=directory, follow_symlinks=False))


@contextmanager
def _lock(directory, name, create):
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    if create:
        flags |= os.O_CREAT
    fd = os.open(name, flags, 0o600, dir_fd=directory)
    try:
        _private(os.fstat(fd))
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise HistoryBusy('Native history busy.') from None
        yield
    finally:
        os.close(fd)


def _packet(operation, owner, prep, session, values):
    for value in (owner, prep, session):
        _uuid(value)
    packet = dict(operation=operation, owner_id=owner, preparation_id=prep, session_id=session, **values)
    if operation == 'commit':
        _uuid(values['turn_id'])
        _uuid(values['key_revision'])
        if not isinstance(values['input_hash'], str) or not re.fullmatch('[0-9a-f]{64}', values['input_hash']):
            raise ValueError('invalid hash')
        for key in ('user_text', 'assistant_text'):
            if not isinstance(values[key], str):
                raise ValueError('invalid text')
            values[key].encode('utf-8')
    raw = json.dumps(packet, ensure_ascii=False).encode('utf-8')
    if len(raw) > MAX_PACKET:
        raise ValueError('packet too large')
    return raw


def _launch(directory, raw, readonly):
    manifest = json.loads((ROOT / 'data/runtime/manifest.json').read_text())
    argv = ['/usr/bin/setpriv', '--no-new-privs', '/usr/bin/bwrap', '--die-with-parent',
            '--unshare-all', '--unshare-net', '--new-session', '--cap-drop', 'ALL',
            '--tmpfs', '/', '--proc', '/proc', '--dev', '/dev']
    for path in ('/usr', '/lib', '/lib64'):
        if Path(path).exists():
            argv += ['--ro-bind', path, path]
    argv += ['--ro-bind', manifest['python_root'], manifest['python_root'],
             '--ro-bind', manifest['dependencies'], '/deps', '--ro-bind', manifest['engine'], '/engine',
             '--ro-bind', str(ROOT / 'deploy/history_worker.py'), '/worker.py',
             '--ro-bind' if readonly else '--bind', f'/proc/self/fd/{directory}', '/store',
             '--tmpfs', '/work', '--dir', '/work/home', '--dir', '/work/managed',
             '--dir', '/work/tmp', '--chmod', '0700', '/work',
             '--chmod', '0700', '/work/home', '--chmod', '0700', '/work/managed',
             '--chmod', '0700', '/work/tmp', '--chdir', '/work',
             manifest['python'], '-I', '-S', '-B', '/worker.py']
    env = {'PATH': '/usr/bin:/bin', 'HOME': '/work/home', 'HERMES_HOME': '/work/home',
           'HERMES_MANAGED_CONFIG_DIR': '/work/managed', 'TMPDIR': '/work/tmp',
           'LANG': 'C.UTF-8', 'HISTORY_PARENT_NETNS': str(os.stat('/proc/self/ns/net').st_ino)}
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            env=env, pass_fds=(directory,), start_new_session=True)
    try:
        # Both directions are bounded/nonblocking, including cancellation during input.
        os.set_blocking(proc.stdin.fileno(), False)
        os.set_blocking(proc.stdout.fileno(), False)
        pending = memoryview(raw)
        output = bytearray()
        deadline = time.monotonic() + TIMEOUT
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdin, selectors.EVENT_WRITE)
            selector.register(proc.stdout, selectors.EVENT_READ)
            reading = True
            while reading:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise HistoryUnavailable('Native history unavailable.')
                for key, _ in selector.select(min(remaining, 0.2)):
                    if key.fileobj is proc.stdin:
                        n = os.write(proc.stdin.fileno(), pending[:65536])
                        pending = pending[n:]
                        if not pending:
                            selector.unregister(proc.stdin)
                            proc.stdin.close()
                    else:
                        block = os.read(proc.stdout.fileno(), 65536)
                        if not block:
                            reading = False
                            break
                        output.extend(block)
                        if len(output) > MAX_OUTPUT:
                            raise HistoryUnavailable('Native history unavailable.')
        proc.wait(timeout=max(0.01, deadline - time.monotonic()))
        if proc.returncode or pending:
            raise HistoryUnavailable('Native history unavailable.')
        result = json.loads(output)
        if not isinstance(result, dict) or result.get('ok') is not True:
            raise HistoryUnavailable('Native history unavailable.')
        return result['result']
    finally:
        try:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            proc.wait(timeout=5)
        finally:
            for stream in (proc.stdin, proc.stdout):
                if stream and not stream.closed:
                    stream.close()


def _operate(operation, data_root, owner, prep, session, values):
    try:
        raw = _packet(operation, owner, prep, session, values)
        if not _POOL.acquire(blocking=False):
            raise HistoryBusy('Native history busy.')
        try:
            from contextlib import ExitStack
            with ExitStack() as stack:
                try:
                    directory = stack.enter_context(_directory(
                        data_root, ('users', owner, 'hermes', session), operation == 'commit'))
                except FileNotFoundError:
                    if operation == 'read':
                        return {'pairs': [], 'history': []}
                    raise
                _guard_files(directory)
                try:
                    os.stat('state.db', dir_fd=directory, follow_symlinks=False)
                except FileNotFoundError:
                    if operation == 'read':
                        return {'pairs': [], 'history': []}
                with _lock(directory, 'storage.lock', operation == 'commit'):
                    _guard_files(directory)
                    result = _launch(directory, raw, operation == 'read')
                    _guard_files(directory)
                    return result
        finally:
            _POOL.release()
    except HistoryUnavailable:
        raise
    except Exception:
        raise HistoryUnavailable('Native history unavailable.') from None


@contextmanager
def execution_lock(data_root, owner_id):
    """Owner-wide native generation/admission fence; deliberately no app DB access."""
    try:
        _uuid(owner_id)
        with _directory(data_root, ('users', owner_id), True) as directory:
            with _lock(directory, 'execution.lock', True):
                yield
    except HistoryUnavailable:
        raise
    except (OSError, ValueError, TypeError, AttributeError):
        raise HistoryUnavailable('Native history unavailable.') from None


def active(data_root, owner_id):
    """Read-only liveness probe; no mkdir, create, DB open, or content writes."""
    try:
        _uuid(owner_id)
        with _directory(data_root, ('users', owner_id), False) as directory:
            fd = os.open('execution.lock', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=directory)
            try:
                _private(os.fstat(fd))
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return True
                return False
            finally:
                os.close(fd)
    except FileNotFoundError:
        return False
    except HistoryUnavailable:
        raise
    except Exception:
        raise HistoryUnavailable('Native history unavailable.') from None


def read(data_root, owner_id, preparation_id, session_id):
    return _operate('read', data_root, owner_id, preparation_id, session_id, {})


def commit(data_root, owner_id, preparation_id, session_id, *, turn_id, input_hash,
           key_revision, user_text, assistant_text):
    return _operate('commit', data_root, owner_id, preparation_id, session_id,
                    dict(turn_id=turn_id, input_hash=input_hash, key_revision=key_revision,
                         user_text=user_text, assistant_text=assistant_text))
