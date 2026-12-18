"""Private screenshot worksheets: validated images, CAS edits, immutable approvals."""
from contextlib import ExitStack
import hashlib, io, json, math, os, threading, uuid, warnings
from pathlib import Path
from PIL import Image, ImageOps, UnidentifiedImageError
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.db.models import Sum, Max, F
from django.urls import reverse
from django.utils import timezone
from .models import Worksheet, WorksheetImage, WorksheetApproval
from .approval_service import material_hash

MAX_FILE = 8*1024*1024
MAX_ACCOUNT = 120*1024*1024
MAX_STEPS = 30
Image.MAX_IMAGE_PIXELS = 12_000_000
DECODE_SLOTS = threading.BoundedSemaphore(2)
SALT = 'senior-image-worksheet-approval-v1'


class WorksheetError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message); self.status=status


def check_revision(sheet, value):
    if str(value) != str(sheet.revision):
        raise WorksheetError('다른 화면에서 자료가 변경됐습니다. 현재 입력을 복사한 뒤 새로 열어 주세요.',409)


def lock_sheet(sheet_id, user):
    from .credentials import owner_write_barrier
    owner_write_barrier(user.pk)
    if Worksheet.objects.filter(pk=sheet_id,owner=user,preparation__deleted_at__isnull=True).update(updated_at=F('updated_at')) != 1:
        raise WorksheetError('본인의 실습지를 찾지 못했습니다.',404)
    return Worksheet.objects.get(pk=sheet_id,owner=user)


def decode_image(upload):
    raw=upload.read(MAX_FILE+1)
    if not raw or len(raw)>MAX_FILE:
        raise WorksheetError('이미지는 한 장당 8MB 이하로 올려 주세요.',413)
    if not DECODE_SLOTS.acquire(blocking=False):
        raise WorksheetError('이미지를 처리 중입니다. 잠시 후 다시 올려 주세요.',429)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                if source.format not in {'PNG','JPEG'} or getattr(source,'n_frames',1)!=1:
                    raise WorksheetError('정지 화면 PNG 또는 JPEG 이미지만 올려 주세요.')
                if source.width*source.height>12_000_000 or min(source.size)<32:
                    raise WorksheetError('이미지 해상도를 줄이거나 올바른 화면 캡처를 올려 주세요.')
                source.load()
                display=ImageOps.exif_transpose(source).convert('RGB')
                out=io.BytesIO(); display.save(out,format='PNG')
                rendered=out.getvalue()
                if len(rendered)>16*1024*1024:
                    raise WorksheetError('이미지를 조금 작게 저장한 뒤 올려 주세요.',413)
                return raw,rendered,display.width,display.height
    except (UnidentifiedImageError,OSError,ValueError,Image.DecompressionBombError,Image.DecompressionBombWarning):
        raise WorksheetError('이미지를 읽지 못했습니다. 정상적인 PNG/JPEG 화면 캡처를 올려 주세요.') from None
    finally:
        DECODE_SLOTS.release()


def upload_image(user,sheet_id,revision,upload):
    raw,display,width,height=decode_image(upload)
    digest=hashlib.sha256(raw).hexdigest()
    with transaction.atomic():
        sheet=lock_sheet(sheet_id,user); check_revision(sheet,revision)
        if len(sheet.steps)>=MAX_STEPS:
            raise WorksheetError(f'한 실습지는 최대 {MAX_STEPS}단계입니다.')
        image=sheet.images.filter(original_hash=digest,owner=user).first()
        if not image:
            if sheet.images.count()>=50:
                raise WorksheetError('이 실습지의 원본 보관 한도에 도달했습니다. 새 실습지를 만들어 주세요.')
            total=WorksheetImage.objects.filter(owner=user).aggregate(n=Sum('byte_size'))['n'] or 0
            if total+len(raw)+len(display)>MAX_ACCOUNT:
                raise WorksheetError('계정의 이미지 보관 한도에 도달했습니다.',413)
            image=WorksheetImage.objects.create(worksheet=sheet,owner=user,original_bytes=raw,display_bytes=display,
                original_hash=digest,display_hash=hashlib.sha256(display).hexdigest(),width=width,height=height,
                byte_size=len(raw)+len(display))
        sheet.steps=[*sheet.steps,{'id':str(uuid.uuid4()),'asset_id':str(image.pk),'heading':'','caption':'','marker':None}]
        sheet.revision+=1; sheet.save(update_fields=['steps','revision','updated_at'])
    return sheet


def text(value,limit):
    if not isinstance(value,str) or len(value)>limit:
        raise WorksheetError('입력 문장이 너무 길거나 형식이 잘못되었습니다.')
    return value.strip()


def marker(value):
    if value is None: return None
    if not isinstance(value,dict) or set(value)!={'x','y','r'}:
        raise WorksheetError('표시 위치 형식이 잘못되었습니다.')
    for key in ('x','y','r'):
        n=value[key]
        if isinstance(n,bool) or not isinstance(n,(int,float)) or not math.isfinite(n):
            raise WorksheetError('표시 위치는 정상적인 숫자여야 합니다.')
    if not (0<=value['x']<=1 and 0<=value['y']<=1 and .02<=value['r']<=.2):
        raise WorksheetError('표시 위치 또는 크기가 이미지 범위를 벗어났습니다.')
    return {key:float(value[key]) for key in ('x','y','r')}


MAX_DRAWINGS = 24
MAX_PEN_POINTS = 128
MAX_DRAWING_BYTES = 48 * 1024
DRAWING_ERROR = '그림이 너무 많거나 형식이 잘못되었습니다. 그림을 줄여 다시 시도해 주세요. 현재 입력은 유지됩니다.'


def drawings(value):
    """Only bounded numeric primitives; never accept SVG, paths, styles or URLs."""
    def number(n):
        if type(n) not in (int, float) or not 0 <= n <= 1 or not math.isfinite(n):
            raise WorksheetError(DRAWING_ERROR)
        return round(float(n), 5)
    if type(value) is not list or len(value) > MAX_DRAWINGS:
        raise WorksheetError(DRAWING_ERROR)
    result = []
    for shape in value:
        if type(shape) is not dict:
            raise WorksheetError(DRAWING_ERROR)
        if shape.get('kind') == 'ellipse' and set(shape) == {'kind','x','y','rx','ry'}:
            row = {'kind':'ellipse', **{k:number(shape[k]) for k in ('x','y','rx','ry')}}
            # Compare exact five-decimal units, not binary-float edge subtraction.
            x, y, rx, ry = (round(row[k] * 100000) for k in ('x','y','rx','ry'))
            if not (100 <= rx <= 100000 and 100 <= ry <= 100000 and
                    rx <= x <= 100000-rx and ry <= y <= 100000-ry):
                raise WorksheetError(DRAWING_ERROR)
        elif shape.get('kind') == 'pen' and set(shape) == {'kind','points'}:
            points = shape['points']
            if type(points) is not list or not 2 <= len(points) <= MAX_PEN_POINTS:
                raise WorksheetError(DRAWING_ERROR)
            clean = []
            for point in points:
                if type(point) is not list or len(point) != 2:
                    raise WorksheetError(DRAWING_ERROR)
                clean.append([number(n) for n in point])
            row = {'kind':'pen','points':clean}
        else:
            raise WorksheetError(DRAWING_ERROR)
        result.append(row)
    return result


def save_sheet(user,sheet_id,payload):
    if not isinstance(payload,dict) or not isinstance(payload.get('steps'),list) or len(payload['steps'])>MAX_STEPS:
        raise WorksheetError('실습지 입력 형식이 잘못되었습니다.')
    with transaction.atomic():
        sheet=lock_sheet(sheet_id,user); check_revision(sheet,payload.get('revision'))
        title=text(payload.get('title'),80)
        if not title: raise WorksheetError('실습지 제목을 입력해 주세요.')
        old={s['id']:s for s in sheet.steps}; seen=set(); steps=[]
        for item in payload['steps']:
            if not isinstance(item,dict) or not isinstance(item.get('id'),str) or item['id'] not in old or item['id'] in seen:
                raise WorksheetError('단계가 중복되거나 다른 실습지의 단계입니다.')
            if 'asset_id' in item and item['asset_id'] != old[item['id']]['asset_id']:
                raise WorksheetError('다른 실습지의 이미지는 사용할 수 없습니다.')
            seen.add(item['id'])
            steps.append({'id':item['id'],'asset_id':old[item['id']]['asset_id'],
                'heading':text(item.get('heading',''),120),'caption':text(item.get('caption',''),300),
                'marker':marker(item.get('marker'))})
            if 'drawings' in item or 'drawings' in old[item['id']]:
                steps[-1]['drawings']=drawings(item.get('drawings',old[item['id']].get('drawings')))
        if len(json.dumps([s.get('drawings',[]) for s in steps],ensure_ascii=False,separators=(',',':')).encode('utf-8')) > MAX_DRAWING_BYTES:
            raise WorksheetError(DRAWING_ERROR,413)
        sheet.title=title; sheet.steps=steps; sheet.revision+=1
        sheet.save(update_fields=['title','steps','revision','updated_at'])
    return sheet


def snapshot(sheet):
    photos={str(p.pk):p for p in sheet.images.filter(owner_id=sheet.owner_id).defer('original_bytes','display_bytes')}
    steps=[]
    for s in sheet.steps:
        p=photos.get(s['asset_id'])
        if not p: raise WorksheetError('실습지 이미지의 보관 상태를 확인하지 못했습니다.',503)
        steps.append({**s,'original_hash':p.original_hash,'display_hash':p.display_hash,'width':p.width,'height':p.height})
    return {'schema':'screenshot-worksheet-v1','worksheet_id':str(sheet.pk),'owner_id':str(sheet.owner_id),
            'revision':sheet.revision,'title':sheet.title,'steps':steps}


def view_steps(data):
    result=[]
    for index,step in enumerate(data['steps'],1):
        row={**step,'number':index,'image_url':reverse('worksheet_image',args=[data['worksheet_id'],step['asset_id']])}
        row['drawings']=drawings(step.get('drawings',[]))
        row['drawing_primitives']=[]
        for shape in row['drawings']:
            if shape['kind']=='ellipse':
                row['drawing_primitives'].append({'kind':'ellipse','cx':shape['x']*step['width'],
                    'cy':shape['y']*step['height'],'rx':shape['rx']*step['width'],'ry':shape['ry']*step['height']})
            else:
                # Construct point strings exclusively from validated numbers.
                row['drawing_primitives'].append({'kind':'pen','points':' '.join(
                    f"{x*step['width']:.5f},{y*step['height']:.5f}" for x,y in shape['points'])})
        m=step['marker']
        if m: row.update(cx=m['x']*step['width'],cy=m['y']*step['height'],radius=m['r']*step['width'])
        result.append(row)
    return result


def sheet_data(sheet):
    data=snapshot(sheet); data['steps']=view_steps(data)
    return data


def ready(data):
    return bool(data['steps']) and all(s['heading'] for s in data['steps'])


def review_token(sheet,data):
    if not ready(data): return ''
    return signing.dumps({'owner':str(sheet.owner_id),'worksheet':str(sheet.pk),'revision':sheet.revision,
                          'hash':material_hash(data)},salt=SALT)


def approve(user,sheet_id,token):
    try:
        if not isinstance(token,str) or len(token)>4096: raise ValueError()
        bound=signing.loads(token,salt=SALT,max_age=86400)
        if bound['owner']!=str(user.pk) or bound['worksheet']!=str(sheet_id): raise ValueError()
    except (signing.BadSignature,KeyError,ValueError,TypeError):
        raise WorksheetError('승인 정보가 만료되었거나 잘못되었습니다. 미리보기를 다시 확인해 주세요.') from None
    with transaction.atomic():
        sheet=lock_sheet(sheet_id,user)
        result=sheet.approvals.filter(source_revision=bound['revision']).first()
        if result:
            if result.content_hash!=bound['hash']: raise WorksheetError('승인 내용이 다릅니다.',409)
        else:
            check_revision(sheet,bound['revision']); data=snapshot(sheet)
            if not ready(data) or material_hash(data)!=bound['hash']:
                raise WorksheetError('자료가 변경됐거나 설명이 비어 있습니다. 다시 검토해 주세요.',409)
            version=(sheet.approvals.aggregate(n=Max('version'))['n'] or 0)+1
            result=WorksheetApproval.objects.create(worksheet=sheet,version=version,source_revision=sheet.revision,
                        snapshot=data,content_hash=material_hash(data))
    try: archive(result)
    except OSError: WorksheetApproval.objects.filter(pk=result.pk).update(archived=False)
    try: result.refresh_from_db()
    except WorksheetApproval.DoesNotExist:
        raise WorksheetError('자료를 찾지 못했습니다.',404) from None
    return result


def _publish(root,parts,name,data):
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    with ExitStack() as stack:
        fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW); stack.callback(os.close,fd)
        for part in parts:
            try: os.mkdir(part,mode=0o700,dir_fd=fd)
            except FileExistsError: pass
            fd=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd); stack.callback(os.close,fd)
        temporary='.'+uuid.uuid4().hex+'.tmp'
        out=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
        try:
            with os.fdopen(out,'wb') as stream: stream.write(data); stream.flush(); os.fsync(stream.fileno())
            try: os.link(temporary,name,src_dir_fd=fd,dst_dir_fd=fd,follow_symlinks=False)
            except FileExistsError: pass
            check=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
            with os.fdopen(check,'rb') as stream:
                if stream.read(len(data)+1)!=data: raise OSError('Snapshot copy mismatch')
            os.fsync(fd)
        finally: os.unlink(temporary,dir_fd=fd)


def archive(approval):
    from .credentials import owner_write_barrier
    # Read only the immutable owner binding before opening the write section.
    # A missing record or a tombstone is rechecked after the first write.
    owner_id = WorksheetApproval.objects.filter(pk=approval.pk).values_list('worksheet__owner_id',flat=True).first()
    if owner_id is None:
        raise OSError('Archive unavailable')
    with transaction.atomic():
        owner_write_barrier(owner_id)
        row = WorksheetApproval.objects.filter(pk=approval.pk, worksheet__preparation__deleted_at__isnull=True).select_related('worksheet').first()
        if row is None:
            raise OSError('Archive unavailable')
        _archive(row)


def _archive(approval):
    if material_hash(approval.snapshot)!=approval.content_hash: raise OSError('Snapshot mismatch')
    root=Path(getattr(settings,'SENIOR_DATA_ROOT',settings.BASE_DIR/'data'))
    prefix=['users',str(approval.worksheet.owner_id),'worksheets',str(approval.worksheet_id)]
    for step in approval.snapshot['steps']:
        p=WorksheetImage.objects.get(pk=step['asset_id'],worksheet_id=approval.worksheet_id,owner_id=approval.worksheet.owner_id)
        if hashlib.sha256(bytes(p.display_bytes)).hexdigest()!=step['display_hash'] or hashlib.sha256(bytes(p.original_bytes)).hexdigest()!=step['original_hash']:
            raise OSError('Image mismatch')
        _publish(root,prefix+['assets'],str(p.pk)+'.png',bytes(p.display_bytes))
        _publish(root,prefix+['assets'],str(p.pk)+'.original',bytes(p.original_bytes))
    body=json.dumps({'status':'approved','version':approval.version,'approved_at':approval.approved_at.isoformat(),
          'content_hash':approval.content_hash,'snapshot':approval.snapshot},ensure_ascii=False,sort_keys=True,indent=2).encode()
    _publish(root,prefix+['approved'],str(approval.pk)+'.json',body)
    WorksheetApproval.objects.filter(pk=approval.pk).update(archived=True)


def rewrite_caption(user,sheet_id,payload):
    from deploy import native_history
    root = getattr(settings, 'SENIOR_DATA_ROOT', settings.BASE_DIR/'data')
    try:
        with native_history.execution_lock(root, str(user.pk)):
            return _rewrite_caption(user,sheet_id,payload)
    except native_history.HistoryUnavailable:
        raise WorksheetError('다른 AI 작업이 진행 중이거나 저장소를 사용할 수 없습니다. 잠시 후 확인해 주세요.',409) from None


def _rewrite_caption(user,sheet_id,payload):
    import re
    from datetime import timedelta
    from .models import WorksheetTextRequest, MemberAPIKey
    from .credentials import resolve_key, CredentialUnavailable
    from deploy import native_runner
    try:
        request_id=uuid.UUID(payload.get('request_id',''))
        source=text(payload.get('text'),300)
    except (ValueError,TypeError,AttributeError): raise WorksheetError('문장 요청 형식이 잘못되었습니다.') from None
    if not source or re.search(r'sk-[A-Za-z0-9_-]{16,}',source):
        raise WorksheetError('다듬을 문장을 입력하고 API 키는 넣지 마세요.')
    try: key,key_revision=resolve_key(user)
    except CredentialUnavailable: raise WorksheetError('AI 문장 다듬기는 본인의 API 키 등록이 필요합니다.') from None
    with transaction.atomic():
        sheet=lock_sheet(sheet_id,user)
        old=WorksheetTextRequest.objects.filter(worksheet=sheet,request_id=request_id).first()
        if old:
            if old.source_text!=source: raise WorksheetError('이미 사용한 요청 식별자입니다.',409)
            if old.status=='succeeded': return old.suggestion
            raise WorksheetError('이 요청은 처리 중이거나 실패했습니다. 자동 재시도하지 않습니다.',409)
        now=timezone.now()
        WorksheetTextRequest.objects.filter(worksheet__owner=user,status='running',created_at__lt=now-timedelta(minutes=3)).update(status='failed')
        if WorksheetTextRequest.objects.filter(worksheet__owner=user,status='running').exists():
            raise WorksheetError('이전 문장을 다듬고 있습니다. 잠시 기다려 주세요.',429)
        if WorksheetTextRequest.objects.filter(worksheet__owner=user,created_at__gt=now-timedelta(minutes=5)).count()>=10:
            raise WorksheetError('문장 다듬기 요청이 많습니다. 잠시 후 시도해 주세요.',429)
        job=WorksheetTextRequest.objects.create(worksheet=sheet,request_id=request_id,source_text=source)
    try:
        result=native_runner.generate(key,[{'role':'user','content':source}],request_id=str(job.pk),_purpose='worksheet-caption')
        suggestion=result['text'].strip()
        if not suggestion or len(suggestion)>300: raise WorksheetError('짧은 문장 제안을 받지 못했습니다.',502)
        with transaction.atomic():
            lock_sheet(sheet_id,user)
            WorksheetTextRequest.objects.filter(pk=job.pk).update(status=F('status'))
            if not MemberAPIKey.objects.filter(user=user,revision=key_revision).exists():
                raise WorksheetError('실행 중 API 키가 변경·삭제되어 제안을 표시하지 않습니다.',409)
            job.suggestion=suggestion;job.status='succeeded';job.save(update_fields=['suggestion','status'])
        return suggestion
    except Exception:
        WorksheetTextRequest.objects.filter(pk=job.pk).update(status='failed')
        raise WorksheetError('AI 제안을 완료하지 못했습니다. 입력은 유지했으며 자동 재시도하지 않습니다.',502) from None
