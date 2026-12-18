"""Backend-only, owner/revision-bound OpenAI credentials. Never return key metadata."""
import os
from pathlib import Path
import stat
import uuid
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.db import connection, transaction
from django.db.models import F
from .models import MemberAPIKey, User


class CredentialUnavailable(Exception):
    pass


def master_key():
    path = Path(getattr(settings, 'SENIOR_MASTER_KEY_PATH', settings.BASE_DIR / 'data/private/agent-master.key'))
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise CredentialUnavailable('암호화 키 설정을 확인해 주세요.')
        value = os.read(fd, 33)
        if len(value) != 32:
            raise CredentialUnavailable('암호화 키 설정을 확인해 주세요.')
        return value
    finally:
        os.close(fd)


def aad(user_id, revision):
    return ('senior-openai-v1:' + str(user_id) + ':' + str(revision)).encode()


def owner_write_barrier(user_id):
    """Stable owner row serializes key mutation and short local publication.

    A write (not select_for_update alone) also supplies SQLite's first-write
    barrier. No model/network I/O may run while this boundary is held.
    """
    if not connection.in_atomic_block:
        raise RuntimeError('Owner barrier requires an application transaction')
    if User.objects.filter(pk=user_id).update(is_active=F('is_active')) != 1:
        raise CredentialUnavailable('회원 정보를 확인하지 못했습니다.')


def save_key(user, value):
    revision = uuid.uuid4()
    nonce = os.urandom(12)
    encrypted = nonce + AESGCM(master_key()).encrypt(nonce, value.encode(), aad(user.pk, revision))
    with transaction.atomic():
        owner_write_barrier(user.pk)
        MemberAPIKey.objects.update_or_create(user=user, defaults={'encrypted_key': encrypted, 'revision': revision})


def delete_key(user):
    with transaction.atomic():
        owner_write_barrier(user.pk)
        MemberAPIKey.objects.filter(user=user).delete()


def resolve_key(user):
    row = MemberAPIKey.objects.filter(user=user).first()
    if row is None:
        raise CredentialUnavailable('먼저 본인의 OpenAI API 키를 등록해 주세요.')
    try:
        encrypted = bytes(row.encrypted_key)
        value = AESGCM(master_key()).decrypt(encrypted[:12], encrypted[12:], aad(user.pk, row.revision)).decode()
        return value, row.revision
    except Exception:
        raise CredentialUnavailable('API 키를 읽을 수 없습니다. 본인의 키를 다시 등록해 주세요.') from None
