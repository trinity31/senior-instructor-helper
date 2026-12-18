"""Fixed storage-only worker. Launch exclusively in the networkless bridge sandbox."""
import hashlib
import json
import os
from pathlib import Path
import resource
import sys
import uuid

os.umask(0o077)
resource.setrlimit(resource.RLIMIT_CPU, (12, 12))
resource.setrlimit(resource.RLIMIT_AS, (768 * 1024 * 1024,) * 2)
resource.setrlimit(resource.RLIMIT_FSIZE, (64 * 1024 * 1024,) * 2)
resource.setrlimit(resource.RLIMIT_NOFILE, (96, 96))
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
sys.path[:0] = ['/engine', '/deps']


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def canonical(value):
    assert isinstance(value, str) and str(uuid.UUID(value)) == value
    return value


def binding(packet):
    return {key: canonical(packet[key]) for key in ('owner_id', 'preparation_id', 'session_id')}


def inspect(db, packet):
    expected = binding(packet)
    session = db.get_session(packet['session_id'])
    assert session is not None
    assert session['id'] == expected['session_id']
    assert session['user_id'] == expected['owner_id']
    assert session['session_key'] == f"senior:{expected['owner_id']}:{expected['preparation_id']}"
    assert session['source'] == 'senior_instructor_native' and session['model'] == 'gpt-6.1-sol'
    assert session.get('model_config') in (None, {}, '{}')
    rows = db.get_messages(packet['session_id'], include_inactive=True)
    assert len(rows) % 2 == 0
    pairs, history, seen = [], [], set()
    for i in range(0, len(rows), 2):
        user, assistant = rows[i:i + 2]
        metadata = []
        for row, role in ((user, 'user'), (assistant, 'assistant')):
            assert row['role'] == role and isinstance(row['content'], str)
            assert row.get('active', 1) == 1
            assert set(row['display_metadata']) == {'senior'}
            meta = row['display_metadata']['senior']
            assert set(meta) == set(expected) | {'turn_id', 'input_hash', 'key_revision', 'response_hash', 'role'}
            assert all(meta[k] == v for k, v in expected.items()) and meta['role'] == role
            canonical(meta['turn_id'])
            canonical(meta['key_revision'])
            assert len(meta['input_hash']) == 64 and all(c in '0123456789abcdef' for c in meta['input_hash'])
            assert meta['response_hash'] == digest(assistant['content'])
            metadata.append({k: v for k, v in meta.items() if k != 'role'})
            history.append({'role': role, 'content': row['content']})
        assert metadata[0] == metadata[1]
        meta = metadata[0]
        assert meta['turn_id'] not in seen
        seen.add(meta['turn_id'])
        pairs.append(dict(turn_id=meta['turn_id'], input_hash=meta['input_hash'], key_revision=meta['key_revision'],
                          user_message_id=user['id'], assistant_message_id=assistant['id'],
                          response_hash=meta['response_hash'], user_text=user['content'], assistant_text=assistant['content']))
    return {'pairs': pairs, 'history': history}


def run(packet):
    # Independently refuse an accidentally network-shared launcher. No socket or
    # provider probe is needed; namespace identity is a kernel-local witness.
    assert os.stat('/proc/self/ns/net').st_ino != int(os.environ['HISTORY_PARENT_NETNS'])
    for directory in ('/work', '/work/home', '/work/managed', '/work/tmp'):
        info = os.stat(directory, follow_symlinks=False)
        assert info.st_uid == os.geteuid() and info.st_mode & 0o777 == 0o700
    from hermes_state import SessionDB
    binding(packet)
    path = Path('/store/state.db')
    if packet['operation'] == 'read' and path.exists():
        # SQLite's mode=ro may still need a private WAL index. Copy the locked
        # native files to ephemeral tmpfs; /store itself stays kernel read-only.
        import shutil
        snapshot = Path('/work/snapshot')
        snapshot.mkdir(mode=0o700)
        for suffix in ('', '-wal', '-shm'):
            source = Path('/store/state.db' + suffix)
            if source.exists():
                assert source.stat().st_size <= 64 * 1024 * 1024
                shutil.copyfile(source, snapshot / ('state.db' + suffix))
        path = snapshot / 'state.db'
    state = {'pairs': [], 'history': []}
    if path.exists():
        db = SessionDB(db_path=path, read_only=True)
        try:
            state = inspect(db, packet)
        finally:
            db.close()
    if packet['operation'] == 'read':
        return state
    assert packet['operation'] == 'commit'
    canonical(packet['turn_id'])
    canonical(packet['key_revision'])
    expected = {k: packet[k] for k in ('turn_id', 'input_hash', 'key_revision', 'user_text', 'assistant_text')}
    for receipt in state['pairs']:
        if receipt['turn_id'] == packet['turn_id']:
            assert all(receipt[k] == v for k, v in expected.items())
            return receipt
    db = SessionDB(db_path=path, read_only=False)
    try:
        if not path.exists() or db.get_session(packet['session_id']) is None:
            db.create_session(packet['session_id'], source='senior_instructor_native',
                              model='gpt-6.1-sol', model_config={}, user_id=packet['owner_id'],
                              session_key=f"senior:{packet['owner_id']}:{packet['preparation_id']}")
        inspect(db, packet)
        base = dict(binding(packet), turn_id=packet['turn_id'], input_hash=packet['input_hash'],
                    key_revision=packet['key_revision'], response_hash=digest(packet['assistant_text']))
        messages = [dict(role=role, content=packet[role + '_text'],
                         _message_uid=str(uuid.uuid5(uuid.UUID(packet['turn_id']), role)),
                         display_metadata={'senior': dict(base, role=role)}) for role in ('user', 'assistant')]
        assert db.append_messages_batch(packet['session_id'], messages) == 2
        receipt = inspect(db, packet)['pairs'][-1]
        assert all(receipt[k] == v for k, v in expected.items())
        return receipt
    finally:
        db.close()


if __name__ == '__main__':
    try:
        raw = sys.stdin.buffer.read(2_000_001)
        assert len(raw) <= 2_000_000
        result = run(json.loads(raw))
        output = json.dumps({'ok': True, 'result': result}, ensure_ascii=False).encode('utf-8')
        assert len(output) <= 8_000_000
        sys.stdout.buffer.write(output)
    except Exception:
        sys.stdout.write('{"ok":false}')
        sys.exit(1)
