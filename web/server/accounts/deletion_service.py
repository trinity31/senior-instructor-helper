"""Explicit owner deletion. Tombstones retain request identity, never transcripts."""
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from deploy import native_history, preparation_purge
from .credentials import owner_write_barrier
from .models import Preparation, Worksheet, WorksheetShare, WorksheetApproval, WorksheetImage, WorksheetTextRequest


class DeletionError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def deletion_counts(row):
    sheets = Worksheet.objects.filter(preparation=row)
    return {'lessons': row.approvals.count(), 'worksheets': sheets.count(),
            'images': WorksheetImage.objects.filter(worksheet__in=sheets).count(),
            'versions': WorksheetApproval.objects.filter(worksheet__in=sheets).count(),
            'shares': WorksheetShare.objects.filter(approval__worksheet__in=sheets).count(),
            'running': (row.turns.filter(status='running').exists() or
                WorksheetTextRequest.objects.filter(worksheet__in=sheets,status='running').exists())}


def _close_admission(user, preparation_id):
    # This path only takes the DB barrier, never a filesystem lock. It is also
    # safe when a damaged execution-lock path prevents obtaining a flock: an
    # already-admitted model call has a running ledger; a not-yet-admitted call
    # must recheck this tombstone at its own first-write barrier.
    with transaction.atomic():
        owner_write_barrier(user.pk)
        row = Preparation.objects.get(pk=preparation_id, user=user)
        if row.purged_at:
            return row, []
        if (row.turns.filter(status='running').exists() or
                WorksheetTextRequest.objects.filter(worksheet__preparation=row, status='running').exists()):
            raise DeletionError('AI 응답을 준비 중입니다. 완료 후 삭제해 주세요.')
        row.deleted_at = row.deleted_at or timezone.now()
        row.save(update_fields=['deleted_at'])
        worksheets = list(Worksheet.objects.filter(preparation=row).values_list('pk', flat=True))
        WorksheetShare.objects.filter(approval__worksheet_id__in=worksheets).update(active=False)
        return row, worksheets


def delete_preparation(user, preparation_id):
    root = getattr(settings, 'SENIOR_DATA_ROOT', settings.BASE_DIR/'data')
    try:
        # Never acquire this inside a DB transaction. Native inference holds it
        # across dispatch/commit; the inode is intentionally retained forever.
        with native_history.execution_lock(root, str(user.pk)):
            row, worksheets = _close_admission(user, preparation_id)
            if row.purged_at:
                return
            # Admission closure is durable before touching files. Keep worksheet
            # IDs and bodies privately pending until ALL filesystem work succeeds.
            preparation_purge.purge(root, str(user.pk), str(row.pk),
                str(row.hermes_session_id) if row.hermes_session_id else None,
                [str(value) for value in worksheets])
            with transaction.atomic():
                owner_write_barrier(user.pk)
                Worksheet.objects.filter(preparation=row).delete()
                row.reflection_set.all().delete()
                row.approvals.all().delete()
                row.turns.all().delete()
                row.title = ''; row.lecture_context = {}; row.purged_at = timezone.now()
                row.save(update_fields=['title', 'lecture_context', 'purged_at'])
    except native_history.HistoryBusy:
        raise DeletionError('AI 작업 또는 자료 저장이 진행 중입니다. 완료 후 삭제해 주세요.') from None
    except (OSError, native_history.HistoryUnavailable, ValueError):
        _close_admission(user, preparation_id)
        raise DeletionError('자료 삭제를 완료하지 못했습니다. 접근은 차단된 상태일 수 있습니다. 이 화면에서 삭제 마무리를 다시 시도해 주세요.', 503) from None
