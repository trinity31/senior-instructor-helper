import re
import uuid
from datetime import datetime
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseNotAllowed, JsonResponse
from django.template.loader import render_to_string
from django.shortcuts import get_object_or_404, redirect, render
from .credentials import CredentialUnavailable, save_key, delete_key
from .models import MemberAPIKey, Preparation, PreparationApproval


@login_required
def key_settings(request):
    error = None
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'delete':
            delete_key(request.user)
            messages.success(request, '등록 키를 삭제했습니다. 이후 요청은 실행되지 않습니다.')
            return redirect('member_key')
        value = request.POST.get('api_key', '')
        if action != 'save' or not re.fullmatch(r'sk-[A-Za-z0-9_-]{20,500}', value):
            error = '올바른 OpenAI API 키를 입력해 주세요. 입력값은 다시 표시하지 않습니다.'
        else:
            try:
                save_key(request.user, value)
            except (CredentialUnavailable, OSError):
                error = 'API 키를 안전하게 저장하지 못했습니다. 운영자에게 문의해 주세요.'
            else:
                messages.success(request, 'API 키를 암호화 저장했습니다. 모델 연결 성공을 확인한 것은 아닙니다.')
                return redirect('member_key')
    elif request.method != 'GET':
        return HttpResponseNotAllowed(['GET', 'POST'])
    row = MemberAPIKey.objects.filter(user=request.user).only('updated_at').first()
    return render(request, 'preparation/key.html', {'key_registered': row is not None, 'key_updated': row.updated_at if row else None, 'error': error})


@transaction.non_atomic_requests
@login_required
def preparation_list(request):
    # Retain old form submissions/retry identities from tabs opened before this UX split.
    if request.method == 'POST':
        return preparation_new(request)
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET', 'POST'])
    from .lesson_forms import KOREA
    from django.core.paginator import Paginator
    place = request.GET.get('location', '').strip()
    group = request.GET.get('class_name', '').strip()
    places, groups, rows = set(), set(), []
    owned = Preparation.objects.filter(user=request.user, deleted_at__isnull=True).only('id','title','lecture_context').order_by('-updated_at','-pk')
    for item in owned.iterator():
        ctx = item.lecture_context or {}
        item.place = str(ctx.get('location') or '').strip()
        item.group = str(ctx.get('class_name') or '').strip()
        if item.place:
            places.add(item.place)
        if item.group:
            groups.add(item.group)
        if (place and place != item.place) or (group and group != item.group):
            continue
        try:
            start = datetime.fromisoformat(ctx.get('starts_at') or '')
            item.when = (start.astimezone(KOREA) if start.tzinfo else start).strftime('%m/%d %H:%M')
        except (TypeError, ValueError, OverflowError):
            item.when = '—'
        rows.append(item)
    return render(request, 'preparation/list.html', {
        'pending_deletions': Preparation.objects.filter(user=request.user, deleted_at__isnull=False, purged_at__isnull=True).only('id').order_by('-deleted_at'),
        'places': sorted(places), 'groups': sorted(groups), 'place': place, 'group': group,
        'preparations': Paginator(rows,100).get_page(request.GET.get('page'))})


@transaction.non_atomic_requests
@login_required
def preparation_new(request):
    from .lesson_forms import InitialLessonForm
    from .interview import choose, ApprovalError, PreparationError
    from django.db import DatabaseError
    form = InitialLessonForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST':
        if form.is_valid():
            try:
                return choose(request, form)
            except (ApprovalError, PreparationError, CredentialUnavailable) as exc:
                form.add_error(None, str(exc))
            except DatabaseError:
                form.add_error(None, '처리 결과를 수업 목록에서 확인해 주세요.')
    elif request.method != 'GET':
        return HttpResponseNotAllowed(['GET', 'POST'])
    recent_pairs = []
    history = Preparation.objects.filter(user=request.user, deleted_at__isnull=True).order_by(
        '-created_at', '-pk').values_list('lecture_context', flat=True)
    for saved in history.iterator(chunk_size=100):
        if not isinstance(saved, dict):
            continue
        pair = (saved.get('location', ''), saved.get('class_name', ''))
        if not all(isinstance(value, str) and len(value) <= 80 for value in pair):
            continue
        pair = tuple(value.strip() for value in pair)
        if any(pair) and pair not in recent_pairs:
            recent_pairs.append(pair)
            if len(recent_pairs) == 30:
                break
    return render(request, 'preparation/new.html', {
        'recent_pairs': recent_pairs,
                  'key_registered': MemberAPIKey.objects.filter(user=request.user).exists(), 'form': form})


@transaction.non_atomic_requests
@login_required
def preparation_delete(request, preparation_id):
    from django.db import DatabaseError
    from .deletion_service import delete_preparation, DeletionError, deletion_counts
    if request.method not in ('GET', 'POST'):
        return HttpResponseNotAllowed(['GET', 'POST'])
    row = get_object_or_404(Preparation, pk=preparation_id, user=request.user)
    error = None; status = 200
    if request.method == 'POST':
        if request.POST.get('confirm_delete') != 'yes':
            error = '삭제 확인란을 직접 선택해 주세요.'; status = 400
        else:
            try:
                delete_preparation(request.user, row.pk)
            except DeletionError as exc:
                error = str(exc); status = exc.status
            except DatabaseError:
                error = '삭제 상태를 확인하지 못했습니다. 이 화면에서 다시 확인해 주세요.'; status = 503
            else:
                messages.success(request, '준비 대화와 연결 자료를 삭제했습니다.')
                return redirect('member_preparations')
    row.refresh_from_db()
    return render(request, 'preparation/delete.html', {'preparation': row, 'error': error, 'counts': deletion_counts(row)}, status=status)


@login_required
def preparation_detail(request, preparation_id):
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    row = get_object_or_404(Preparation, pk=preparation_id, user=request.user, deleted_at__isnull=True)
    return render(request, 'preparation/detail.html', detail_context(row, request.user))


@login_required
def preparation_status(request, preparation_id):
    # Read-only: never resolve a provider key, dispatch inference or change a turn.
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    row = get_object_or_404(Preparation, pk=preparation_id, user=request.user, deleted_at__isnull=True)
    context = detail_context(row, request.user)
    return JsonResponse({'running': context['has_running'],
        'failed': bool(context['turns'] and context['turns'][-1].status == 'failed'),
        'html': render_to_string('preparation/turns.html', context, request=request)})


def detail_context(row, user, **extra):
    # Error rendering must not reuse a row fetched before deletion admission.
    row = get_object_or_404(Preparation,pk=row.pk,user=user,deleted_at__isnull=True)
    from .approval_service import approval_token
    from .native_sessions import resolve_turns
    from .preparation_service import PreparationError
    from copy import copy
    raw_turns = list(row.turns.all())
    try:
        turns = resolve_turns(row, raw_turns)
    except PreparationError as exc:
        extra.setdefault('error', str(exc))
        turns = [copy(t) for t in raw_turns]
        for turn in turns:
            turn.assistant_text = ''
            turn.status = 'failed'
            turn.error = str(exc)
    approvals = list(row.approvals.filter(owner=user))
    revisions = list(row.manual_revisions.filter(owner=user))
    manual_by_turn = {}
    for revision in revisions:
        manual_by_turn.setdefault(revision.source_turn_id, revision)
    by_source = {(a.source_turn_id, a.source_revision_id): a for a in approvals}
    for turn in turns:
        turn.manual_revision = manual_by_turn.get(turn.pk)
        turn.final_approval = by_source.get((turn.pk, turn.manual_revision.pk if turn.manual_revision else None))
    running = any(t.status == 'running' for t in turns)
    latest = turns[-1] if turns else None
    editable = bool(latest and not running and latest.status == 'succeeded' and latest.assistant_text.strip())
    can_approve = bool(editable and not latest.manual_revision and not latest.final_approval)
    draft = turns[-1].user_text if turns and turns[-1].status == 'failed' else ''
    selected_start = None
    try:
        if row.lecture_context.get('starts_at'):
            selected_start = datetime.fromisoformat(row.lecture_context['starts_at'])
    except (TypeError, ValueError):
        pass
    from .interview import stage, is_generation, answer_text, ANSWER_PREFIX, NEXT, latest_choices
    from deploy.native_runner import question_parts
    from . import lesson_research
    extra['research'] = lesson_research.display(row)
    extra['followup_research'] = row.lecture_context.get(lesson_research.FOLLOWUPS, [])
    step = stage(row, turns)
    if row.lecture_context.get('interview'):
        count = 0
        for item in turns:
            if is_generation(row, item, allow_legacy=count==3):
                item.display_answer = '대화 내용으로 강의안 생성하기'
                if item.status == 'succeeded':
                    break
            else:
                item.display_answer = answer_text(item.user_text, first=count==0)
                if item.status == 'succeeded':
                    count += 1
                    item.interview_summary = count==3 and not item.user_text.startswith(ANSWER_PREFIX)
                    question, choices = question_parts(item.assistant_text)
                    item.display_question = question if choices and not item.interview_summary else ''
    if step:
        extra.update(step)
        last_answer = next((item for item in reversed(turns) if item.status=='succeeded'), None)
        if last_answer and getattr(last_answer, 'interview_summary', False):
            extra['next_question'] = NEXT
        elif last_answer:
            extra['choices'] = list(enumerate(latest_choices(turns), start=1))
        editable = can_approve = False
        if turns and turns[-1].status=='failed':
            extra.setdefault('error', turns[-1].error)
            draft = ('' if is_generation(row, turns[-1], allow_legacy=count==3) else answer_text(draft, first=count==0))
    return {'preparation': row, 'turns': turns, 'request_id': uuid.uuid4(), 'draft': draft,
            'selected_start': selected_start, 'has_running': running,
            'approvals': approvals, 'latest_approval': approvals[0] if approvals else None,
            'manual_revisions': revisions, 'editable_turn_id': latest.pk if editable else None,
            'has_unapproved_changes': bool(approvals and latest and (approvals[0].source_turn_id != latest.pk or
                approvals[0].source_revision_id != (latest.manual_revision.pk if latest.manual_revision else None))),
            'approvable_turn_id': latest.pk if can_approve else None,
            'approval_token': approval_token(row, latest) if can_approve else '',
            'key_registered': MemberAPIKey.objects.filter(user=user).exists(), **extra}


@transaction.non_atomic_requests
@login_required
def preparation_approve(request, preparation_id):
    from django.db import DatabaseError
    from .approval_service import approve_latest, ApprovalError
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    row = get_object_or_404(Preparation, pk=preparation_id, user=request.user, deleted_at__isnull=True)
    try:
        approval = approve_latest(request.user, row.pk, request.POST.get('approval_token'))
    except ApprovalError as exc:
        if exc.status == 404:
            from django.http import Http404
            raise Http404 from None
        return render(request, 'preparation/detail.html', detail_context(row, request.user, error=str(exc)), status=exc.status)
    except DatabaseError:
        return render(request, 'preparation/detail.html', detail_context(row, request.user,
            error='승인 저장 상태를 확인하지 못했습니다. 확정본 목록을 먼저 확인해 주세요.'), status=503)
    return redirect('member_approved', preparation_id=row.pk, approval_id=approval.pk)


@login_required
def preparation_approved(request, preparation_id, approval_id):
    from .approval_service import material_hash
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    row = get_object_or_404(Preparation, pk=preparation_id, user=request.user, deleted_at__isnull=True)
    approval = get_object_or_404(PreparationApproval, pk=approval_id, preparation=row, owner=request.user)
    if material_hash(approval.snapshot) != approval.content_hash:
        return render(request, 'preparation/approved.html', {'preparation': row, 'integrity_error': True}, status=503)
    return render(request, 'preparation/approved.html', {'preparation': row, 'approval': approval,
        'approvals': row.approvals.filter(owner=request.user)})


@transaction.non_atomic_requests
@login_required
def preparation_send(request, preparation_id):
    from django.db import DatabaseError
    from .preparation_service import run_turn, PreparationError
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    row = get_object_or_404(Preparation, pk=preparation_id, user=request.user, deleted_at__isnull=True)
    text = request.POST.get('message', '')
    from .interview import stage, prepare, latest_choices
    from django.http import HttpResponse
    from .native_sessions import resolve_turns
    action = request.POST.get('action')
    choice = request.POST.get('choice')
    if choice is not None:
        if action or choice not in ('1','2','3','4'):
            return HttpResponse('선택지를 다시 확인해 주세요.',status=409)
        action = 'answer'
    try:
        from . import lesson_research
        research = lesson_research.display(row)
        if research and research['status']!='ready':
            if action=='research_retry':
                lesson_research.retry(request.user,row,request.POST.get('attempt'))
                return redirect('member_preparation', preparation_id=row.pk)
            return HttpResponse('자료 검색이 끝난 후 다시 열어 주세요.',status=409)
        step = {}
        if row.lecture_context.get('interview'):
            turns = resolve_turns(row, row.turns.all())
            step = stage(row, turns)
        if step or action:
            if (not step or action not in ('generate', 'answer')
                    or str(step['request_id']) != request.POST.get('request_id')
                    or any(t.status=='running' for t in turns)):
                return HttpResponse('대화 상태가 변경되었습니다. 수업 목록에서 다시 열어 주세요.',status=409)
        if step and action=='generate' and lesson_research.generation_blocked(row):
            return HttpResponse(lesson_research.FOLLOWUP_ERROR,status=409)
        if choice is not None:
            choices = latest_choices(turns)
            if int(choice)>len(choices):
                return HttpResponse('선택지를 다시 확인해 주세요.',status=409)
            text = choices[int(choice)-1]
        payload = prepare(row, step, text, action) if step else text
        run_turn(request.user, row, payload, request.POST.get('request_id'))
    except (PreparationError, CredentialUnavailable) as exc:
        return render(request, 'preparation/detail.html', detail_context(row, request.user, error=str(exc), draft=text[:6000]))
    except DatabaseError:
        return render(request, 'preparation/detail.html', detail_context(row, request.user,
                      error='저장소가 사용 중입니다. 자동 재시도하지 않았습니다. 잠시 후 확인해 주세요.', draft=text[:6000]))
    return redirect('member_preparation', preparation_id=row.pk)
