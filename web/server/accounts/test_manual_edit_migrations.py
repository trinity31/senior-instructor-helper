"""Additive migration acceptance against populated legacy rows, not live data."""
import hashlib
import json
import uuid
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class ManualEditMigrationTests(TransactionTestCase):
    def test_populated_legacy_snapshot_and_turn_columns_are_byte_identical_after_upgrade(self):
        old_target = [('accounts','0010_preparation_deletion')]
        new_target = [('accounts','0012_manual_approval_source')]
        executor = MigrationExecutor(connection)
        executor.migrate(old_target)
        try:
            apps = executor.loader.project_state(old_target).apps
            User = apps.get_model('accounts','User')
            Prep = apps.get_model('accounts','Preparation')
            Turn = apps.get_model('accounts','PreparationTurn')
            Approval = apps.get_model('accounts','PreparationApproval')
            owner = User.objects.create(email='migration-manual@example.test', password='not-used')
            prep = Prep.objects.create(user_id=owner.pk, title='기존 제목')
            turn = Turn.objects.create(preparation_id=prep.pk, request_id=uuid.uuid4(), user_text=' 기존 요청\n',
                assistant_text='## 기존 강의안\n\n수정하지 않는 원문 🙂 ', status='succeeded')
            snapshot = {'owner_id':str(owner.pk),'preparation_id':str(prep.pk),'source_turn_id':str(turn.pk),
                'title':prep.title,'initial_lecture_conditions':{},'user_request':turn.user_text,'content':turn.assistant_text}
            digest = hashlib.sha256(json.dumps(snapshot,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
            approval = Approval.objects.create(preparation_id=prep.pk,owner_id=owner.pk,source_turn_id=turn.pk,
                version=1,snapshot=snapshot,content_hash=digest,archived=True)
            def rows(table):
                with connection.cursor() as cursor:
                    cursor.execute('SELECT * FROM '+table)
                    names = [col[0] for col in cursor.description]
                    return names, [dict(zip(names,row)) for row in cursor.fetchall()]
            frozen = {name: rows(name) for name in ['accounts_preparation','accounts_preparationturn','accounts_preparationapproval']}
            executor = MigrationExecutor(connection); executor.migrate(new_target)
            for table,(names,before) in frozen.items():
                after = [{name:row[name] for name in names} for row in rows(table)[1]]
                self.assertEqual(after,before)
            from .models import PreparationApproval, ManualRevision
            current = PreparationApproval.objects.get(pk=approval.pk)
            self.assertIsNone(current.source_revision_id)
            self.assertEqual(current.snapshot,snapshot)
            self.assertEqual(current.content_hash,digest)
            self.assertFalse(ManualRevision.objects.exists())
            # The pre-feature token shape must remain valid after additive migration.
            from django.core import signing
            from .approval_service import SALT, approve_latest
            from .models import User as CurrentUser
            token = signing.dumps({'owner':str(owner.pk),'preparation':str(prep.pk),'turn':str(turn.pk),'hash':digest},salt=SALT)
            # Avoid writing archives in settings defaults; snapshot duplicate behavior only.
            from unittest.mock import patch
            with patch('web.server.accounts.approval_service.archive_approval',return_value=None):
                self.assertEqual(approve_latest(CurrentUser.objects.get(pk=owner.pk),prep.pk,token).pk,approval.pk)
        finally:
            MigrationExecutor(connection).migrate(new_target)
