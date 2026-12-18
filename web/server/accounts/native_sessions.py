"""Native transcript authority plus isolated inference; no gateway/profile inheritance.

The app owns request admission/status. A storage-only bridge commits native message
pairs after the shared credential fence. The inference worker never sees the store.
"""
from copy import copy
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import re
import uuid
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from deploy import native_runner
from .credentials import CredentialUnavailable, owner_write_barrier, resolve_key
from .models import MemberAPIKey, Preparation, PreparationTurn
from .preparation_service import PreparationError

STORAGE_ERROR = '대화 기록 저장소를 확인하지 못했습니다. 자동 재실행하지 않았습니다. 잠시 후 다시 확인해 주세요.'
UNCERTAIN = '이전 요청의 완료 여부를 확인하지 못했습니다. 자동 재실행하지 않았습니다. 내용을 확인한 뒤 새 요청을 보내 주세요.'


def _history():
    from deploy import native_history
    return native_history


def _root():
    return Path(getattr(settings, 'SENIOR_DATA_ROOT', settings.BASE_DIR/'data'))


def _hash(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _read(preparation):
    if preparation.history_backend != 'hermes' or not preparation.hermes_session_id:
        raise PreparationError(STORAGE_ERROR)
    try:
        value = _history().read(_root(), str(preparation.user_id), str(preparation.pk), str(preparation.hermes_session_id))
        if not isinstance(value, dict) or set(value) != {'pairs', 'history'}:
            raise ValueError('Wrong history envelope')
        if not isinstance(value['pairs'], list) or not isinstance(value['history'], list):
            raise ValueError('Wrong history types')
        # Only explicit provider-facing fields cross the existing HTTP transport.
        for message in value['history']:
            if (not isinstance(message, dict) or set(message) != {'role','content'}
                    or message['role'] not in {'user','assistant'} or not isinstance(message['content'],str)):
                raise ValueError('Wrong inference history')
        ledger = {str(t.pk): t for t in preparation.turns.all()}
        seen = set()
        projected = []
        for pair in value['pairs']:
            if not isinstance(pair, dict) or pair.get('turn_id') not in ledger or pair['turn_id'] in seen:
                raise ValueError('Unmapped native receipt')
            turn = ledger[pair['turn_id']]
            checked = _receipt(turn, [pair])
            if checked is None:
                raise ValueError('Invalid native receipt')
            seen.add(pair['turn_id'])
            projected.extend([{'role':'user','content':pair['user_text']},
                              {'role':'assistant','content':pair['assistant_text']}])
        if value['history'] != projected:
            raise ValueError('Native history differs from committed receipts')
        if any((t.status == 'succeeded' or t.native_phase == 'committed') and key not in seen
               for key, t in ledger.items()):
            raise ValueError('Committed native history missing')
        return value
    except PreparationError:
        raise
    except Exception:
        raise PreparationError(STORAGE_ERROR) from None


def _receipt(turn, pairs):
    expected = {'turn_id','input_hash','key_revision','user_message_id','assistant_message_id',
                'response_hash','user_text','assistant_text'}
    found = [p for p in pairs if isinstance(p,dict) and p.get('turn_id') == str(turn.pk)]
    if not found:
        return None
    if len(found) != 1:
        raise PreparationError(STORAGE_ERROR)
    pair = found[0]
    if (set(pair) != expected or pair['input_hash'] != turn.input_hash
            or pair['key_revision'] != str(turn.key_revision)
            or not isinstance(pair['user_text'],str) or not isinstance(pair['assistant_text'],str)
            or not pair['assistant_text'].strip() or _hash(pair['user_text']) != turn.input_hash
            or pair['response_hash'] != _hash(pair['assistant_text'])
            or any(type(pair[k]) is not int or pair[k] < 1 for k in ['user_message_id','assistant_message_id'])
            or pair['user_message_id'] >= pair['assistant_message_id']
            or (turn.response_hash and turn.response_hash != pair['response_hash'])
            or (turn.native_user_message_id is not None and turn.native_user_message_id != pair['user_message_id'])
            or (turn.native_assistant_message_id is not None and turn.native_assistant_message_id != pair['assistant_message_id'])):
        raise PreparationError(STORAGE_ERROR)
    return pair


def _project(turn, pair):
    projected = copy(turn)
    if pair is not None:
        projected.user_text = pair['user_text']
        projected.assistant_text = pair['assistant_text']
        projected.status = 'succeeded'
        projected.native_phase = 'committed'
        projected.error = ''
        projected._native_verified = True
    elif turn.status == 'succeeded' or turn.native_phase == 'committed':
        raise PreparationError(STORAGE_ERROR)
    elif turn.status == 'running':
        try:
            active = _history().active(_root(), str(turn.preparation.user_id))
            if type(active) is not bool:
                raise ValueError('Wrong execution state')
        except Exception:
            raise PreparationError(STORAGE_ERROR) from None
        if not active:
            projected.status = 'failed'
            projected.native_phase = 'uncertain'
            projected.error = UNCERTAIN
    return projected


def resolve_turns(preparation, turns):
    """Read-only display/approval projection; never repairs DB or resolves a key."""
    turns = list(turns)
    if preparation.history_backend == 'legacy':
        return turns
    if preparation.history_backend != 'hermes':
        raise PreparationError(STORAGE_ERROR)
    pairs = _read(preparation)['pairs']
    return [_project(t, _receipt(t, pairs)) for t in turns]


def _apply(turn, pair):
    """Caller owns the app first-write barrier. Native receipt already committed."""
    checked = _receipt(turn, [pair])
    if checked is None:
        raise PreparationError(STORAGE_ERROR)
    values = {'status':'succeeded', 'native_phase':'committed', 'error':'',
        'user_text':'', 'assistant_text':'', 'native_user_message_id':pair['user_message_id'],
        'native_assistant_message_id':pair['assistant_message_id'], 'response_hash':pair['response_hash'],
        'finished_at':turn.finished_at or timezone.now()}
    if PreparationTurn.objects.filter(pk=turn.pk,preparation_id=turn.preparation_id).update(**values) != 1:
        raise PreparationError(STORAGE_ERROR)
    for key, value in values.items():
        setattr(turn,key,value)
    return _project(turn,pair)


def _existing(user, preparation, turn, input_hash):
    with transaction.atomic():
        owner_write_barrier(user.pk)
        if not Preparation.objects.filter(pk=preparation.pk, user=user, deleted_at__isnull=True).exists():
            raise PreparationError('삭제된 준비 대화입니다. 새 강의 준비를 시작해 주세요.')
        if turn.input_hash != input_hash:
            raise PreparationError('이미 사용한 요청 식별자입니다. 다시 입력해 주세요.')
        # Recover by native receipt even after credential deletion, but never
        # after deletion admission closed. No execution-lock acquisition here.
        pair = _receipt(turn, _read(preparation)['pairs'])
        if pair is not None:
            return _apply(turn,pair)
        return _project(turn,None)


def _settle_orphaned(user):
    """Caller holds owner execution flock + first-write barrier; no native worker remains."""
    for old in PreparationTurn.objects.filter(preparation__user=user,status='running').select_related('preparation'):
        if old.preparation.history_backend == 'hermes':
            pair = _receipt(old, _read(old.preparation)['pairs'])
            if pair is not None:
                _apply(old,pair)
            else:
                old.status='failed';old.native_phase='uncertain';old.error=UNCERTAIN;old.finished_at=timezone.now()
                old.save(update_fields=['status','native_phase','error','finished_at'])
        elif old.created_at < timezone.now()-timedelta(minutes=3):
            old.status='failed';old.error='이전 실행이 중단되었습니다. 자동 재실행하지 않았습니다.';old.finished_at=timezone.now()
            old.save(update_fields=['status','error','finished_at'])
        else:
            raise PreparationError('이전 응답을 준비 중입니다. 완료 후 다시 보내 주세요.')


def run_native_turn(user, preparation, text, request_id):
    if preparation.user_id != user.pk:
        raise PreparationError('본인의 강의 준비만 사용할 수 있습니다.')
    text=text.strip()
    if not text or len(text)>6000 or re.search(r'sk-[A-Za-z0-9_-]{16,}',text):
        raise PreparationError('내용은 1~6,000자로 입력하고 API 키는 대화에 넣지 마세요.')
    try:
        request_id=uuid.UUID(str(request_id))
    except (ValueError,TypeError):
        raise PreparationError('요청 식별자가 잘못되었습니다. 화면을 새로 열어 주세요.') from None
    input_hash=_hash(text)
    existing=PreparationTurn.objects.filter(preparation=preparation,request_id=request_id).first()
    if existing is not None:
        return _existing(user,preparation,existing,input_hash)
    try:
        lock=_history().execution_lock(_root(),str(user.pk))
        with lock:
            return _execute(user,preparation,text,request_id,input_hash)
    except (PreparationError,CredentialUnavailable):
        raise
    except Exception:
        raise PreparationError('현재 요청을 시작하지 못했습니다. 진행 중인 대화를 먼저 확인해 주세요.') from None


def _execute(user, preparation, text, request_id, input_hash):
    with transaction.atomic():
        owner_write_barrier(user.pk)
        if Preparation.objects.filter(pk=preparation.pk,user=user,deleted_at__isnull=True).update(updated_at=timezone.now()) != 1:
            raise PreparationError('삭제된 준비 대화입니다. 새 강의 준비를 시작해 주세요.')
        preparation.refresh_from_db(fields=['lecture_context'])
        existing=PreparationTurn.objects.filter(preparation=preparation,request_id=request_id).first()
        if existing is not None:
            return _existing(user,preparation,existing,input_hash)
        _settle_orphaned(user)
        if PreparationTurn.objects.filter(preparation__user=user,created_at__gt=timezone.now()-timedelta(minutes=5)).count()>=20:
            raise PreparationError('요청이 많습니다. 잠시 후 다시 보내 주세요.')
        history=_read(preparation)['history']
        from .interview import generation_reserve
        from .lesson_research import EXTRA_BUDGET, checks_answer, enrich, model_input
        provider_text = model_input(preparation, text)
        reserve = generation_reserve(preparation, text)
        research_bytes = EXTRA_BUDGET if checks_answer(preparation,text) else len(provider_text.encode()) - len(text.encode())
        if len(json.dumps(history, ensure_ascii=False).encode()) + len(text.encode()) + research_bytes + reserve > 90000:
            if reserve:
                raise PreparationError('대화가 길어졌습니다. 지금까지의 대화로 강의안을 생성해 주세요.')
            raise PreparationError('대화가 길어졌습니다. 새 강의 준비를 시작해 주세요.')
        key, revision=resolve_key(user)
        turn=PreparationTurn.objects.create(preparation=preparation,request_id=request_id,user_text=text,
            input_hash=input_hash,key_revision=revision,native_phase='pending')
    try:
        # This durable marker distinguishes a possibly billed execution from unstarted work.
        PreparationTurn.objects.filter(pk=turn.pk).update(native_phase='dispatched')
        turn.native_phase='dispatched'
        from .interview import options
        provider_text = enrich(user, preparation, history, text, key, revision)
        result=native_runner.generate(key,[*history,{'role':'user','content':provider_text}],request_id=str(turn.pk), **options(preparation, text))
        answer=result.get('text')
        if not isinstance(answer,str) or not answer.strip() or len(answer.encode())>250000 or key in answer:
            raise PreparationError('모델 응답을 안전하게 처리하지 못했습니다.')
        with transaction.atomic():
            owner_write_barrier(user.pk)
            if not Preparation.objects.filter(pk=preparation.pk,user=user,deleted_at__isnull=True).exists():
                raise PreparationError('삭제된 준비 대화입니다. 응답을 보존하지 않았습니다.')
            if not MemberAPIKey.objects.filter(user=user,revision=revision).exists():
                raise PreparationError('실행 중 API 키가 변경·삭제되었습니다. 이전 키의 응답은 보존하지 않았습니다.')
            pair=_history().commit(_root(),str(user.pk),str(preparation.pk),str(preparation.hermes_session_id),
                turn_id=str(turn.pk),input_hash=input_hash,key_revision=str(revision),user_text=text,assistant_text=answer)
            projected=_apply(turn,pair)
            if preparation.title=='다음 강의 준비':
                preparation.title=text[:60];preparation.save(update_fields=['title'])
            return projected
    except Exception as exc:
        # Commit may have succeeded even when its reply or app transaction was lost.
        # Reconcile by receipt; NEVER restart inference to settle an ambiguous result.
        try:
            pair=_receipt(turn,_read(preparation)['pairs'])
        except PreparationError:
            pair=None
        if pair is not None:
            try:
                with transaction.atomic():
                    owner_write_barrier(user.pk)
                    return _apply(turn,pair)
            except Exception:
                return _project(turn,pair)
        message=str(exc) if isinstance(exc,PreparationError) else UNCERTAIN
        PreparationTurn.objects.filter(pk=turn.pk).update(status='failed',native_phase='uncertain',
            error=message[:240],finished_at=timezone.now())
        turn.refresh_from_db()
        return turn
