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
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'creation_request_id'], name='preparation_initial_request_once')]


class PreparationTurn(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    preparation = models.ForeignKey(Preparation, related_name='turns', on_delete=models.CASCADE)
    request_id = models.UUIDField()
    user_text = models.TextField()
    assistant_text = models.TextField(blank=True)
    status = models.CharField(max_length=12, default='running')
    error = models.CharField(max_length=240, blank=True)
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['preparation', 'request_id'], name='preparation_request_once')]
        ordering = ['created_at', 'id']


class PreparationApproval(models.Model):
    """Write-once material snapshot; later chat turns never update this record."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    preparation = models.ForeignKey(Preparation, related_name='approvals', on_delete=models.CASCADE)
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    source_turn_id = models.UUIDField(editable=False)
    version = models.PositiveIntegerField(editable=False)
    snapshot = models.JSONField(editable=False)
    content_hash = models.CharField(max_length=64, editable=False)
    approved_at = models.DateTimeField(default=timezone.now, editable=False)
    archived = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['preparation', 'version'], name='approval_version_once'),
            models.UniqueConstraint(fields=['preparation', 'source_turn_id'], name='approval_source_once'),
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


def new_share_token():
    import secrets
    return secrets.token_hex(32)


class WorksheetShare(models.Model):
    """Opt-in bearer access to exactly one immutable version; never to a draft."""
    approval = models.OneToOneField(WorksheetApproval, related_name='share', on_delete=models.CASCADE)
    token = models.CharField(max_length=64, unique=True, default=new_share_token, editable=False)
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

