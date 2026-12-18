"""Local explicit manual documents. Never submits an edited body to the agent."""
import hashlib
import uuid
from django.core import signing
from django.db import transaction
from django.db.models import Max
from .models import Preparation, ManualRevision
from .approval_service import ApprovalError, material, material_hash

SALT = 'senior-instructor-manual-editor-v1'
MAX_BODY = 120000
# Existing request budget is128KiB. Multipart leaves room for CSRF/signing
# fields without increasing a global body cap or truncating submitted text.
MAX_BODY_BYTES = 120000


def body_hash(body):
    return hashlib.sha256(body.encode('utf-8')).hexdigest()


def latest_source(preparation):
    if not Preparation.objects.filter(pk=preparation.pk, user_id=preparation.user_id, deleted_at__isnull=True, purged_at__isnull=True).exists():
        raise ApprovalError('자료를 찾지 못했습니다.', 404)
    from .native_sessions import resolve_turns
    from .preparation_service import PreparationError
    try:
        turns = resolve_turns(preparation, preparation.turns.all())
    except PreparationError:
        raise ApprovalError('대화 기록을 확인하지 못했습니다.') from None
    from .interview import stage
    if stage(preparation, turns):
        raise ApprovalError('대화 내용으로 강의안을 생성한 뒤 편집해 주세요.')
    if not turns or any(t.status == 'running' for t in turns) or turns[-1].status != 'succeeded' or not turns[-1].assistant_text.strip():
        raise ApprovalError('최신 답변이 완료된 후 직접 편집해 주세요.')
    return turns[-1]


def editor_context(preparation):
    source = latest_source(preparation)
    revision = preparation.manual_revisions.filter(source_turn=source).first()
    if revision:
        from .approval_service import manual_material
        manual_material(preparation, source, revision)
    token = signing.dumps({'owner': str(preparation.user_id), 'preparation': str(preparation.pk),
        'turn': str(source.pk), 'source_hash': material_hash(material(preparation, source)),
        'base': str(revision.pk) if revision else None, 'request': str(uuid.uuid4())}, salt=SALT)
    return {'preparation': preparation, 'body': revision.body if revision else source.assistant_text,
        'editor_token': token, 'max_body': MAX_BODY}


def save_revision(user, preparation_id, token, body):
    try:
        if not isinstance(token, str) or len(token) > 4096:
            raise ValueError()
        bound = signing.loads(token, salt=SALT, max_age=86400)
        if bound['owner'] != str(user.pk) or bound['preparation'] != str(preparation_id):
            raise ValueError()
        request_id = uuid.UUID(bound['request'])
        turn_id = uuid.UUID(bound['turn'])
    except (signing.BadSignature, ValueError, KeyError, TypeError):
        raise ApprovalError('편집 확인 정보가 만료되었거나 잘못되었습니다. 내용을 복사한 뒤 다시 열어 주세요.', 400) from None
    try:
        valid = isinstance(body, str) and bool(body.strip()) and len(body) <= MAX_BODY and len(body.encode('utf-8')) <= MAX_BODY_BYTES
    except UnicodeError:
        valid = False
    if not valid:
        raise ApprovalError('강의안 내용을 입력해 주세요. 최대 UTF-8 120,000바이트까지 저장할 수 있습니다.', 400)
    with transaction.atomic():
        from .credentials import owner_write_barrier
        owner_write_barrier(user.pk)
        prep = Preparation.objects.filter(pk=preparation_id, user=user, deleted_at__isnull=True, purged_at__isnull=True).first()
        if not prep:
            raise ApprovalError('자료를 찾지 못했습니다.', 404)
        previous = prep.manual_revisions.filter(save_request_id=request_id).first()
        if previous:
            if previous.body != body or previous.source_turn_id != turn_id or previous.source_hash != bound['source_hash']:
                raise ApprovalError('같은 저장 요청으로 다른 내용을 저장할 수 없습니다. 내용을 복사한 뒤 새 편집 화면을 열어 주세요.')
            return previous
        source = latest_source(prep)
        if source.pk != turn_id or material_hash(material(prep, source)) != bound['source_hash']:
            raise ApprovalError('더 최신 답변이 있거나 AI 원본이 변경되었습니다. 입력 내용을 복사한 뒤 최신 화면을 열어 주세요.')
        current = prep.manual_revisions.filter(source_turn_id=turn_id).first()
        if (str(current.pk) if current else None) != bound['base']:
            raise ApprovalError('다른 탭에서 새 수정본을 저장했습니다. 입력 내용은 아래에 보존했습니다. 복사한 뒤 최신 수정본과 비교해 주세요.')
        # HTML textarea form transport uses CRLF even when the displayed source
        # uses LF. Ignore only that transport difference for unchanged-save detection;
        # a genuinely edited document is retained exactly as submitted.
        if body.replace('\r\n', '\n') == (current.body if current else source.assistant_text).replace('\r\n', '\n'):
            return current
        return ManualRevision.objects.create(preparation=prep, source_turn_id=turn_id, owner=user,
            version=(prep.manual_revisions.aggregate(v=Max('version'))['v'] or 0)+1,
            body=body, body_hash=body_hash(body), source_hash=bound['source_hash'], save_request_id=request_id)
