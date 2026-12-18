"""Owner-bound explicit approval of an exact displayed material snapshot. No LLM calls."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import uuid
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from .models import Preparation, PreparationApproval

SALT = 'senior-instructor-material-approval-v1'


class ApprovalError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def material(preparation, turn):
    if preparation.history_backend == 'hermes' and not getattr(turn, '_native_verified', False):
        from .native_sessions import resolve_turns
        from .preparation_service import PreparationError
        try:
            turn = resolve_turns(preparation, [turn])[0]
        except PreparationError:
            raise ApprovalError('대화 기록을 확인하지 못해 승인하지 않았습니다.') from None
    return {'owner_id': str(preparation.user_id), 'preparation_id': str(preparation.pk),
            'source_turn_id': str(turn.pk), 'title': preparation.title,
            'initial_lecture_conditions': preparation.lecture_context,
            'user_request': turn.user_text, 'content': turn.assistant_text}


def material_hash(snapshot):
    return hashlib.sha256(json.dumps(snapshot, ensure_ascii=False, sort_keys=True,
                          separators=(',', ':')).encode('utf-8')).hexdigest()


def manual_material(preparation, turn, revision):
    from .manual_service import body_hash
    if (revision.preparation_id != preparation.pk or revision.owner_id != preparation.user_id
            or revision.source_turn_id != turn.pk or body_hash(revision.body) != revision.body_hash
            or material_hash(material(preparation, turn)) != revision.source_hash):
        raise ApprovalError('수정본과 AI 원본의 연결을 확인하지 못했습니다.')
    snapshot = material(preparation, turn)
    snapshot['content'] = revision.body
    snapshot['human_source'] = {'label': '강사 수정본', 'revision_id': str(revision.pk),
        'revision_version': revision.version, 'body_hash': revision.body_hash,
        'source_material_hash': revision.source_hash, 'editor_owner_id': str(revision.owner_id)}
    return snapshot


def approval_token(preparation, turn, revision=None):
    bound = {'owner': str(preparation.user_id), 'preparation': str(preparation.pk),
             'turn': str(turn.pk)}
    if revision is not None:
        bound['revision'] = str(revision.pk)
        snapshot = manual_material(preparation, turn, revision)
    else:
        snapshot = material(preparation, turn)
    bound['hash'] = material_hash(snapshot)
    return signing.dumps(bound, salt=SALT)


def approve_latest(user, preparation_id, token):
    try:
        if not isinstance(token, str) or len(token) > 4096:
            raise ValueError('Wrong token')
        bound = signing.loads(token or '', salt=SALT, max_age=24*60*60)
        if not isinstance(bound, dict) or bound.get('owner') != str(user.pk) or bound.get('preparation') != str(preparation_id):
            raise ValueError('Wrong binding')
        turn_id = uuid.UUID(bound['turn'])
        revision_id = uuid.UUID(bound['revision']) if 'revision' in bound else None
        expected_hash = bound['hash']
        if not isinstance(expected_hash, str) or len(expected_hash) != 64:
            raise ValueError('Wrong hash')
    except (signing.BadSignature, ValueError, KeyError, TypeError):
        raise ApprovalError('승인 확인 정보가 만료되었거나 잘못되었습니다. 화면을 다시 열어 검토해 주세요.', 400) from None
    with transaction.atomic():
        # Same first-write barrier as turn admission: safe on SQLite, not just row-lock DBs.
        from .credentials import owner_write_barrier
        owner_write_barrier(user.pk)
        if Preparation.objects.filter(pk=preparation_id, user=user, deleted_at__isnull=True, purged_at__isnull=True).update(updated_at=timezone.now()) != 1:
            raise ApprovalError('본인의 강의 준비를 찾지 못했습니다.', 404)
        preparation = Preparation.objects.get(pk=preparation_id, user=user)
        result = preparation.approvals.filter(owner=user, source_turn_id=turn_id, source_revision_id=revision_id).first()
        if result:
            if result.content_hash != expected_hash or material_hash(result.snapshot) != expected_hash:
                raise ApprovalError('승인한 자료와 내용이 다릅니다. 확정본을 다시 확인해 주세요.')
        else:
            from .native_sessions import resolve_turns
            from .preparation_service import PreparationError
            try:
                turns = resolve_turns(preparation, preparation.turns.all())
            except PreparationError:
                raise ApprovalError('대화 기록을 확인하지 못해 승인하지 않았습니다.') from None
            if not turns or any(t.status == 'running' for t in turns):
                raise ApprovalError('답변 준비가 완료된 후 최신 자료를 검토하고 승인해 주세요.')
            latest = turns[-1]
            if latest.pk != turn_id or latest.status != 'succeeded' or not latest.assistant_text.strip():
                raise ApprovalError('더 최신 요청이 있거나 승인 가능한 답변이 없습니다. 최신 화면을 확인해 주세요.')
            revision = preparation.manual_revisions.filter(source_turn_id=turn_id, owner=user).first()
            if (revision.pk if revision else None) != revision_id:
                raise ApprovalError('더 최신 강사 수정본이 있습니다. 저장된 최신 수정본을 검토해 주세요.')
            snapshot = manual_material(preparation, latest, revision) if revision else material(preparation, latest)
            if material_hash(snapshot) != expected_hash:
                raise ApprovalError('화면에서 확인한 자료가 변경되었습니다. 최신 내용을 다시 검토해 주세요.')
            version = (preparation.approvals.aggregate(value=Max('version'))['value'] or 0) + 1
            result = PreparationApproval.objects.create(preparation=preparation, owner=user,
                    source_turn_id=latest.pk, source_revision=revision, version=version, snapshot=snapshot, content_hash=expected_hash)
    # The DB snapshot is authoritative; a failed separate copy is explicitly reported.
    try:
        archive_approval(result)
    except OSError:
        PreparationApproval.objects.filter(pk=result.pk, owner=user).update(archived=False)
    try:
        result.refresh_from_db()
    except PreparationApproval.DoesNotExist:
        raise ApprovalError('자료를 찾지 못했습니다.',404) from None
    return result


def archive_approval(approval):
    from .credentials import owner_write_barrier
    with transaction.atomic():
        owner_write_barrier(approval.owner_id)
        if not PreparationApproval.objects.filter(pk=approval.pk, owner_id=approval.owner_id,
                preparation__deleted_at__isnull=True).exists():
            raise OSError('Archive unavailable')
        _archive_approval(approval)


def _archive_approval(approval):
    if material_hash(approval.snapshot) != approval.content_hash:
        raise OSError('Approval snapshot digest mismatch')
    root = Path(getattr(settings, 'SENIOR_DATA_ROOT', settings.BASE_DIR / 'data'))
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = {'schema': 'senior-lecture-approval-v1', 'status': 'approved',
        'approval_id': str(approval.pk), 'version': approval.version,
        'approved_at': approval.approved_at.isoformat(), 'content_hash': approval.content_hash,
        'snapshot': approval.snapshot, 'schedule_validation': 'not_performed'}
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2).encode('utf-8')
    with ExitStack() as stack:
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, fd)
        for part in ['users', str(approval.owner_id), 'approvals', str(approval.preparation_id)]:
            try:
                os.mkdir(part, mode=0o700, dir_fd=fd)
            except FileExistsError:
                pass
            fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            stack.callback(os.close, fd)
        name = str(approval.pk) + '.json'
        temporary = '.' + uuid.uuid4().hex + '.tmp'
        file_fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        try:
            with os.fdopen(file_fd, 'wb') as stream:
                stream.write(data); stream.flush(); os.fsync(stream.fileno())
            try:
                os.link(temporary, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
            except FileExistsError:
                pass
            check_fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(check_fd, 'rb') as stream:
                if stream.read(len(data) + 1) != data:
                    raise OSError('Approval archive mismatch')
            os.fsync(fd)
        finally:
            os.unlink(temporary, dir_fd=fd)
    PreparationApproval.objects.filter(pk=approval.pk, owner_id=approval.owner_id).update(archived=True)
