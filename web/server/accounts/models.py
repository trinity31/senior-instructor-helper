import uuid
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.db.models.functions import Lower
from django.core.exceptions import ValidationError
from django.utils import timezone

class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Email required")
        user = self.model(email=self.normalize_email(email).lower(), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.update(is_staff=True, is_superuser=True)
        return self.create_user(email, password, **extra_fields)

class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    username = None
    email = models.EmailField(unique=True)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = UserManager()

    class Meta:
        constraints = [models.UniqueConstraint(Lower("email"), name="accounts_email_ci_unique")]

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)


class MemberAPIKey(models.Model):
    user = models.OneToOneField(User, primary_key=True, on_delete=models.CASCADE)
    encrypted_key = models.BinaryField()
    revision = models.UUIDField(default=uuid.uuid4)
    updated_at = models.DateTimeField(auto_now=True)


class Preparation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    title = models.CharField(max_length=80, default='다음 강의 준비')
    lecture_context = models.JSONField(default=dict, blank=True)
    creation_request_id = models.UUIDField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True, editable=False)
    purged_at = models.DateTimeField(null=True, blank=True, editable=False)
    # Existing rows and direct/legacy creation paths stay on their original backend.
    history_backend = models.CharField(max_length=16, default='legacy', choices=[('legacy', 'Legacy'), ('hermes', 'Hermes')])
    hermes_session_id = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'creation_request_id'], name='preparation_initial_request_once'),
            models.CheckConstraint(condition=(
                models.Q(history_backend='legacy', hermes_session_id__isnull=True) |
                models.Q(history_backend='hermes', hermes_session_id__isnull=False)
            ), name='preparation_history_binding'),
        ]


class PreparationTurn(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    preparation = models.ForeignKey(Preparation, related_name='turns', on_delete=models.CASCADE)
    request_id = models.UUIDField()
    user_text = models.TextField()
    assistant_text = models.TextField(blank=True)
    # Native-backed rows are an execution ledger, not a second transcript.
    input_hash = models.CharField(max_length=64, blank=True, default='')
    key_revision = models.UUIDField(null=True, blank=True)
    native_phase = models.CharField(max_length=16, blank=True, default='')
    native_user_message_id = models.PositiveBigIntegerField(null=True, blank=True)
    native_assistant_message_id = models.PositiveBigIntegerField(null=True, blank=True)
    response_hash = models.CharField(max_length=64, blank=True, default='')
    status = models.CharField(max_length=12, default='running')
    error = models.CharField(max_length=240, blank=True)
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True)

    def save(self, *args, **kwargs):
        if self.native_phase == 'committed' and (self.user_text or self.assistant_text):
            raise ValidationError('Hermes 대화 본문을 앱 DB에 중복 저장할 수 없습니다.')
        return super().save(*args, **kwargs)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['preparation', 'request_id'], name='preparation_request_once')]
        ordering = ['created_at', 'id']


class ManualRevision(models.Model):
    """App-owned instructor document, never a conversation transcript."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    preparation = models.ForeignKey(Preparation, related_name='manual_revisions', on_delete=models.CASCADE)
    source_turn = models.ForeignKey(PreparationTurn, on_delete=models.CASCADE)
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    version = models.PositiveIntegerField(editable=False)
    body = models.TextField(editable=False)
    body_hash = models.CharField(max_length=64, editable=False)
    source_hash = models.CharField(max_length=64, editable=False)
    save_request_id = models.UUIDField(editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-version']
        constraints = [
            models.UniqueConstraint(fields=['preparation', 'version'], name='manual_version_once'),
            models.UniqueConstraint(fields=['preparation', 'save_request_id'], name='manual_request_once'),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('강사 수정본은 덮어쓸 수 없습니다. 새 수정본을 저장해 주세요.')
        return super().save(*args, **kwargs)


class PreparationApproval(models.Model):
    """Write-once material snapshot; later chat turns never update this record."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    preparation = models.ForeignKey(Preparation, related_name='approvals', on_delete=models.CASCADE)
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    source_turn_id = models.UUIDField(editable=False)
    source_revision = models.ForeignKey(ManualRevision, null=True, blank=True, on_delete=models.CASCADE, editable=False)
    version = models.PositiveIntegerField(editable=False)
    snapshot = models.JSONField(editable=False)
    content_hash = models.CharField(max_length=64, editable=False)
    approved_at = models.DateTimeField(default=timezone.now, editable=False)
    archived = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['preparation', 'version'], name='approval_version_once'),
            models.UniqueConstraint(fields=['preparation', 'source_turn_id'], condition=models.Q(source_revision__isnull=True), name='approval_original_source_once'),
            models.UniqueConstraint(fields=['source_revision'], condition=models.Q(source_revision__isnull=False), name='approval_manual_source_once'),
        ]
        ordering = ['-version']

    def save(self, *args, **kwargs):
        if not self._state.adding and set(kwargs.get('update_fields') or ()) != {'archived'}:
            raise ValidationError('확정본은 덮어쓸 수 없습니다. 새 초안을 승인해 주세요.')
        return super().save(*args, **kwargs)


class Worksheet(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    preparation = models.OneToOneField(Preparation, null=True, blank=True, on_delete=models.CASCADE)
    title = models.CharField(max_length=80, default='새 그림 실습지')
    steps = models.JSONField(default=list)
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class WorksheetImage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    worksheet = models.ForeignKey(Worksheet, related_name='images', on_delete=models.CASCADE)
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    original_bytes = models.BinaryField()
    display_bytes = models.BinaryField()
    original_hash = models.CharField(max_length=64)
    display_hash = models.CharField(max_length=64)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    byte_size = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['worksheet','original_hash'], name='worksheet_image_once')]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('원본 이미지는 변경할 수 없습니다.')
        return super().save(*args, **kwargs)


class WorksheetApproval(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    worksheet = models.ForeignKey(Worksheet, related_name='approvals', on_delete=models.CASCADE)
    version = models.PositiveIntegerField()
    source_revision = models.PositiveIntegerField()
    snapshot = models.JSONField()
    content_hash = models.CharField(max_length=64)
    approved_at = models.DateTimeField(default=timezone.now)
    archived = models.BooleanField(default=False)

    class Meta:
        ordering = ['-version']
        constraints = [models.UniqueConstraint(fields=['worksheet','version'], name='worksheet_approval_version_once'),
                       models.UniqueConstraint(fields=['worksheet','source_revision'], name='worksheet_approval_revision_once')]

    def save(self, *args, **kwargs):
        if not self._state.adding and set(kwargs.get('update_fields') or ()) != {'archived'}:
            raise ValidationError('실습지 확정본은 덮어쓸 수 없습니다.')
        return super().save(*args, **kwargs)


class WorksheetTextRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    worksheet = models.ForeignKey(Worksheet, on_delete=models.CASCADE)
    request_id = models.UUIDField()
    source_text = models.CharField(max_length=300)
    suggestion = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=12, default='running')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['worksheet','request_id'],name='worksheet_text_request_once')]


class ReflectionGeneration(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    preparation = models.OneToOneField(Preparation, null=True, on_delete=models.CASCADE)
    worksheet = models.OneToOneField(Worksheet, null=True, on_delete=models.CASCADE)
    generation = models.UUIDField(default=uuid.uuid4, editable=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=(
            models.Q(preparation__isnull=False, worksheet__isnull=True) |
            models.Q(preparation__isnull=True, worksheet__isnull=False)), name='reflection_generation_one_parent')]


class Reflection(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    preparation = models.ForeignKey(Preparation, null=True, on_delete=models.CASCADE)
    worksheet = models.ForeignKey(Worksheet, null=True, on_delete=models.CASCADE)
    day = models.DateField()
    location = models.CharField(max_length=80, blank=True)
    class_name = models.CharField(max_length=80, blank=True)
    lesson = models.TextField(blank=True)
    picture_notes = models.JSONField(default=dict, blank=True)
    revision = models.PositiveIntegerField(default=1)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=(
            models.Q(preparation__isnull=False, worksheet__isnull=True) |
            models.Q(preparation__isnull=True, worksheet__isnull=False)), name='reflection_one_parent'),
            models.UniqueConstraint(fields=['preparation'], name='one_lesson_reflection'),
            models.UniqueConstraint(fields=['worksheet'], name='one_sheet_reflection')]


def new_share_token():
    import secrets
    return secrets.token_hex(32)


class WorksheetShare(models.Model):
    """Opt-in bearer access to exactly one immutable version; never to a draft."""
    approval = models.OneToOneField(WorksheetApproval, related_name='share', on_delete=models.CASCADE)
    token = models.CharField(max_length=64, unique=True, default=new_share_token, editable=False)
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

