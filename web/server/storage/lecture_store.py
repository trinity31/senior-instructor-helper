"""Internal user-bound lecture storage for a trusted POSIX backend.

This is NOT authentication or a sandbox. Only trusted server code may choose the
root, validator and user binding. Do not expose this API or a shell to clients.
Directories must be owned by the service and not writable by untrusted OS users.
"""
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4
import errno
import fcntl
import hashlib
import json
import os
import re
import stat

MAX_PAYLOAD_BYTES = 1_000_000
MAX_RECORD_BYTES = 2_000_000
MAX_VERSION = 999999
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


class StoreError(Exception):
    """Base class; callers should map errors without exposing filesystem details."""


class InvalidInput(StoreError):
    pass


class InvalidLecture(StoreError):
    def __init__(self, report):
        super().__init__("Lecture schedule/time budget failed validation")
        self.report = report


class NotFound(StoreError):
    pass


class VersionConflict(StoreError):
    pass


class UnsafePath(StoreError):
    pass


class CorruptRecord(StoreError):
    pass


def _uuid(value):
    if not isinstance(value, str):
        raise InvalidInput("A canonical UUID string is required")
    try:
        valid = str(UUID(value)) == value
    except (ValueError, AttributeError):
        valid = False
    if not valid:
        raise InvalidInput("A canonical UUID string is required; identifiers are not normalized")
    return value


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


@contextmanager
def _directory(parent_fd, name, *, create=False):
    if create:
        try:
            os.mkdir(name, mode=0o700, dir_fd=parent_fd)
        except FileExistsError:
            pass
    try:
        fd = os.open(name, DIR_FLAGS, dir_fd=parent_fd)
    except FileNotFoundError:
        raise NotFound("Resource not found in this user scope") from None
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            raise UnsafePath("Symlinks and non-directory path components are forbidden") from None
        raise
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _write_lock(lecture_fd):
    try:
        fd = os.open(".write.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=lecture_fd)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise UnsafePath("Symlink lock is forbidden") from None
        raise
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise UnsafePath("Lock must be a private regular file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _versions(fd):
    result = []
    for name in os.listdir(fd):
        match = re.fullmatch(r"v([0-9]{6})\.json", name)
        if match:
            number = int(match[1])
            if not 1 <= number <= MAX_VERSION:
                raise CorruptRecord("Invalid version filename")
            result.append(number)
    return sorted(result)


def _publish(fd, name, content):
    """Publish a complete immutable file without replacing any existing version."""
    temporary = ".pending-" + str(uuid4())
    out = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    try:
        with os.fdopen(out, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        except FileExistsError:
            raise VersionConflict("This immutable version already exists") from None
        os.unlink(temporary, dir_fd=fd)
        os.fsync(fd)
    finally:
        try:
            os.unlink(temporary, dir_fd=fd)
        except FileNotFoundError:
            pass


class LectureStore:
    """Bind only authenticated/trusted server IDs; never client-supplied IDs."""
    def __init__(self, data_root, *, validator):
        root = Path(data_root)
        if not root.is_absolute() or ".." in root.parts or root == Path(root.anchor):
            raise InvalidInput("An explicit absolute service-data root is required")
        if not callable(validator):
            raise InvalidInput("The trusted validator callable is required")
        self.root = root
        self.validator = validator
        with self._root(create=True) as fd:
            with _directory(fd, "users", create=True):
                pass

    @contextmanager
    def _root(self, *, create=False):
        # Walk every component with openat/O_NOFOLLOW, not resolve-then-open.
        parts = self.root.parts[1:]
        fd = os.open(self.root.anchor, DIR_FLAGS)
        try:
            for index, name in enumerate(parts):
                with _directory(fd, name, create=create and index == len(parts) - 1) as child:
                    next_fd = os.dup(child)
                os.close(fd)
                fd = next_fd
            yield fd
        finally:
            os.close(fd)

    def for_user(self, trusted_user_id):
        return UserLectureStore(self, _uuid(trusted_user_id))

    def _validated_snapshot(self, payload):
        try:
            content = _json_bytes(payload)
            if len(content) > MAX_PAYLOAD_BYTES:
                raise InvalidInput("Lecture JSON is too large")
            snapshot = json.loads(content)
        except (ValueError, TypeError, UnicodeError, RecursionError):
            raise InvalidInput("Payload must contain serializable JSON values") from None
        report = self.validator(snapshot)
        if not isinstance(report, dict) or report.get("valid") is not True:
            raise InvalidLecture(report)
        return snapshot, report


class UserLectureStore:
    """User-bound object. Methods do not accept another user ID or raw path."""
    def __init__(self, store, user_id):
        self._store = store
        self._user_id = user_id

    @contextmanager
    def _lectures(self, *, create=False):
        with self._store._root() as root:
            with _directory(root, "users") as users:
                with _directory(users, self._user_id, create=create) as user:
                    with _directory(user, "lectures", create=create) as lectures:
                        yield lectures

    def _record(self, lecture_id, version, snapshot, report):
        record = {
            "schema_version": 1, "owner_user_id": self._user_id,
            "lecture_id": lecture_id, "version": version,
            "status": "stored_draft", "created_at": datetime.now(timezone.utc).isoformat(),
            "payload": snapshot, "time_validation": report,
        }
        record["sha256"] = hashlib.sha256(_json_bytes(record)).hexdigest()
        return record

    @staticmethod
    def _receipt(record):
        return {key: record[key] for key in ("lecture_id", "owner_user_id", "version", "status", "sha256")}

    def _read(self, fd, lecture_id, version):
        try:
            file_fd = os.open(f"v{version:06d}.json", FILE_FLAGS, dir_fd=fd)
        except FileNotFoundError:
            raise NotFound("Resource not found in this user scope") from None
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise UnsafePath("Symlink records are forbidden") from None
            raise
        try:
            info = os.fstat(file_fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_RECORD_BYTES:
                raise CorruptRecord("Invalid record file")
            with os.fdopen(file_fd, "rb", closefd=False) as stream:
                record = json.load(stream)
        except (ValueError, UnicodeError, RecursionError):
            raise CorruptRecord("Unreadable record") from None
        finally:
            os.close(file_fd)
        if not isinstance(record, dict):
            raise CorruptRecord("Invalid record")
        checksum = record.get("sha256")
        unsigned = {key: value for key, value in record.items() if key != "sha256"}
        try:
            actual = hashlib.sha256(_json_bytes(unsigned)).hexdigest()
        except (TypeError, ValueError, UnicodeError, RecursionError):
            raise CorruptRecord("Invalid record") from None
        if (checksum != actual or record.get("owner_user_id") != self._user_id
                or record.get("lecture_id") != lecture_id or type(record.get("version")) is not int
                or record["version"] != version or record.get("status") != "stored_draft"
                or record.get("schema_version") != 1):
            raise CorruptRecord("Record integrity/ownership mismatch")
        return record

    def create(self, payload):
        snapshot, report = self._store._validated_snapshot(payload)
        lecture_id = str(uuid4())
        with self._lectures(create=True) as lectures:
            os.mkdir(lecture_id, mode=0o700, dir_fd=lectures)
            with _directory(lectures, lecture_id) as lecture:
                try:
                    with _write_lock(lecture):
                        with _directory(lecture, "versions", create=True) as versions:
                            record = self._record(lecture_id, 1, snapshot, report)
                            _publish(versions, "v000001.json", _json_bytes(record))
                except BaseException:
                    # Best effort only: rmdir refuses any pending or published file.
                    # Never recursively remove versions, even if publication raised.
                    try:
                        try:
                            os.rmdir("versions", dir_fd=lecture)
                        except FileNotFoundError:
                            pass
                        try:
                            os.unlink(".write.lock", dir_fd=lecture)
                        except FileNotFoundError:
                            pass
                        os.rmdir(lecture_id, dir_fd=lectures)
                    except OSError:
                        pass
                    raise
        return self._receipt(record)

    def load(self, lecture_id, *, version=None):
        lecture_id = _uuid(lecture_id)
        if version is not None and (type(version) is not int or not 1 <= version <= MAX_VERSION):
            raise InvalidInput("Version must be a positive supported integer")
        with self._lectures() as lectures:
            with _directory(lectures, lecture_id) as lecture:
                with _directory(lecture, "versions") as versions:
                    numbers = _versions(versions)
                    if not numbers:
                        raise NotFound("Resource not found in this user scope")
                    return self._read(versions, lecture_id, max(numbers) if version is None else version)

    def update(self, lecture_id, payload, *, expected_version):
        lecture_id = _uuid(lecture_id)
        if type(expected_version) is not int or not 1 <= expected_version < MAX_VERSION:
            raise InvalidInput("A valid expected_version is required")
        snapshot, report = self._store._validated_snapshot(payload)
        with self._lectures() as lectures:
            with _directory(lectures, lecture_id) as lecture:
                with _write_lock(lecture):
                    with _directory(lecture, "versions") as versions:
                        numbers = _versions(versions)
                        if not numbers:
                            raise NotFound("Resource not found in this user scope")
                        latest = max(numbers)
                        self._read(versions, lecture_id, latest)
                        if latest != expected_version:
                            raise VersionConflict("The stored version changed; reload before retrying")
                        version = latest + 1
                        record = self._record(lecture_id, version, snapshot, report)
                        _publish(versions, f"v{version:06d}.json", _json_bytes(record))
        return self._receipt(record)

    def list_versions(self, lecture_id):
        lecture_id = _uuid(lecture_id)
        with self._lectures() as lectures:
            with _directory(lectures, lecture_id) as lecture:
                with _directory(lecture, "versions") as versions:
                    numbers = _versions(versions)
                    for number in numbers:
                        self._read(versions, lecture_id, number)
                    return numbers

    def list_lectures(self):
        result = []
        with ExitStack() as scope:
            try:
                lectures = scope.enter_context(self._lectures())
            except NotFound:
                # An account without stored lectures has no directory yet.
                return []
            for name in sorted(os.listdir(lectures)):
                try:
                    _uuid(name)
                except InvalidInput:
                    continue
                with ExitStack() as child:
                    try:
                        lecture = child.enter_context(_directory(lectures, name))
                        versions = child.enter_context(_directory(lecture, "versions"))
                    except NotFound:
                        # A create may not have made its versions directory yet.
                        continue
                    numbers = _versions(versions)
                    if not numbers:
                        continue
                    record = self._read(versions, name, max(numbers))
                    item = self._receipt(record)
                    item.update(topic=record["payload"]["lecture"]["topic"],
                                starts_at=record["payload"]["lecture"]["starts_at"])
                    result.append(item)
        return result

