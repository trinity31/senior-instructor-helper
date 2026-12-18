import hashlib
import json
import uuid
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.db.models import Q
from django.shortcuts import render, redirect, get_object_or_404
from .credentials import owner_write_barrier
from .models import Preparation
from .preparation_copy import copy_material, create_copy, ApprovalError
from .preparation_service import PreparationError
from .lesson_forms import initial_lesson_message
from . import lesson_research as research

SALT = 'choose-plan-v1'
FIRST = '수업이 끝날 때 수강생이 혼자 할 수 있으면 좋겠는 일은 무엇인가요?'


def choose(request, form):
    user = request.user
    mode = request.POST.get('mode')
    context = form.lecture_context()
    key = form.cleaned_data['request_id']
    owned = Preparation.objects.filter(user=user, deleted_at=None, purged_at=None)
    if mode not in ('new', 'copy'):
        choices = []
        if mode == 'pick':
            sources = owned.filter(Q(approvals__isnull=False) | Q(manual_revisions__isnull=False)).distinct().order_by('-updated_at')
            for source in sources:
                try:
                    label, _, state = copy_material(source)
                except ApprovalError:
                    continue
                token = signing.dumps([str(source.pk), state, str(key), context], salt=SALT, compress=True)
                choices.append((source, token, label))
        return render(request, 'preparation/choose.html', dict(form=form, picking=mode=='pick', choices=choices))
    search_state = None
    with transaction.atomic():
        owner_write_barrier(user.pk)
        existing = Preparation.objects.filter(user=user, creation_request_id=key).first()
        if mode == 'copy':
            try:
                pk, state, nonce, target = signing.loads(request.POST.get('source',''), salt=SALT, max_age=86400)
            except signing.BadSignature:
                raise PreparationError('다시 가져올 강의안을 선택해 주세요.') from None
            source = get_object_or_404(owned, pk=pk)
            _, body, current = copy_material(source)
            if (state, nonce, target) != (current, str(key), context):
                raise PreparationError('수업이나 원본이 변경되었습니다. 다시 선택해 주세요.')
            context['import_source'] = str(source.pk)
            if not existing:
                existing = create_copy(source, context, body, key)
            dest = 'member_manual_edit'
        else:
            context['interview'] = True
            if not existing:
                options = dict(history_backend='hermes', hermes_session_id=uuid.uuid4()) if settings.SENIOR_NATIVE_SESSIONS else {}
                research.check_quota(user)
                search_state = research.pending()
                existing = Preparation.objects.create(user=user, creation_request_id=key, title=context['topic'][:80],
                    lecture_context={**context,research.FIELD:search_state}, **options)
            dest = 'member_preparation'
        if existing.deleted_at or existing.purged_at or {k:v for k,v in existing.lecture_context.items() if k not in research.INTERNAL_FIELDS} != context:
            raise PreparationError('이미 사용된 요청입니다. 새 강의 준비 화면을 다시 열어 주세요.')
    if search_state:
        research.execute(user, existing, search_state['attempt'])
    return redirect(dest, preparation_id=existing.pk)


ANSWER_PREFIX = '수업 준비 문답 — 강사의 답변:\n'
NEXT = '수업에서 꼭 다루고 싶거나 피하고 싶은 내용이 더 있나요?'


def generation_message(row, *, legacy=False):
    context = {k: v for k, v in row.lecture_context.items() if k not in ('interview', *research.INTERNAL_FIELDS)}
    tail = ('앞서 나눈 세 차례의 문답을 모두 반영해 전체 강의안을 완성해 주세요.' if legacy else
            '지금까지 나눈 문답을 반영해 전체 강의안을 완성해 주세요. 답변이 없으면 처음 입력한 수업 조건을 사용하세요.')
    return initial_lesson_message(context) + '\n' + tail


def is_generation(row, turn, *, allow_legacy=False):
    for legacy in ((False, True) if allow_legacy else (False,)):
        prompt = generation_message(row, legacy=legacy)
        if (turn.user_text == prompt or
                turn.input_hash == hashlib.sha256(prompt.encode()).hexdigest()):
            return True
    return False


def stage(row, turns):
    if not row.lecture_context.get('interview'):
        return {}
    done = 0
    running_generation = False
    for turn in turns:
        generated = is_generation(row, turn, allow_legacy=done == 3)
        if turn.status == 'succeeded':
            if generated:
                return {}
            done += 1
        elif turn.status == 'running':
            running_generation = generated
    return dict(interview=True, first=(research.display(row) or {}).get('first',FIRST), number=done+1,
                running_generation=running_generation,
                request_id=uuid.uuid5(row.pk, str(turns[-1].pk) if turns else 'start'))


def latest_choices(turns):
    from deploy.native_runner import question_parts
    last = next((t for t in reversed(turns) if t.status=='succeeded'), None)
    if not last:
        return []
    question, choices = question_parts(last.assistant_text)
    inline = question or last.assistant_text.partition('\n')[0].strip()
    # A device-mix question can list the alternatives inline instead of as bullets.
    if (len(inline) <= 160 and inline.endswith(('?', '？'))
            and all(brand in inline for brand in ('갤럭시', '아이폰'))
            and any(word in inline for word in ('섞', '혼용', '혼합'))
            and any(word in inline for word in ('스마트폰', '기종', '수강생', '아니면'))):
        return ['갤럭시', '아이폰', '섞여있음']
    return choices


def answer_text(text, *, first=False):
    if text.startswith(ANSWER_PREFIX):
        text = text[len(ANSWER_PREFIX):]
    return text.partition('\n답변: ')[2] if first and text.startswith('{') and '\n답변: ' in text else text


def prepare(row, step, text, action):
    if action == 'generate':
        return generation_message(row)
    if not text.strip() or len(text)>3000:
        raise PreparationError('답변을 1~3,000자로 입력해 주세요.')
    header = ''
    if step['number']==1:
        context = {k: v for k, v in row.lecture_context.items() if k not in ('interview', *research.INTERNAL_FIELDS)}
        header = json.dumps(context,ensure_ascii=False)+'\n'+step['first']+'\n답변: '
    return ANSWER_PREFIX + header + text.strip()


def generation_reserve(row, text):
    # Leave room for the next stored question and the user's final generation action.
    if options(row, text):
        return len(generation_message(row).encode()) + 2200
    return 0


def options(row, text):
    if row.lecture_context.get('interview') and text.startswith(ANSWER_PREFIX):
        return {'_purpose': 'question'}
    return {}
