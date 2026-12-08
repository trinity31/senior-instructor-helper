"""File-backed internal storage tests; all member fixtures stay in scratch."""
from pathlib import Path
from uuid import uuid4
import importlib.util
import errno
from unittest.mock import patch
import json
import os
import copy
import stat
import subprocess
import sys
from threading import Event
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "web/server/storage/lecture_store.py"
VALIDATOR = ROOT / "skills/senior-smartphone-instructor/scripts/validate_lecture.py"
SCRATCH = Path(tempfile.gettempdir())


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def payload():
    return {
        "status": "draft_only", "saved": False,
        "lecture": {"starts_at": "2026-12-10T14:00:00+09:00", "timezone": "Asia/Seoul",
                    "duration_minutes": 45, "topic": "스마트폰 사진 촬영"},
        "instructor_plan": [{"minutes": 45, "activity": "촬영 연습", "check": "사진 확인"}],
        "learner_steps": [{"action": "안정적으로 잡으세요.", "success_check": "손가락이 렌즈를 가리지 않습니다."}],
    }


class TestLectureStore(unittest.TestCase):
    def setUp(self):
        self.assertTrue(MODULE.is_file(), "User-scoped lecture storage is not implemented")
        self.mod = load_module("storage_under_test", MODULE)
        self.validator = load_module("storage_validator_under_test", VALIDATOR).validate_lecture
        self.temp = tempfile.TemporaryDirectory(prefix="senior-storage-test-", dir=SCRATCH)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "data"
        self.user_a, self.user_b = str(uuid4()), str(uuid4())
        self.store = self.mod.LectureStore(self.root, validator=self.validator)
        self.a = self.store.for_user(self.user_a)
        self.b = self.store.for_user(self.user_b)

    def test_create_and_reload_preserve_real_json_content(self):
        original = payload()
        receipt = self.a.create(original)
        self.assertEqual(receipt["version"], 1)
        self.assertEqual(receipt["owner_user_id"], self.user_a)
        self.assertEqual(receipt["status"], "stored_draft")
        fresh = self.mod.LectureStore(self.root, validator=self.validator).for_user(self.user_a)
        loaded = fresh.load(receipt["lecture_id"])
        self.assertEqual(loaded["payload"], original)
        self.assertEqual(loaded["time_validation"]["computed"]["ends_at"], "2026-12-10T14:45:00+09:00")
        self.assertTrue(loaded["time_validation"]["valid"])
        self.assertTrue(list((self.root / "users" / self.user_a).rglob("v000001.json")))


    def test_update_preserves_previous_version(self):
        first = self.a.create(payload())
        changed = payload()
        changed["lecture"]["topic"] = "사진 촬영 복습"
        second = self.a.update(first["lecture_id"], changed, expected_version=1)
        self.assertEqual(second["version"], 2)
        self.assertEqual(self.a.load(first["lecture_id"], version=1)["payload"], payload())
        self.assertEqual(self.a.load(first["lecture_id"])["payload"], changed)
        self.assertEqual(self.a.list_versions(first["lecture_id"]), [1, 2])
        self.assertEqual(self.a.load(first["lecture_id"], version=1)["sha256"], first["sha256"])

    def test_stale_revision_does_not_overwrite(self):
        first = self.a.create(payload())
        self.a.update(first["lecture_id"], payload(), expected_version=1)
        with self.assertRaises(self.mod.VersionConflict):
            self.a.update(first["lecture_id"], payload(), expected_version=1)
        self.assertEqual(self.a.list_versions(first["lecture_id"]), [1, 2])

    def test_listing_is_user_scoped(self):
        self.assertEqual(self.a.list_lectures(), [])
        first = self.a.create(payload())
        self.b.create(payload())
        listing = self.a.list_lectures()
        self.assertEqual([item["lecture_id"] for item in listing], [first["lecture_id"]])
        self.assertEqual(listing[0]["version"], 1)
        self.assertEqual(listing[0]["topic"], payload()["lecture"]["topic"])


    def test_failed_create_does_not_hide_existing_lectures(self):
        first = self.a.create(payload())
        real_open = self.mod.os.open

        def disk_full(name, *args, **kwargs):
            if name == ".write.lock":
                raise OSError(errno.ENOSPC, "simulated disk full")
            return real_open(name, *args, **kwargs)

        with patch.object(self.mod.os, "open", side_effect=disk_full):
            with self.assertRaises(OSError) as caught:
                self.a.create(payload())
        self.assertEqual(caught.exception.errno, errno.ENOSPC)
        self.assertEqual(self.a.load(first["lecture_id"])["sha256"], first["sha256"])
        self.assertEqual([item["lecture_id"] for item in self.a.list_lectures()],
                         [first["lecture_id"]])

    def test_failed_unpublished_create_cleans_up_its_directory(self):
        first = self.a.create(payload())
        collection = self.version_path(self.user_a, first["lecture_id"]).parent.parent.parent
        for failure in ("lock", "file_fsync"):
            with self.subTest(failure=failure):
                real_open = self.mod.os.open

                def disk_full(name, *args, **kwargs):
                    if name == ".write.lock":
                        raise OSError(errno.ENOSPC, "simulated disk full")
                    return real_open(name, *args, **kwargs)

                target = "open" if failure == "lock" else "fsync"
                effect = disk_full if failure == "lock" else OSError(errno.ENOSPC, "simulated disk full")
                with patch.object(self.mod.os, target, side_effect=effect):
                    with self.assertRaises(OSError):
                        self.a.create(payload())
                self.assertEqual([path.name for path in collection.iterdir()], [first["lecture_id"]])
                self.assertEqual(self.a.load(first["lecture_id"])["sha256"], first["sha256"])

    def test_listing_missing_collection_is_empty_without_creating_it(self):
        user = self.root / "users" / self.user_a
        user.mkdir()
        self.assertEqual(self.a.list_lectures(), [])
        self.assertFalse((user / "lectures").exists())

    def test_failed_create_cleanup_failure_keeps_original_error_and_valid_listing(self):
        first = self.a.create(payload())
        with patch.object(self.mod.os, "fsync", side_effect=OSError(errno.ENOSPC, "disk full")):
            with patch.object(self.mod.os, "rmdir", side_effect=OSError(errno.EACCES, "cleanup denied")):
                with self.assertRaises(OSError) as caught:
                    self.a.create(payload())
        self.assertEqual(caught.exception.errno, errno.ENOSPC)
        self.assertEqual([item["lecture_id"] for item in self.a.list_lectures()],
                         [first["lecture_id"]])
        self.assertEqual(self.a.load(first["lecture_id"])["sha256"], first["sha256"])

    def test_listing_skips_missing_or_empty_versions_directory(self):
        first = self.a.create(payload())
        collection = self.version_path(self.user_a, first["lecture_id"]).parent.parent.parent
        incomplete = collection / str(uuid4())
        incomplete.mkdir()
        for stage in ("missing", "empty"):
            with self.subTest(stage=stage):
                if stage == "empty":
                    (incomplete / "versions").mkdir()
                self.assertEqual([item["lecture_id"] for item in self.a.list_lectures()],
                                 [first["lecture_id"]])

    def test_listing_during_in_progress_create_preserves_existing_lectures(self):
        first = self.a.create(payload())
        reached, resume = Event(), Event()
        real_open = self.mod.os.open

        def pause_before_lock(name, *args, **kwargs):
            if name == ".write.lock":
                reached.set()
                if not resume.wait(5):
                    raise TimeoutError("create was not resumed")
            return real_open(name, *args, **kwargs)

        with patch.object(self.mod.os, "open", side_effect=pause_before_lock):
            with ThreadPoolExecutor(max_workers=1) as workers:
                creating = workers.submit(self.a.create, payload())
                try:
                    self.assertTrue(reached.wait(5), "create did not reach the lock")
                    self.assertEqual([item["lecture_id"] for item in self.a.list_lectures()],
                                     [first["lecture_id"]])
                finally:
                    resume.set()
                second = creating.result(timeout=5)
        self.assertEqual({item["lecture_id"] for item in self.a.list_lectures()},
                         {first["lecture_id"], second["lecture_id"]})

    def test_listing_does_not_suppress_security_or_record_errors(self):
        first = self.a.create(payload())
        path = self.version_path(self.user_a, first["lecture_id"])
        original = path.read_bytes()
        path.write_text("{}")
        with self.assertRaises(self.mod.CorruptRecord):
            self.a.list_lectures()
        path.unlink()
        path.symlink_to(Path(self.temp.name) / "missing-record")
        with self.assertRaises(self.mod.UnsafePath):
            self.a.list_lectures()
        path.unlink()
        path.write_bytes(original)
        versions = path.parent
        path.unlink()
        versions.rmdir()
        versions.symlink_to(Path(self.temp.name) / "missing-versions", target_is_directory=True)
        with self.assertRaises(self.mod.UnsafePath):
            self.a.list_lectures()

    def test_listing_does_not_treat_missing_published_record_as_empty_collection(self):
        first = self.a.create(payload())
        with patch.object(self.a, "_read", side_effect=self.mod.NotFound("record disappeared")):
            with self.assertRaises(self.mod.NotFound):
                self.a.list_lectures()
        self.assertEqual(self.a.load(first["lecture_id"])["sha256"], first["sha256"])

    def test_failed_create_after_publication_preserves_published_version(self):
        for failure in ("directory_fsync", "pending_unlink", "unlock"):
            with self.subTest(failure=failure):
                real_fsync, real_unlink, real_flock = os.fsync, os.unlink, self.mod.fcntl.flock
                real_publish = self.mod._publish
                published_ids = []

                def capture_publish(fd, name, content):
                    published_ids.append(json.loads(content)["lecture_id"])
                    return real_publish(fd, name, content)

                def fail_fsync(fd):
                    if stat.S_ISDIR(os.fstat(fd).st_mode):
                        raise OSError(errno.EIO, "simulated directory fsync failure")
                    return real_fsync(fd)

                def fail_unlink(name, *args, **kwargs):
                    if name.startswith(".pending-"):
                        raise OSError(errno.EIO, "simulated pending cleanup failure")
                    return real_unlink(name, *args, **kwargs)

                def fail_unlock(fd, operation):
                    if operation == self.mod.fcntl.LOCK_UN:
                        raise OSError(errno.EIO, "simulated final unlock failure")
                    return real_flock(fd, operation)

                targets = {"directory_fsync": (self.mod.os, "fsync", fail_fsync),
                           "pending_unlink": (self.mod.os, "unlink", fail_unlink),
                           "unlock": (self.mod.fcntl, "flock", fail_unlock)}
                obj, name, effect = targets[failure]
                with patch.object(self.mod, "_publish", side_effect=capture_publish):
                    with patch.object(obj, name, side_effect=effect):
                        with self.assertRaises(OSError):
                            self.a.create(payload())
                self.assertEqual(len(published_ids), 1)
                lecture_id = published_ids[0]
                self.assertEqual(self.a.load(lecture_id)["payload"], payload())
                self.assertEqual(self.a.list_versions(lecture_id), [1])
                self.assertIn(lecture_id, [item["lecture_id"] for item in self.a.list_lectures()])
                self.assertTrue((self.version_path(self.user_a, lecture_id).parent.parent / ".write.lock").is_file())

    def version_path(self, user_id, lecture_id, version=1):
        return self.root / "users" / user_id / "lectures" / lecture_id / "versions" / f"v{version:06d}.json"

    def test_other_user_cannot_load_update_or_enumerate_versions(self):
        first = self.a.create(payload())
        self.b.create(payload())
        for operation in (
            lambda: self.b.load(first["lecture_id"]),
            lambda: self.b.list_versions(first["lecture_id"]),
            lambda: self.b.update(first["lecture_id"], payload(), expected_version=1),
        ):
            with self.subTest(operation=operation), self.assertRaises(self.mod.NotFound):
                operation()
        self.assertEqual(self.a.list_versions(first["lecture_id"]), [1])

    def test_payload_claimed_ids_do_not_change_trusted_scope(self):
        body = payload()
        body.update(owner_user_id=self.user_b, user_id=self.user_b, lecture_id=str(uuid4()), status="approved")
        body["lecture"]["owner_user_id"] = self.user_b
        created = self.a.create(body)
        self.assertEqual(created["owner_user_id"], self.user_a)
        self.assertEqual(created["status"], "stored_draft")
        self.assertNotEqual(created["lecture_id"], body["lecture_id"])
        self.assertEqual(self.a.load(created["lecture_id"])["payload"], body)
        self.assertEqual(self.b.list_lectures(), [])

    def test_invalid_lecture_is_not_written(self):
        body = payload()
        body["instructor_plan"][0]["minutes"] = 46
        with self.assertRaises(self.mod.InvalidLecture) as caught:
            self.a.create(body)
        self.assertFalse(caught.exception.report["valid"])
        self.assertFalse((self.root / "users" / self.user_a).exists())

    def test_invalid_update_preserves_all_versions(self):
        first = self.a.create(payload())
        body = payload()
        body["lecture"]["timezone"] = "Invalid/Zone"
        with self.assertRaises(self.mod.InvalidLecture):
            self.a.update(first["lecture_id"], body, expected_version=1)
        self.assertEqual(self.a.list_versions(first["lecture_id"]), [1])
        self.assertEqual(self.a.load(first["lecture_id"])["payload"], payload())

    def test_ids_are_rejected_not_normalized(self):
        invalid = ("../other", "/etc/passwd", "..\\other", "", None,
                   "abcdefab-cdef-abcd-efab-cdefabcdefab ", "ABCDEFAB-CDEF-ABCD-EFAB-CDEFABCDEFAB")
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(self.mod.InvalidInput):
                    self.store.for_user(value)
                with self.assertRaises(self.mod.InvalidInput):
                    self.a.load(value)
                with self.assertRaises(self.mod.InvalidInput):
                    self.a.update(value, payload(), expected_version=1)

    def test_invalid_version_is_rejected(self):
        created = self.a.create(payload())
        for version in (0, -1, True, "1", "../x", 1000000):
            with self.subTest(version=version), self.assertRaises(self.mod.InvalidInput):
                self.a.load(created["lecture_id"], version=version)

    def test_symlink_root_and_ancestor_are_rejected(self):
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        alias = Path(self.temp.name) / "alias"
        alias.symlink_to(outside, target_is_directory=True)
        for path in (alias, alias / "data"):
            with self.subTest(path=path), self.assertRaises(self.mod.UnsafePath):
                self.mod.LectureStore(path, validator=self.validator)
        self.assertEqual(list(outside.iterdir()), [])

    def test_symlink_user_directory_is_rejected(self):
        other = self.b.create(payload())
        (self.root / "users" / self.user_a).symlink_to(self.root / "users" / self.user_b, target_is_directory=True)
        with self.assertRaises(self.mod.UnsafePath):
            self.a.load(other["lecture_id"])
        with self.assertRaises(self.mod.UnsafePath):
            self.a.create(payload())

    def test_symlink_lecture_directory_is_rejected(self):
        first = self.a.create(payload())
        other = self.b.create(payload())
        a_dir = self.version_path(self.user_a, first["lecture_id"]).parent.parent
        b_dir = self.version_path(self.user_b, other["lecture_id"]).parent.parent
        a_alias = a_dir.parent / other["lecture_id"]
        a_alias.symlink_to(b_dir, target_is_directory=True)
        with self.assertRaises(self.mod.UnsafePath):
            self.a.load(other["lecture_id"])
        with self.assertRaises(self.mod.UnsafePath):
            self.a.list_lectures()

    def test_symlink_version_and_lock_are_rejected(self):
        first = self.a.create(payload())
        version = self.version_path(self.user_a, first["lecture_id"])
        original = version.read_bytes()
        target = Path(self.temp.name) / "external.json"
        target.write_bytes(original)
        version.unlink()
        version.symlink_to(target)
        with self.assertRaises(self.mod.UnsafePath):
            self.a.load(first["lecture_id"])
        version.unlink()
        version.write_bytes(original)
        lock = version.parent.parent / ".write.lock"
        lock.unlink()
        lock.symlink_to(target)
        with self.assertRaises(self.mod.UnsafePath):
            self.a.update(first["lecture_id"], payload(), expected_version=1)
        self.assertEqual(target.read_bytes(), original)

    def test_cross_user_hardlink_is_rejected(self):
        first = self.a.create(payload())
        other = self.b.create(payload())
        a_file = self.version_path(self.user_a, first["lecture_id"])
        b_file = self.version_path(self.user_b, other["lecture_id"])
        a_file.unlink()
        os.link(b_file, a_file)
        with self.assertRaises(self.mod.CorruptRecord):
            self.a.load(first["lecture_id"])

    def test_corrupted_record_cannot_be_loaded_or_revised(self):
        first = self.a.create(payload())
        path = self.version_path(self.user_a, first["lecture_id"])
        record = json.loads(path.read_text())
        record["payload"]["lecture"]["topic"] = "tampered"
        path.write_text(json.dumps(record))
        with self.assertRaises(self.mod.CorruptRecord):
            self.a.load(first["lecture_id"])
        with self.assertRaises(self.mod.CorruptRecord):
            self.a.update(first["lecture_id"], payload(), expected_version=1)
        self.assertFalse(self.version_path(self.user_a, first["lecture_id"], 2).exists())

    def test_concurrent_updates_publish_only_one_next_version(self):
        first = self.a.create(payload())
        def revise(_):
            try:
                return self.a.update(first["lecture_id"], payload(), expected_version=1)["version"]
            except self.mod.VersionConflict:
                return "conflict"
        with ThreadPoolExecutor(max_workers=6) as workers:
            results = list(workers.map(revise, range(6)))
        self.assertEqual(results.count(2), 1)
        self.assertEqual(results.count("conflict"), 5)
        self.assertEqual(self.a.list_versions(first["lecture_id"]), [1, 2])
        self.assertEqual(list(self.version_path(self.user_a, first["lecture_id"]).parent.glob(".pending-*")), [])

    def test_independent_process_writers_publish_only_one_next_version(self):
        first = self.a.create(payload())
        code = """
import sys
sys.path.insert(0, sys.argv[1])
from test_lecture_storage import load_module, MODULE, VALIDATOR, payload
mod = load_module('process_storage', MODULE)
validator = load_module('process_validator', VALIDATOR).validate_lecture
user = mod.LectureStore(sys.argv[2], validator=validator).for_user(sys.argv[3])
try:
    print(user.update(sys.argv[4], payload(), expected_version=1)['version'])
except mod.VersionConflict:
    print('conflict')
"""
        start = Event()

        def revise(_):
            if not start.wait(5):
                raise TimeoutError("writers were not started")
            return subprocess.run(
                [sys.executable, "-B", "-W", "error::ResourceWarning", "-c", code,
                 str(ROOT / "tests"), str(self.root), self.user_a, first["lecture_id"]],
                capture_output=True, text=True, timeout=10)

        with ThreadPoolExecutor(max_workers=4) as workers:
            pending = [workers.submit(revise, index) for index in range(4)]
            start.set()
            results = [future.result(timeout=15) for future in pending]
        for result in results:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, "")
        outputs = [result.stdout.strip() for result in results]
        self.assertEqual(outputs.count("2"), 1)
        self.assertEqual(outputs.count("conflict"), 3)
        self.assertEqual(self.a.list_versions(first["lecture_id"]), [1, 2])
        self.assertEqual(self.a.load(first["lecture_id"], version=1)["sha256"], first["sha256"])
        self.assertEqual(list(self.version_path(self.user_a, first["lecture_id"]).parent.glob(".pending-*")), [])

    def test_files_and_member_directories_are_private(self):
        first = self.a.create(payload())
        path = self.version_path(self.user_a, first["lecture_id"])
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((self.root / "users" / self.user_a).stat().st_mode), 0o700)

    def test_unserializable_or_oversized_payload_is_not_written(self):
        for value in (object(), float("nan"), "x" * (self.mod.MAX_PAYLOAD_BYTES + 1)):
            body = payload()
            body["extra"] = value
            with self.subTest(value_type=type(value).__name__), self.assertRaises(self.mod.InvalidInput):
                self.a.create(body)
        self.assertFalse((self.root / "users" / self.user_a).exists())

    def test_load_missing_user_does_not_create_directories(self):
        with self.assertRaises(self.mod.NotFound):
            self.a.load(str(uuid4()))
        self.assertFalse((self.root / "users" / self.user_a).exists())

    def test_input_and_caller_held_data_are_independent(self):
        body = payload()
        before = copy.deepcopy(body)
        first = self.a.create(body)
        self.assertEqual(body, before)
        body["lecture"]["topic"] = "caller changed after save"
        loaded = self.a.load(first["lecture_id"])
        self.assertEqual(loaded["payload"], before)
        loaded["payload"]["lecture"]["topic"] = "caller changed after load"
        self.assertEqual(self.a.load(first["lecture_id"])["payload"], before)

    def test_fifo_record_is_rejected_without_hanging(self):
        first = self.a.create(payload())
        path = self.version_path(self.user_a, first["lecture_id"])
        path.unlink()
        os.mkfifo(path)
        code = (
            "import sys;sys.path.insert(0,sys.argv[1]);"
            "from lecture_store import LectureStore,CorruptRecord;"
            "store=LectureStore(sys.argv[2],validator=lambda p: {'valid':True});"
            "store.for_user(sys.argv[3]).load(sys.argv[4])"
        )
        try:
            result = subprocess.run([sys.executable, "-B", "-c", code, str(MODULE.parent),
                                     str(self.root), self.user_a, first["lecture_id"]],
                                    capture_output=True, text=True, timeout=3)
        except subprocess.TimeoutExpired:
            self.fail("A non-regular file blocked the reader")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("CorruptRecord", result.stderr)


if __name__ == "__main__":
    unittest.main()
