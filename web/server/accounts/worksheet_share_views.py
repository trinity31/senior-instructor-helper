"""Opt-in approval sharing. Anonymous GETs never authorize any private endpoint."""
import hashlib
import re
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpResponse, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from . import worksheet_service as service
from .models import WorksheetApproval, WorksheetImage, WorksheetShare


def management_context(request, final):
    share=WorksheetShare.objects.filter(approval=final,active=True).first()
    return {'sharing_available':True,'share_url':request.build_absolute_uri(reverse('worksheet_shared',args=[share.token])) if share else ''}


@transaction.non_atomic_requests
@login_required
def manage(request, worksheet_id, approval_id):
    from .worksheet_views import api_errors
    return api_errors(_manage)(request,worksheet_id,approval_id)


def _manage(request, worksheet_id, approval_id):
    if request.method!='POST':return HttpResponseNotAllowed(['POST'])
    action=request.POST.get('action')
    if action not in ('create','stop'):return HttpResponse('공유 요청이 잘못되었습니다.',status=400)
    with transaction.atomic():
        sheet=service.lock_sheet(worksheet_id,request.user)
        final=get_object_or_404(WorksheetApproval,pk=approval_id,worksheet=sheet)
        if action=='stop':
            WorksheetShare.objects.filter(approval=final).update(active=False)
        else:
            if service.material_hash(final.snapshot)!=final.content_hash:
                raise service.WorksheetError('확정본 무결성을 확인하지 못했습니다.',503)
            share,_=WorksheetShare.objects.get_or_create(approval=final)
            if not share.active:
                from .models import new_share_token
                share.token=new_share_token();share.active=True
                share.save(update_fields=['token','active','updated_at'])
    return redirect('worksheet_approved',worksheet_id=sheet.pk,approval_id=final.pk)


def _shared(token):
    if not re.fullmatch(r'[0-9a-f]{64}',token):
        raise Http404
    share=get_object_or_404(WorksheetShare.objects.select_related('approval__worksheet'),token=token,active=True,
                           approval__worksheet__owner__is_active=True, approval__worksheet__preparation__deleted_at__isnull=True)
    if service.material_hash(share.approval.snapshot)!=share.approval.content_hash:
        raise service.WorksheetError('공유 실습지 무결성을 확인하지 못했습니다.',503)
    return share


def public(request, token):
    if request.method!='GET':return HttpResponseNotAllowed(['GET'])
    try:share=_shared(token)
    except service.WorksheetError as exc:return HttpResponse(str(exc),status=exc.status)
    final=share.approval
    photos={str(p.pk):p.display_hash for p in WorksheetImage.objects.filter(
        worksheet=final.worksheet,owner_id=final.worksheet.owner_id).only('id','display_hash')}
    if any(photos.get(s['asset_id'])!=s['display_hash'] for s in final.snapshot['steps']):
        return HttpResponse('공유 실습지 이미지를 확인하지 못했습니다.',status=503)
    steps=service.view_steps(final.snapshot)
    for step in steps:
        step['image_url']=reverse('worksheet_shared_image',args=[token,step['asset_id']])
    return render(request,'worksheets/preview.html',{'base_template':'worksheets/shared_base.html',
        'is_shared':True,'snapshot':{'title':final.snapshot['title']},'steps':steps,'approval':final})


def image(request, token, image_id):
    if request.method!='GET':return HttpResponseNotAllowed(['GET'])
    try:share=_shared(token)
    except service.WorksheetError as exc:return HttpResponse(str(exc),status=exc.status)
    final=share.approval
    expected=next((s['display_hash'] for s in final.snapshot['steps'] if s['asset_id']==str(image_id)),None)
    if expected is None:raise Http404
    picture=get_object_or_404(WorksheetImage,pk=image_id,worksheet=final.worksheet,owner_id=final.worksheet.owner_id)
    data=bytes(picture.display_bytes)
    if picture.display_hash!=expected or hashlib.sha256(data).hexdigest()!=expected:
        return HttpResponse('공유 실습지 이미지 무결성을 확인하지 못했습니다.',status=503)
    response=HttpResponse(data,content_type='image/png')
    response['Content-Disposition']='inline; filename="screenshot.png"'
    response['X-Content-Type-Options']='nosniff'
    return response
