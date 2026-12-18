from django.contrib.auth.decorators import login_required
from django.db import transaction, DatabaseError
from django.http import HttpResponseNotAllowed, Http404
from django.shortcuts import get_object_or_404, render, redirect
from .models import Preparation, ManualRevision
from .approval_service import ApprovalError
from .manual_service import editor_context, save_revision, body_hash


@transaction.non_atomic_requests
@login_required
def edit(request, preparation_id):
    if request.method not in ('GET', 'POST'):
        return HttpResponseNotAllowed(['GET', 'POST'])
    prep = get_object_or_404(Preparation, pk=preparation_id, user=request.user, deleted_at__isnull=True, purged_at__isnull=True)
    if request.method == 'POST':
        try:
            revision = save_revision(request.user, prep.pk, request.POST.get('editor_token'), request.POST.get('body', ''))
        except (ApprovalError, DatabaseError) as exc:
            if isinstance(exc, ApprovalError) and exc.status == 404:
                raise Http404 from None
            # Retain the exact submitted draft and its retry identity, never silently rebase.
            get_object_or_404(Preparation, pk=prep.pk, user=request.user, deleted_at__isnull=True)
            return render(request, 'preparation/edit.html', {'preparation': prep,
                'body': request.POST.get('body', ''), 'editor_token': request.POST.get('editor_token', ''),
                'error': str(exc) if isinstance(exc, ApprovalError) else '저장 상태를 확인하지 못했습니다. 내용을 보존하고 다시 확인해 주세요.'},
                status=exc.status if isinstance(exc, ApprovalError) else 503)
        if revision is None:
            return redirect('member_preparation', preparation_id=prep.pk)
        return redirect('member_manual_preview', preparation_id=prep.pk, revision_id=revision.pk)
    try:
        context = editor_context(prep)
    except ApprovalError as exc:
        return render(request, 'preparation/edit.html', {'preparation': prep, 'error': str(exc), 'unavailable': True}, status=exc.status)
    return render(request, 'preparation/edit.html', context)


@login_required
def preview(request, preparation_id, revision_id):
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    prep = get_object_or_404(Preparation, pk=preparation_id, user=request.user, deleted_at__isnull=True, purged_at__isnull=True)
    revision = get_object_or_404(ManualRevision, pk=revision_id, preparation=prep, owner=request.user)
    if body_hash(revision.body) != revision.body_hash:
        return render(request, 'preparation/manual_preview.html', {'preparation': prep, 'integrity_error': True}, status=503)
    from .approval_service import approval_token
    from .manual_service import latest_source
    approved = prep.approvals.filter(source_revision=revision, owner=request.user).first()
    token = ''
    if not approved and prep.manual_revisions.filter(source_turn_id=revision.source_turn_id).first().pk == revision.pk:
        try:
            source = latest_source(prep)
            if source.pk == revision.source_turn_id:
                token = approval_token(prep, source, revision)
        except ApprovalError:
            pass
    return render(request, 'preparation/manual_preview.html', {'preparation': prep, 'revision': revision,
        'approval_token': token, 'approval': approved})
