import re
import uuid
from datetime import datetime
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseNotAllowed, JsonResponse
from django.template.loader import render_to_string
from django.shortcuts import get_object_or_404, redirect, render
from .credentials import CredentialUnavailable, save_key
from .models import MemberAPIKey, Preparation, PreparationApproval


@login_required
def key_settings(request):
    error = None
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'delete':
            MemberAPIKey.objects.filter(user=request.user).delete()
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
    return render(request, 'preparation/list.html', {
        'preparations': Preparation.objects.filter(user=request.user).order_by('-updated_at')[:100]})


@transaction.non_atomic_requests
@login_required
def preparation_new(request):
    from .lesson_forms import InitialLessonForm, initial_lesson_message
    from .preparation_service import run_turn, PreparationError
    from django.db import DatabaseError
    form = InitialLessonForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST':
        if form.is_valid():
            if not MemberAPIKey.objects.filter(user=request.user).exists():
                form.add_error(None, '먼저 본인의 OpenAI API 키를 등록해 주세요.')
            else:
                context = form.lecture_context()
                try:
                    with transaction.atomic():
                        row, _ = Preparation.objects.get_or_create(user=request.user,
                            creation_request_id=form.cleaned_data['request_id'],
                            defaults={'lecture_context': context, 'title': context['topic'][:80]})
                        if row.lecture_context != context:
                            raise PreparationError('이미 사용된 요청입니다. 강의 준비 화면을 다시 열어 주세요.')
                    run_turn(request.user, row, initial_lesson_message(context), form.cleaned_data['request_id'])
                    return redirect('member_preparation', preparation_id=row.pk)
                except (PreparationError, CredentialUnavailable) as exc:
                    form.add_error(None, str(exc))
                except DatabaseError:
                    form.add_error(None, '요청 처리 상태를 확인하지 못했습니다. 보존된 대화 목록을 먼저 확인해 주세요.')
    elif request.method != 'GET':
        return HttpResponseNotAllowed(['GET', 'POST'])
    return render(request, 'preparation/new.html', {
                  'key_registered': MemberAPIKey.objects.filter(user=request.user).exists(), 'form': form})


@login_required
def preparation_detail(request, preparation_id):
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    row = get_object_or_404(Preparation, pk=preparation_id, user=request.user)
    return render(request, 'preparation/detail.html', detail_context(row, request.user))


@login_required
def preparation_status(request, preparation_id):
    # Read-only: never resolve a provider key, dispatch inference or change a turn.
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    row = get_object_or_404(Preparation, pk=preparation_id, user=request.user)
    context = detail_context(row, request.user)
    return JsonResponse({'running': context['has_running'],
        'failed': bool(context['turns'] and context['turns'][-1].status == 'failed'),
        'html': render_to_string('preparation/turns.html', context, request=request)})


def detail_context(row, user, **extra):
    from .approval_service import approval_token
    turns = list(row.turns.all())
    approvals = list(row.approvals.filter(owner=user))
    by_turn = {a.source_turn_id: a for a in approvals}
    for turn in turns:
        turn.final_approval = by_turn.get(turn.pk)
    running = any(t.status == 'running' for t in turns)
    latest = turns[-1] if turns else None
    can_approve = bool(latest and not running and latest.status == 'succeeded'
                       and latest.assistant_text.strip() and latest.pk not in by_turn)
    draft = turns[-1].user_text if turns and turns[-1].status == 'failed' else ''
    selected_start = None
    try:
        if row.lecture_context.get('starts_at'):
            selected_start = datetime.fromisoformat(row.lecture_context['starts_at'])
    except (TypeError, ValueError):
        pass
    return {'preparation': row, 'turns': turns, 'request_id': uuid.uuid4(), 'draft': draft,
            'selected_start': selected_start, 'has_running': running,
            'approvals': approvals, 'latest_approval': approvals[0] if approvals else None,
            'has_unapproved_changes': bool(approvals and latest and approvals[0].source_turn_id != latest.pk),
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
    row = get_object_or_404(Preparation, pk=preparation_id, user=request.user)
    try:
        approval = approve_latest(request.user, row.pk, request.POST.get('approval_token'))
    except ApprovalError as exc:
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
    row = get_object_or_404(Preparation, pk=preparation_id, user=request.user)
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
    row = get_object_or_404(Preparation, pk=preparation_id, user=request.user)
    text = request.POST.get('message', '')
    try:
        run_turn(request.user, row, text, request.POST.get('request_id'))
    except (PreparationError, CredentialUnavailable) as exc:
        return render(request, 'preparation/detail.html', detail_context(row, request.user, error=str(exc), draft=text[:6000]))
    except DatabaseError:
        return render(request, 'preparation/detail.html', detail_context(row, request.user,
                      error='저장소가 사용 중입니다. 자동 재시도하지 않았습니다. 잠시 후 확인해 주세요.', draft=text[:6000]))
    return redirect('member_preparation', preparation_id=row.pk)
