"""Authenticated, bounded turn admission; no user-controlled filesystem/engine IDs."""
from contextlib import ExitStack
from datetime import timedelta
import json
import os
from pathlib import Path
import re
import uuid
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from deploy import native_runner
from .credentials import CredentialUnavailable, resolve_key, owner_write_barrier
from .models import MemberAPIKey, Preparation, PreparationTurn


class PreparationError(Exception):
    pass


def archive_turn(preparation, turn):
    # Publication shares the deletion first-write barrier; it never takes an
    # execution flock while holding a DB lock. Local file I/O only inside here.
    with transaction.atomic():
        owner_write_barrier(preparation.user_id)
        if not PreparationTurn.objects.filter(pk=turn.pk, preparation_id=preparation.pk,
                preparation__user_id=preparation.user_id, preparation__deleted_at__isnull=True).exists():
            raise OSError('Archive unavailable')
        _archive_turn(preparation, turn)


def _archive_turn(preparation, turn):
    root = Path(getattr(settings, 'SENIOR_DATA_ROOT', settings.BASE_DIR / 'data'))
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = {'owner_id': str(preparation.user_id), 'conversation_id': str(preparation.pk),
               'turn_id': str(turn.pk), 'status': 'conversation_draft', 'user': turn.user_text,
               'assistant': turn.assistant_text, 'created_at': turn.created_at.isoformat(),
               'schedule_validation': 'not_performed',
               'approval': 'not_approved', 'initial_lecture_conditions': preparation.lecture_context}
    data = json.dumps(payload, ensure_ascii=False, indent=2).encode()
    with ExitStack() as stack:
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, fd)
        for part in ['users', str(preparation.user_id), 'conversations', str(preparation.pk)]:
            try:
                os.mkdir(part, mode=0o700, dir_fd=fd)
            except FileExistsError:
                pass
            fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            stack.callback(os.close, fd)
        name = str(turn.pk) + '.json'
        temporary = '.' + uuid.uuid4().hex + '.tmp'
        file_fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        try:
            with os.fdopen(file_fd, 'wb') as stream:
                stream.write(data); stream.flush(); os.fsync(stream.fileno())
            try:
                os.link(temporary, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
            except FileExistsError:
                pass
            old = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(old, 'rb') as stream:
                if stream.read(len(data) + 1) != data:
                    raise OSError('Archive mismatch')
            os.fsync(fd)
        finally:
            os.unlink(temporary, dir_fd=fd)
    # Readback of exact generated record precedes publishing archive success.
    PreparationTurn.objects.filter(pk=turn.pk, preparation=preparation).update(archived=True)


def run_turn(user, preparation, text, request_id):
    if preparation.history_backend == 'hermes':
        from .native_sessions import run_native_turn
        return run_native_turn(user, preparation, text, request_id)
    if preparation.history_backend != 'legacy':
        raise PreparationError('대화 저장 방식을 확인하지 못했습니다.')
    from deploy import native_history
    root = getattr(settings, 'SENIOR_DATA_ROOT', settings.BASE_DIR / 'data')
    try:
        # Match native lock ordering: owner flock -> short DB first-write.
        # No DB transaction is held across inference or waiting on the flock.
        with native_history.execution_lock(root, str(user.pk)):
            return _run_legacy_turn(user, preparation, text, request_id)
    except native_history.HistoryUnavailable:
        raise PreparationError('현재 요청을 시작하지 못했습니다. 진행 중인 대화를 먼저 확인해 주세요.') from None


def _run_legacy_turn(user, preparation, text, request_id):
    if preparation.user_id != user.pk:
        raise PreparationError('본인의 강의 준비만 사용할 수 있습니다.')
    text = text.strip()
    if not text or len(text) > 6000 or re.search(r'sk-[A-Za-z0-9_-]{16,}', text):
        raise PreparationError('내용은 1~6,000자로 입력하고 API 키는 대화에 넣지 마세요.')
    try:
        request_id = uuid.UUID(str(request_id))
    except (ValueError, TypeError):
        raise PreparationError('요청 식별자가 잘못되었습니다. 화면을 새로 열어 주세요.') from None
    key, revision = resolve_key(user)
    now = timezone.now()
    with transaction.atomic():
        # First write serializes admission even on SQLite; no DB transaction spans model I/O.
        owner_write_barrier(user.pk)
        if Preparation.objects.filter(pk=preparation.pk, user=user, deleted_at__isnull=True).update(updated_at=now) != 1:
            raise PreparationError('삭제된 준비 대화입니다. 새 강의 준비를 시작해 주세요.')
        preparation.refresh_from_db(fields=['lecture_context'])
        existing = PreparationTurn.objects.filter(preparation=preparation, request_id=request_id).first()
        if existing:
            if existing.user_text != text:
                raise PreparationError('이미 사용한 요청 식별자입니다. 다시 입력해 주세요.')
            return existing
        PreparationTurn.objects.filter(preparation__user=user, status='running', created_at__lt=now-timedelta(minutes=3)).update(
            status='failed', error='이전 실행이 중단되었습니다. 자동 재실행하지 않았습니다.', finished_at=now)
        if PreparationTurn.objects.filter(preparation__user=user, status='running').exists():
            raise PreparationError('이전 응답을 준비 중입니다. 완료 후 다시 보내 주세요.')
        if PreparationTurn.objects.filter(preparation__user=user, created_at__gt=now-timedelta(minutes=5)).count() >= 20:
            raise PreparationError('요청이 많습니다. 잠시 후 다시 보내 주세요.')
        history = []
        for old in preparation.turns.filter(status='succeeded'):
            history.extend([{'role': 'user', 'content': old.user_text}, {'role': 'assistant', 'content': old.assistant_text}])
        from .interview import generation_reserve
        from .lesson_research import EXTRA_BUDGET, checks_answer, enrich, model_input
        provider_text = model_input(preparation, text)
        reserve = generation_reserve(preparation, text)
        research_bytes = EXTRA_BUDGET if checks_answer(preparation,text) else len(provider_text.encode()) - len(text.encode())
        if len(json.dumps(history, ensure_ascii=False).encode()) + len(text.encode()) + research_bytes + reserve > 90000:
            if reserve:
                raise PreparationError('대화가 길어졌습니다. 지금까지의 대화로 강의안을 생성해 주세요.')
            raise PreparationError('대화가 길어졌습니다. 새 강의 준비를 시작해 주세요.')
        turn = PreparationTurn.objects.create(preparation=preparation, request_id=request_id, user_text=text)
    try:
        from .interview import options
        provider_text = enrich(user, preparation, history, text, key, revision)
        result = native_runner.generate(key, [*history, {'role': 'user', 'content': provider_text}], request_id=str(turn.pk), **options(preparation, text))
        with transaction.atomic():
            owner_write_barrier(user.pk)
            if not Preparation.objects.filter(pk=preparation.pk,user=user,deleted_at__isnull=True).exists():
                raise PreparationError('삭제된 준비 대화입니다. 응답을 보존하지 않았습니다.')
            if not MemberAPIKey.objects.filter(user=user, revision=revision).exists():
                raise PreparationError('실행 중 API 키가 변경·삭제되었습니다. 이전 키의 응답은 보존하지 않았습니다.')
            turn.assistant_text = result['text']
            turn.status = 'succeeded'; turn.finished_at = timezone.now()
            turn.save(update_fields=['assistant_text', 'status', 'finished_at'])
            if preparation.title == '다음 강의 준비':
                preparation.title = text[:60]
                preparation.save(update_fields=['title'])
        try:
            archive_turn(preparation, turn)
        except OSError:
            # The authoritative owned DB still preserves the reply; never claim the file copy succeeded.
            turn.error = '대화는 보존됐지만 사용자 폴더 복사본 저장은 실패했습니다.'
            turn.save(update_fields=['error'])
    except (native_runner.AgentUnavailable, PreparationError) as exc:
        turn.status = 'failed'; turn.error = str(exc)[:200]
        turn.finished_at = timezone.now(); turn.save(update_fields=['status', 'error', 'finished_at'])
    except Exception:
        turn.status = 'failed'; turn.error = '요청을 완료하지 못했습니다. 자동 재시도하지 않았습니다.'
        turn.finished_at = timezone.now(); turn.save(update_fields=['status', 'error', 'finished_at'])
    return turn
