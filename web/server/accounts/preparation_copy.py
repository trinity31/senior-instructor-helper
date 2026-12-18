import uuid

from django import forms
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .approval_service import ApprovalError, manual_material, material, material_hash
from .credentials import owner_write_barrier
from .lesson_forms import InitialLessonForm
from .manual_service import body_hash, latest_source
from .models import Preparation


class CopyForm(InitialLessonForm):
    request_id = topic = None
    class_name = forms.CharField(label='새 반', max_length=80)
    copy_token = forms.CharField(max_length=2048, widget=forms.HiddenInput)


def create_copy(source, context, body, request_id):
    target = Preparation.objects.create(user_id=source.user_id, creation_request_id=request_id,
        title=' · '.join(filter(None, [context.get('class_name'), context['topic']]))[:80], lecture_context=context)
    # The editor requires a completed source turn. Keep instructor text in
    # ManualRevision only, never in the transcript used for future prompts.
    anchor = target.turns.create(request_id=uuid.uuid4(), status='succeeded', finished_at=timezone.now(),
        native_phase='lesson_copy', user_text='', assistant_text='복사한 강의안')
    target.manual_revisions.create(owner_id=source.user_id, source_turn=anchor, version=1,
        body=body, body_hash=body_hash(body), source_hash=material_hash(material(target, anchor)),
        save_request_id=uuid.uuid4())
    return target


SALT = 'preparation-copy-v1'


def copy_material(source):
    approval = source.approvals.filter(owner_id=source.user_id).first()
    revision = source.manual_revisions.filter(owner_id=source.user_id).first()
    if approval:
        snapshot = approval.snapshot
        if (not isinstance(snapshot, dict) or material_hash(snapshot) != approval.content_hash
                or snapshot.get('owner_id') != str(source.user_id)
                or snapshot.get('preparation_id') != str(source.pk)
                or snapshot.get('source_turn_id') != str(approval.source_turn_id)):
            raise ApprovalError('확정본을 확인할 수 없습니다.')
        body = snapshot.get('content')
        label = f'확정본 v{approval.version}'
    elif revision:
        body = manual_material(source, latest_source(source), revision)['content']
        label = f'강사 수정본 v{revision.version}'
    else:
        raise ApprovalError('먼저 강의안을 직접 편집해 저장하거나 승인해 주세요.')
    if not isinstance(body, str) or not body.strip():
        raise ApprovalError('복사할 본문이 없습니다.')
    state = material_hash([str(source.user_id), str(source.pk), source.updated_at.isoformat(),
                           source.lecture_context, source.title, str(approval.pk) if approval else None,
                           str(revision.pk) if revision else None, body])
    return label, body, state


def check_token(token, state):
    try:
        bound = signing.loads(token, salt=SALT, max_age=86400)
    except signing.BadSignature:
        raise ApprovalError('복사 요청이 만료되었거나 잘못되었습니다.', 400) from None
    if state != bound['state']:
        raise ApprovalError('원본이 변경되었습니다. 다시 확인해 주세요.')
    return uuid.UUID(bound['request'])


@transaction.non_atomic_requests
@login_required
@require_http_methods(['GET', 'POST'])
def copy_lesson(request, preparation_id):
    with transaction.atomic():
        if request.method == 'POST':
            owner_write_barrier(request.user.pk)
        source = get_object_or_404(Preparation, pk=preparation_id, user=request.user,
                                    deleted_at__isnull=True, purged_at__isnull=True)
        try:
            label, body, state = copy_material(source)
            token = signing.dumps({'state':state,'request':str(uuid.uuid4())}, salt=SALT)
            form = CopyForm(request.POST if request.method == 'POST' else None,
                            initial={'copy_token':token})
            if form.is_valid():
                key = check_token(form.cleaned_data['copy_token'], state)
                form.cleaned_data['topic'] = source.lecture_context.get('topic') or source.title
                context = form.lecture_context()
                target = Preparation.objects.filter(user=request.user, creation_request_id=key).first()
                if target is None:
                    target = create_copy(source, context, body, key)
                elif (target.deleted_at or target.purged_at or target.lecture_context != context
                      or not target.turns.filter(native_phase='lesson_copy').exists()):
                    raise ApprovalError('이미 사용한 복사 요청입니다. 다시 열어 주세요.')
                return redirect('member_manual_edit', preparation_id=target.pk)
        except ApprovalError as exc:
            return render(request, 'preparation/copy.html', {'preparation': source, 'error': str(exc)}, status=exc.status)
    return render(request, 'preparation/copy.html', {'preparation': source, 'form': form, 'label': label},
                  status=400 if form.is_bound else 200)
