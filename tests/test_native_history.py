"""Only synthetic records; uses real pinned native DB in networkless workers."""
import hashlib
import importlib
import importlib.util
import os
from pathlib import Path
import tempfile
import sqlite3
import shutil
from unittest.mock import patch
import subprocess
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]


class NativeHistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='history-test-', dir=ROOT / 'data/runtime')
        self.root = Path(self.tmp.name) / 'private'
        self.owner, self.prep, self.session, self.turn, self.revision = [str(uuid.uuid4()) for _ in range(5)]

    def tearDown(self):
        self.tmp.cleanup()

    def bridge(self):
        self.assertIsNotNone(importlib.util.find_spec('deploy.native_history'), 'storage bridge is missing')
        return importlib.import_module('deploy.native_history')

    def read(self, **changes):
        args = dict(data_root=self.root, owner_id=self.owner, preparation_id=self.prep, session_id=self.session)
        args.update(changes)
        return self.bridge().read(**args)

    def commit(self, **changes):
        args = dict(data_root=self.root, owner_id=self.owner, preparation_id=self.prep, session_id=self.session,
                    turn_id=self.turn, input_hash=hashlib.sha256(b'synthetic input').hexdigest(),
                    key_revision=self.revision, user_text='  ASCII \t\n한글🙂\n ', assistant_text='\n 답변 é\t  ')
        args.update(changes)
        return self.bridge().commit(**args)

    def test_native_pair_roundtrip_and_metadata_receipt(self):
        self.assertTrue(hasattr(self.bridge(), 'commit'), 'commit is missing')
        receipt = self.commit()
        self.assertEqual(set(receipt), {'turn_id', 'input_hash', 'key_revision', 'user_message_id',
                                       'assistant_message_id', 'response_hash', 'user_text', 'assistant_text'})
        self.assertEqual(receipt['response_hash'], hashlib.sha256(receipt['assistant_text'].encode()).hexdigest())
        self.assertIs(type(receipt['user_message_id']), int)
        self.assertGreater(receipt['assistant_message_id'], receipt['user_message_id'])
        self.assertEqual(self.read(), {'pairs': [receipt], 'history': [
            {'role': 'user', 'content': receipt['user_text']},
            {'role': 'assistant', 'content': receipt['assistant_text']}]})

    def test_execution_lock_nonblocking_stable_private_and_exception_cleanup(self):
        h = self.bridge()
        self.assertTrue(hasattr(h, 'execution_lock'), 'execution lock missing')
        with h.execution_lock(self.root, self.owner):
            with self.assertRaises(h.HistoryBusy):
                with h.execution_lock(self.root, self.owner):
                    pass
        files = list(self.root.rglob('execution.lock'))
        self.assertEqual(len(files), 1)
        before = files[0].stat().st_ino
        with self.assertRaisesRegex(RuntimeError, 'synthetic'):
            with h.execution_lock(self.root, self.owner):
                raise RuntimeError('synthetic')
        with h.execution_lock(self.root, self.owner):
            self.assertEqual(files[0].stat().st_ino, before)
        self.assertEqual(files[0].stat().st_mode & 0o777, 0o600)
        with self.assertRaises(h.HistoryUnavailable):
            with h.execution_lock(self.root, self.owner.upper()):
                pass

    def test_existing_database_without_guard_is_not_empty(self):
        self.commit()
        next(self.root.rglob('storage.lock')).unlink()
        with self.assertRaises(self.bridge().HistoryUnavailable):
            self.read()

    def test_restart_duplicate_and_second_pair_order(self):
        first = self.commit()
        before = next(self.root.rglob('state.db')).read_bytes()
        self.assertEqual(self.commit(), first)
        self.assertEqual(next(self.root.rglob('state.db')).read_bytes(), before)
        second = self.commit(turn_id=str(uuid.uuid4()), user_text='second', assistant_text='second reply')
        self.assertEqual(self.read()['pairs'], [first, second])
        self.assertEqual([r['content'] for r in self.read()['history']],
                         [first['user_text'], first['assistant_text'], 'second', 'second reply'])

    def test_duplicate_conflicts_fail_closed_without_changes(self):
        receipt = self.commit()
        for changes in ({'input_hash': 'f' * 64}, {'key_revision': str(uuid.uuid4())},
                        {'user_text': 'different'}, {'assistant_text': 'different'}):
            with self.subTest(changes=list(changes)):
                with self.assertRaises(self.bridge().HistoryUnavailable):
                    self.commit(**changes)
                self.assertEqual(self.read()['pairs'], [receipt])

    def test_foreign_bindings_never_disclose(self):
        self.commit()
        with self.assertRaises(self.bridge().HistoryUnavailable):
            self.read(preparation_id=str(uuid.uuid4()))
        with self.assertRaises(self.bridge().HistoryUnavailable):
            self.commit(preparation_id=str(uuid.uuid4()))
        for key in ('owner_id', 'session_id'):
            self.assertEqual(self.read(**{key: str(uuid.uuid4())}), {'pairs': [], 'history': []})
        # Copy an otherwise valid native DB under another canonical routing path.
        source = self.root / 'users' / self.owner / 'hermes' / self.session
        other_owner, other_session = str(uuid.uuid4()), str(uuid.uuid4())
        for owner, session in ((other_owner, self.session), (self.owner, other_session)):
            target = self.root / 'users' / owner / 'hermes' / session
            target.mkdir(mode=0o700, parents=True)
            for ancestor in (target.parent, target.parent.parent):
                ancestor.chmod(0o700)
            for file in source.iterdir():
                shutil.copyfile(file, target / file.name)
                (target / file.name).chmod(0o600)
            with self.assertRaises(self.bridge().HistoryUnavailable):
                self.read(owner_id=owner, session_id=session)

    def test_corrupt_database_refused_without_native_repair(self):
        self.commit()
        database = next(self.root.rglob('state.db'))
        database.write_bytes(b'not a native database')
        before = {p.name: p.read_bytes() for p in database.parent.iterdir()}
        for action in (self.read, self.commit):
            with self.assertRaises(self.bridge().HistoryUnavailable):
                action()
        self.assertEqual({p.name: p.read_bytes() for p in database.parent.iterdir()}, before)

    def test_read_existing_history_has_no_persistent_writes(self):
        self.commit()
        before = {str(p): (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes())
                  for p in self.root.rglob('*') if p.is_file()}
        self.read()
        after = {str(p): (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes())
                 for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before, after)

    def test_symlink_hardlink_special_and_permissions_rejected(self):
        self.commit()
        database = next(self.root.rglob('state.db'))
        saved = database.read_bytes()
        for name in ('state.db', 'storage.lock', 'state.db-wal', 'state.db-shm'):
            path = database.parent / name
            original = path.read_bytes() if path.exists() else None
            path.unlink(missing_ok=True)
            path.symlink_to(self.root / 'outside')
            with self.subTest(file=name):
                with self.assertRaises(self.bridge().HistoryUnavailable):
                    self.read()
            path.unlink()
            if original is not None:
                path.write_bytes(original)
                path.chmod(0o600)
        alias = database.parent / 'alias'
        os.link(database, alias)
        with self.assertRaises(self.bridge().HistoryUnavailable):
            self.read()
        alias.unlink()
        fifo = database.parent / 'state.db-wal'
        os.mkfifo(fifo, 0o600)
        with self.assertRaises(self.bridge().HistoryUnavailable):
            self.read()
        fifo.unlink()
        database.chmod(0o644)
        with self.assertRaises(self.bridge().HistoryUnavailable):
            self.read()
        database.chmod(0o600)
        self.assertEqual(database.read_bytes(), saved)
        alias_dir = self.root.parent / 'alias'
        alias_dir.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(self.bridge().HistoryUnavailable):
            self.read(data_root=alias_dir)

    def test_malformed_uuid_hash_text_bounds_fail_before_writes(self):
        h = self.bridge()
        for changes in ({'owner_id': '../escape'}, {'session_id': self.session.upper()},
                        {'preparation_id': 'not-a-uuid'}, {'turn_id': 'x'},
                        {'key_revision': 'x'}, {'input_hash': 'F' * 64},
                        {'input_hash': True}, {'user_text': 42}, {'assistant_text': '\ud800'},
                        {'user_text': 'x' * 2_000_001}):
            with self.subTest(field=list(changes)):
                with self.assertRaises(h.HistoryUnavailable):
                    self.commit(**changes)
                self.assertFalse(self.root.exists())
        with self.assertRaises(h.HistoryUnavailable):
            self.read(owner_id='broken')

    def test_storage_lock_busy_does_not_use_execution_lock(self):
        self.commit()
        h = self.bridge()
        with h.execution_lock(self.root, self.owner):
            self.assertEqual(len(self.read()['pairs']), 1)
            with h._directory(self.root, ('users', self.owner, 'hermes', self.session), False) as fd:
                with h._lock(fd, 'storage.lock', False):
                    with self.assertRaises(h.HistoryBusy):
                        self.read()
        self.assertEqual(len(self.read()['pairs']), 1)

    def test_long_paths_and_private_descendants(self):
        long_root = self.root.parent
        for n in range(8):
            long_root = long_root / (str(n) + 'long' * 25)
            long_root.mkdir(mode=0o700)
        long_root = long_root / 'private'
        receipt = self.commit(data_root=long_root)
        self.assertEqual(self.read(data_root=long_root)['pairs'], [receipt])
        for path in [long_root, *long_root.rglob('*')]:
            self.assertEqual(path.stat().st_mode & 0o777, 0o700 if path.is_dir() else 0o600)

    def test_native_rows_with_partial_unknown_roles_hash_or_binding_are_refused(self):
        receipt = self.commit()
        database = next(self.root.rglob('state.db'))
        pristine = database.read_bytes()
        operations = [
            ('DELETE FROM messages WHERE id = ?', (receipt['assistant_message_id'],)),
            ('UPDATE messages SET display_metadata = NULL WHERE id = ?', (receipt['user_message_id'],)),
            ('UPDATE messages SET role = ? WHERE id = ?', ('system', receipt['user_message_id'])),
            ("UPDATE messages SET display_metadata=json_set(display_metadata, '$.senior.response_hash', ?) WHERE id = ?",
             ('0' * 64, receipt['assistant_message_id'])),
            ("UPDATE messages SET display_metadata=json_set(display_metadata, '$.senior.owner_id', ?) WHERE id = ?",
             (str(uuid.uuid4()), receipt['user_message_id'])),
        ]
        for sql, params in operations:
            with self.subTest(tamper=sql.split()[0:4]):
                database.write_bytes(pristine)
                # Deliberately corrupt only our synthetic native fixture, never app/live state.
                connection = sqlite3.connect(database)
                try:
                    connection.execute(sql, params)
                    connection.commit()
                finally:
                    connection.close()
                for action in (self.read, self.commit):
                    with self.assertRaises(self.bridge().HistoryUnavailable):
                        action()
        database.write_bytes(pristine)
        self.assertEqual(self.read()['pairs'], [receipt])

    def test_timeout_and_cancellation_reap_workers_release_locks_and_pool(self):
        h = self.bridge()
        original = subprocess.Popen
        processes = []
        def observed(*args, **kwargs):
            proc = original(*args, **kwargs)
            processes.append(proc)
            return proc
        with patch.object(h.subprocess, 'Popen', side_effect=observed):
            with patch.object(h, 'TIMEOUT', 0.000001):
                with self.assertRaises(h.HistoryUnavailable):
                    self.commit()
            with patch.object(h.selectors.DefaultSelector, 'select', side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    self.commit()
        self.assertEqual(len(processes), 2)
        for proc in processes:
            self.assertIsNotNone(proc.poll())
            self.assertTrue(proc.stdin.closed and proc.stdout.closed)
            with self.assertRaises(ProcessLookupError):
                os.killpg(proc.pid, 0)
        self.assertEqual(len(self.commit()), 8)
        self.assertEqual(len(self.read()['pairs']), 1)
        self.assertFalse(list((ROOT / 'data/runtime').glob('history-job-*')))

    def test_process_launch_is_networkless_clean_bounded_and_fixed(self):
        h = self.bridge()
        original = subprocess.Popen
        launches = []
        def observed(argv, **kwargs):
            self.assertIn('--unshare-net', argv)
            self.assertIn('--unshare-all', argv)
            self.assertIn('-I', argv)
            self.assertIn('-S', argv)
            self.assertIn('/worker.py', argv)
            self.assertNotIn('member_worker.py', ' '.join(argv))
            self.assertEqual(set(kwargs['env']), {'PATH', 'HOME', 'HERMES_HOME',
                                                  'HERMES_MANAGED_CONFIG_DIR', 'TMPDIR', 'LANG', 'HISTORY_PARENT_NETNS'})
            self.assertTrue(kwargs['pass_fds'])
            proc = original(argv, **kwargs)
            launches.append(proc)
            return proc
        with patch.dict(os.environ, {'SYNTHETIC_AMBIENT_SECRET': 'must-not-inherit'}), \
                patch.object(h.subprocess, 'Popen', side_effect=observed):
            self.commit()
            self.read()
        self.assertEqual(len(launches), 2)
        self.assertNotEqual(launches[0].pid, launches[1].pid)
        self.assertTrue(all(p.poll() == 0 and p.stdin.closed and p.stdout.closed for p in launches))
        for path in self.root.rglob('*'):
            if path.is_file():
                self.assertNotIn(b'must-not-inherit', path.read_bytes())

    def test_active_is_nonmutating_missing_busy_and_idle_probe(self):
        h = self.bridge()
        self.assertTrue(hasattr(h, 'active'), 'active probe missing')
        self.assertFalse(h.active(self.root, self.owner))
        self.assertFalse(self.root.exists())
        with h.execution_lock(self.root, self.owner):
            lock = next(self.root.rglob('execution.lock'))
            before = (lock.stat().st_ino, lock.stat().st_mtime_ns, lock.read_bytes())
            self.assertTrue(h.active(self.root, self.owner))
            self.assertEqual((lock.stat().st_ino, lock.stat().st_mtime_ns, lock.read_bytes()), before)
        self.assertFalse(h.active(self.root, self.owner))
        self.assertEqual((lock.stat().st_ino, lock.stat().st_mtime_ns, lock.read_bytes()), before)
        lock.unlink()
        self.assertFalse(h.active(self.root, self.owner))
        self.assertFalse(lock.exists())
        lock.symlink_to(self.root / 'missing')
        with self.assertRaises(h.HistoryUnavailable):
            h.active(self.root, self.owner)
        lock.unlink()
        os.mkfifo(lock, 0o600)
        with self.assertRaises(h.HistoryUnavailable):
            h.active(self.root, self.owner)
        lock.unlink()
        lock.write_bytes(b'')
        lock.chmod(0o644)
        with self.assertRaises(h.HistoryUnavailable):
            h.active(self.root, self.owner)
        with self.assertRaises(h.HistoryUnavailable):
            h.active(self.root, 'not-a-uuid')

    def test_unexpected_native_model_config_is_refused(self):
        self.commit()
        database = next(self.root.rglob('state.db'))
        connection = sqlite3.connect(database)
        try:
            connection.execute('UPDATE sessions SET model_config = ?', ('{"unexpected":"synthetic"}',))
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(self.bridge().HistoryUnavailable):
            self.read()

    def test_worker_refuses_shared_network_namespace_before_storage(self):
        h = self.bridge()
        original = subprocess.Popen
        def shared_network(argv, **kwargs):
            argv = [value for value in argv if value not in ('--unshare-all', '--unshare-net')]
            index = argv.index('--new-session')
            argv[index:index] = ['--unshare-user', '--unshare-pid', '--unshare-ipc', '--unshare-uts']
            return original(argv, **kwargs)
        with patch.object(h.subprocess, 'Popen', side_effect=shared_network):
            with self.assertRaises(h.HistoryUnavailable):
                self.commit()
        self.assertFalse(list(self.root.rglob('state.db')))

    def test_worker_refuses_nonprivate_ephemeral_home(self):
        h = self.bridge()
        original = subprocess.Popen
        def public_home(argv, **kwargs):
            argv = list(argv)
            index = argv.index('-I') - 1
            argv[index:index] = ['--chmod', '0755', '/work/home']
            return original(argv, **kwargs)
        with patch.object(h.subprocess, 'Popen', side_effect=public_home):
            with self.assertRaises(h.HistoryUnavailable):
                self.commit()
        self.assertFalse(list(self.root.rglob('state.db')))

    def test_execution_cancellation_closes_fds_and_active_returns_idle(self):
        h = self.bridge()
        before = len(os.listdir('/proc/self/fd'))
        with self.assertRaises(KeyboardInterrupt):
            with h.execution_lock(self.root, self.owner):
                self.assertTrue(h.active(self.root, self.owner))
                raise KeyboardInterrupt()
        self.assertFalse(h.active(self.root, self.owner))
        self.assertEqual(len(os.listdir('/proc/self/fd')), before)

    def test_storage_pool_exhaustion_is_nonblocking_and_does_not_write(self):
        h = self.bridge()
        acquired = 0
        try:
            for _ in range(4):
                self.assertTrue(h._POOL.acquire(blocking=False))
                acquired += 1
            with self.assertRaises(h.HistoryBusy):
                self.commit()
            self.assertFalse(self.root.exists())
        finally:
            for _ in range(acquired):
                h._POOL.release()

    def test_bad_owner_stat_refused_by_common_guard(self):
        h = self.bridge()
        with h.execution_lock(self.root, self.owner):
            lock = next(self.root.rglob('execution.lock'))
            real = lock.stat()
            fields = list(real)
            fields[4] = real.st_uid + 1
            with self.assertRaises(h.HistoryUnavailable):
                h._private(os.stat_result(fields))

    def test_native_batch_rolls_back_user_row_when_assistant_insert_fails(self):
        first = self.commit()
        database = next(self.root.rglob('state.db'))
        connection = sqlite3.connect(database)
        try:
            connection.execute("CREATE TRIGGER synthetic_fail_assistant BEFORE INSERT ON messages "
                               "WHEN NEW.role='assistant' BEGIN SELECT RAISE(ABORT,'synthetic refusal'); END")
            connection.commit()
        finally:
            connection.close()
        second_turn = str(uuid.uuid4())
        with self.assertRaises(self.bridge().HistoryUnavailable):
            self.commit(turn_id=second_turn, user_text='second synthetic', assistant_text='second answer')
        self.assertEqual(self.read()['pairs'], [first])
        connection = sqlite3.connect(database)
        try:
            self.assertEqual(connection.execute('SELECT count(*) FROM messages').fetchone()[0], 2)
            connection.execute('DROP TRIGGER synthetic_fail_assistant')
            connection.commit()
        finally:
            connection.close()
        second = self.commit(turn_id=second_turn, user_text='second synthetic', assistant_text='second answer')
        self.assertEqual(self.read()['pairs'], [first, second])

    def test_worker_exit_race_preserves_cancellation_and_closes_pipes(self):
        h = self.bridge()
        original_popen, original_killpg = subprocess.Popen, os.killpg
        processes = []
        def observed(*args, **kwargs):
            proc = original_popen(*args, **kwargs)
            processes.append(proc)
            return proc
        def exited_before_signal(pid, sig):
            original_killpg(pid, sig)
            processes[-1].wait(timeout=5)
            raise ProcessLookupError()
        with patch.object(h.subprocess, 'Popen', side_effect=observed), \
                patch.object(h.os, 'killpg', side_effect=exited_before_signal), \
                patch.object(h.selectors.DefaultSelector, 'select', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.commit()
        self.assertTrue(all(p.stdin.closed and p.stdout.closed for p in processes))

    def test_shared_data_root_keeps_all_created_descendants_private(self):
        # The configured app data root can also contain public engine assets.
        self.root.mkdir(mode=0o775)
        self.root.chmod(0o775)
        receipt = self.commit()
        self.assertEqual(self.read()['pairs'], [receipt])
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o775)
        for path in self.root.rglob('*'):
            self.assertEqual(path.stat().st_mode & 0o777, 0o700 if path.is_dir() else 0o600)

    def test_missing_read_never_creates_files(self):
        self.assertEqual(self.read(), {'pairs': [], 'history': []})
        self.assertFalse(self.root.exists())
