"""Authenticated screenshot worksheet endpoints; no arbitrary filesystem/media route."""
import hashlib, json
from functools import wraps
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction, DatabaseError
from django.http import HttpResponse, JsonResponse, FileResponse, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from .models import Worksheet, WorksheetImage, WorksheetApproval, Preparation
from . import worksheet_service as service


def api_errors(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        try: return fn(*args,**kwargs)
        except service.WorksheetError as exc: return JsonResponse({'error':str(exc)},status=exc.status)
        except DatabaseError: return JsonResponse({'error':'저장소가 사용 중입니다. 입력을 유지하고 잠시 후 확인해 주세요.'},status=503)
    return wrapped


def css(request):
    return FileResponse((settings.BASE_DIR/'web/static/worksheets.css').open('rb'),content_type='text/css')


def javascript(request):
    return FileResponse((settings.BASE_DIR/'web/static/worksheets.js').open('rb'),content_type='text/javascript')


@login_required
def index(request):
    # Preserve valid POSTs from an older open gallery without replaying them on GET.
    if request.method=='POST': return new(request)
    if request.method!='GET': return HttpResponseNotAllowed(['GET','POST'])
    return render(request,'worksheets/index.html',{'worksheets':Worksheet.objects.filter(owner=request.user,preparation__deleted_at__isnull=True).order_by('-updated_at')[:100]})


@login_required
def new(request):
    if request.method=='POST':
        title=request.POST.get('title','').strip() or '새 그림 실습지'
        if len(title)>80:
            return render(request,'worksheets/new.html',{'title':title,'error':'제목은 80자 이하로 입력해 주세요.'},status=400)
        sheet=Worksheet.objects.create(owner=request.user,title=title)
        return redirect('worksheet_edit',worksheet_id=sheet.pk)
    if request.method!='GET': return HttpResponseNotAllowed(['GET','POST'])
    return render(request,'worksheets/new.html')


@login_required
def from_preparation(request,preparation_id):
    if request.method!='POST': return HttpResponseNotAllowed(['POST'])
    from .credentials import owner_write_barrier
    owner_write_barrier(request.user.pk)
    prep=get_object_or_404(Preparation,pk=preparation_id,user=request.user,deleted_at__isnull=True)
    sheet,_=Worksheet.objects.get_or_create(owner=request.user,preparation=prep,defaults={'title':prep.title})
    return redirect('worksheet_edit',worksheet_id=sheet.pk)


@login_required
def edit(request,worksheet_id):
    if request.method!='GET': return HttpResponseNotAllowed(['GET'])
    sheet=get_object_or_404(Worksheet,pk=worksheet_id,owner=request.user,preparation__deleted_at__isnull=True)
    return render(request,'worksheets/edit.html',{'worksheet':sheet,'data':service.sheet_data(sheet)})


@transaction.non_atomic_requests
@login_required
@api_errors
def upload(request,worksheet_id):
    if request.method!='POST': return HttpResponseNotAllowed(['POST'])
    get_object_or_404(Worksheet,pk=worksheet_id,owner=request.user,preparation__deleted_at__isnull=True)
    image=request.FILES.get('image')
    if image is None or len(request.FILES)!=1: raise service.WorksheetError('한 요청에는 PNG/JPEG 이미지 한 장을 올려 주세요.')
    sheet=service.upload_image(request.user,worksheet_id,request.POST.get('revision'),image)
    return JsonResponse(service.sheet_data(sheet))


@transaction.non_atomic_requests
@login_required
@api_errors
def save(request,worksheet_id):
    if request.method!='POST': return HttpResponseNotAllowed(['POST'])
    get_object_or_404(Worksheet,pk=worksheet_id,owner=request.user,preparation__deleted_at__isnull=True)
    if int(request.META.get('CONTENT_LENGTH') or 0)>128*1024:
        raise service.WorksheetError(service.DRAWING_ERROR,413)
    try: payload=json.loads(request.body)
    except (ValueError,UnicodeDecodeError): raise service.WorksheetError('입력 형식이 잘못되었습니다.') from None
    sheet=service.save_sheet(request.user,worksheet_id,payload)
    return JsonResponse(service.sheet_data(sheet))


@transaction.non_atomic_requests
@login_required
@api_errors
def rewrite(request,worksheet_id):
    if request.method!='POST': return HttpResponseNotAllowed(['POST'])
    get_object_or_404(Worksheet,pk=worksheet_id,owner=request.user,preparation__deleted_at__isnull=True)
    try: payload=json.loads(request.body)
    except (ValueError,UnicodeDecodeError): raise service.WorksheetError('입력 형식이 잘못되었습니다.') from None
    return JsonResponse({'suggestion':service.rewrite_caption(request.user,worksheet_id,payload)})


@login_required
def image(request,worksheet_id,image_id):
    if request.method!='GET': return HttpResponseNotAllowed(['GET'])
    picture=get_object_or_404(WorksheetImage,pk=image_id,worksheet_id=worksheet_id,worksheet__owner=request.user,owner=request.user,worksheet__preparation__deleted_at__isnull=True)
    data=bytes(picture.display_bytes)
    if hashlib.sha256(data).hexdigest()!=picture.display_hash: return HttpResponse('이미지 무결성 확인 실패',status=503)
    response=HttpResponse(data,content_type='image/png')
    response['Content-Disposition']='inline; filename="screenshot.png"'
    response['X-Content-Type-Options']='nosniff'
    return response


@login_required
def preview(request,worksheet_id):
    if request.method!='GET': return HttpResponseNotAllowed(['GET'])
    sheet=get_object_or_404(Worksheet,pk=worksheet_id,owner=request.user,preparation__deleted_at__isnull=True)
    data=service.snapshot(sheet)
    return render(request,'worksheets/preview.html',{'worksheet':sheet,'snapshot':data,'steps':service.view_steps(data),
        'approval_token':service.review_token(sheet,data),'approvals':sheet.approvals.all()})


@transaction.non_atomic_requests
@login_required
def approve(request,worksheet_id):
    if request.method!='POST': return HttpResponseNotAllowed(['POST'])
    sheet=get_object_or_404(Worksheet,pk=worksheet_id,owner=request.user,preparation__deleted_at__isnull=True)
    try: result=service.approve(request.user,sheet.pk,request.POST.get('approval_token'))
    except service.WorksheetError as exc:
        if exc.status == 404:
            return HttpResponse('자료를 찾지 못했습니다.',status=404)
        sheet=get_object_or_404(Worksheet,pk=worksheet_id,owner=request.user,preparation__deleted_at__isnull=True)
        data=service.snapshot(sheet)
        return render(request,'worksheets/preview.html',{'worksheet':sheet,'snapshot':data,'steps':service.view_steps(data),
            'approval_token':service.review_token(sheet,data),'approvals':sheet.approvals.all(),'error':str(exc)},status=exc.status)
    except DatabaseError:
        return HttpResponse('승인 저장 상태를 확인하지 못했습니다. 확정본 목록을 먼저 확인해 주세요.',status=503)
    return redirect('worksheet_approved',worksheet_id=sheet.pk,approval_id=result.pk)


@login_required
def approved(request,worksheet_id,approval_id):
    if request.method!='GET': return HttpResponseNotAllowed(['GET'])
    sheet=get_object_or_404(Worksheet,pk=worksheet_id,owner=request.user,preparation__deleted_at__isnull=True)
    final=get_object_or_404(WorksheetApproval,pk=approval_id,worksheet=sheet)
    if service.material_hash(final.snapshot)!=final.content_hash:
        return HttpResponse('확정본 무결성 확인 실패',status=503)
    photos={str(p.pk):p.display_hash for p in sheet.images.only('id','display_hash')}
    if any(photos.get(s['asset_id'])!=s['display_hash'] for s in final.snapshot['steps']):
        return HttpResponse('확정본 이미지 보관 상태 확인 실패',status=503)
    from .worksheet_share_views import management_context
    return render(request,'worksheets/preview.html',{'worksheet':sheet,'snapshot':final.snapshot,
        'steps':service.view_steps(final.snapshot),'approval':final,'approvals':sheet.approvals.all(),
        **management_context(request,final)})
