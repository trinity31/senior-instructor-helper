"""Synthetic-only deletion acceptance; no provider or customer state."""
import os
from pathlib import Path
import tempfile
import uuid
from unittest.mock import patch
from django.test import TransactionTestCase, override_settings, Client
from .models import (User, Preparation, PreparationTurn, PreparationApproval,
                     Worksheet, WorksheetImage, WorksheetApproval, WorksheetShare, WorksheetTextRequest)


class PreparationDeleteTests(TransactionTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=tempfile.gettempdir())
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'data'
        self.policy = override_settings(SENIOR_DATA_ROOT=self.root)
        self.policy.enable(); self.addCleanup(self.policy.disable)
        self.user = User.objects.create_user('delete-synthetic@example.test', 'fixture-password')
        self.client.force_login(self.user)
        self.prep = Preparation.objects.create(user=self.user, title='삭제할 합성 대화',
            lecture_context={'topic':'합성 수업'}, creation_request_id=uuid.uuid4())
        self.url = f'/prepare/{self.prep.pk}/delete/'

    def associated(self):
        from .approval_service import archive_approval, material_hash
        from .preparation_service import archive_turn
        from . import worksheet_service as ws
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        import io
        turn = PreparationTurn.objects.create(preparation=self.prep, request_id=uuid.uuid4(),
            user_text='합성 질문', assistant_text='합성 답변', status='succeeded')
        archive_turn(self.prep, turn)
        final = PreparationApproval.objects.create(preparation=self.prep, owner=self.user,
            source_turn_id=turn.pk, version=1, snapshot={'content':'합성 강의안'}, content_hash=material_hash({'content':'합성 강의안'}))
        archive_approval(final)
        sheet = Worksheet.objects.create(owner=self.user, preparation=self.prep, title='연결 합성 실습지')
        out = io.BytesIO(); Image.new('RGB', (64,64), 'white').save(out, 'PNG')
        sheet = ws.upload_image(self.user, sheet.pk, sheet.revision, SimpleUploadedFile('synthetic.png',out.getvalue()))
        sheet.steps[0]['heading'] = '누르세요'; sheet.save(update_fields=['steps'])
        data = ws.snapshot(sheet)
        approved = ws.approve(self.user, sheet.pk, ws.review_token(sheet,data))
        share = WorksheetShare.objects.create(approval=approved)
        return turn, final, sheet, approved, share

    def test_associated_db_and_exact_archive_paths_are_removed_others_preserved(self):
        turn, final, sheet, approved, share = self.associated()
        standalone = Worksheet.objects.create(owner=self.user, title='별도 합성 실습지')
        other = Preparation.objects.create(user=self.user, title='유지 합성 대화')
        ownerdir = self.root/'users'/str(self.user.pk)
        keep = ownerdir/'conversations'/str(other.pk)
        keep.mkdir(mode=0o700); (keep/'keep.json').write_text('keep'); (keep/'keep.json').chmod(0o600)
        page = self.client.get(self.url)
        self.assertContains(page, '강의안 확정본: 1개')
        self.assertContains(page, '그림 실습지: 1개')
        self.assertContains(page, '이미지: 1개')
        self.assertContains(page, '실습지 확정본: 1개')
        self.assertContains(page, '공유 링크: 1개')
        self.assertEqual(self.client.post(self.url, {'confirm_delete':'yes'}).status_code,302)
        self.assertFalse((ownerdir/'conversations'/str(self.prep.pk)).exists())
        self.assertFalse((ownerdir/'approvals'/str(self.prep.pk)).exists())
        self.assertFalse((ownerdir/'worksheets'/str(sheet.pk)).exists())
        self.assertTrue((keep/'keep.json').is_file())
        self.assertTrue(Worksheet.objects.filter(pk=standalone.pk).exists())
        self.assertFalse(Worksheet.objects.filter(pk=sheet.pk).exists())
        self.assertFalse(WorksheetShare.objects.filter(pk=share.pk).exists())
        self.assertFalse(PreparationApproval.objects.filter(pk=final.pk).exists())
        self.assertFalse(WorksheetImage.objects.filter(worksheet_id=sheet.pk).exists())

    def test_partial_io_failure_closes_all_access_and_is_discoverable_for_retry(self):
        from deploy import preparation_purge
        from django.db import connection
        from django.conf import settings
        import sqlite3
        turn, final, sheet, approved, share = self.associated()
        image = sheet.images.get()
        standalone = Worksheet.objects.create(owner=self.user, title='별도 합성 실습지')
        real_remove = preparation_purge._remove
        calls = []
        def partial(parent, name, budget, depth=0):
            if depth:
                return real_remove(parent, name, budget, depth)
            self.assertFalse(connection.in_atomic_block)
            # A second connection sees durable admission closure and revocation.
            db = sqlite3.connect(settings.DATABASES['default']['NAME'])
            try:
                self.assertEqual(db.execute('SELECT active FROM accounts_worksheetshare WHERE id=?',(share.pk,)).fetchone()[0],0)
            finally: db.close()
            if calls: raise OSError('synthetic-private-path-must-not-leak')
            calls.append(name)
            return real_remove(parent, name, budget, depth)
        with patch('deploy.preparation_purge._remove', side_effect=partial):
            response = self.client.post(self.url, {'confirm_delete':'yes'})
        self.assertEqual(response.status_code,503)
        self.assertNotContains(response,'synthetic-private-path',status_code=503)
        self.prep.refresh_from_db(); share.refresh_from_db()
        self.assertIsNotNone(self.prep.deleted_at); self.assertIsNone(self.prep.purged_at)
        self.assertFalse(share.active)
        listing = self.client.get('/prepare/')
        self.assertContains(listing,'삭제 마무리')
        self.assertNotContains(listing, '삭제할 합성 대화')
        self.assertNotContains(self.client.get('/worksheets/'), '연결 합성 실습지')
        self.assertContains(self.client.get('/worksheets/'), '별도 합성 실습지')
        for suffix in ['edit/', 'preview/', f'approved/{approved.pk}/',f'images/{image.pk}/']:
            self.assertEqual(self.client.get(f'/worksheets/{sheet.pk}/{suffix}').status_code,404)
        for suffix in ['upload/', 'save/', 'rewrite/', 'approve/', f'approved/{approved.pk}/sharing/']:
            self.assertEqual(self.client.post(f'/worksheets/{sheet.pk}/{suffix}',{'action':'create'}).status_code,404)
        anonymous = Client()
        self.assertEqual(anonymous.get(f'/worksheets/shared/{share.token}/').status_code,404)
        self.assertEqual(anonymous.get(f'/worksheets/shared/{share.token}/images/{image.pk}/').status_code,404)
        self.assertEqual(self.client.get(self.url).status_code,200)
        self.assertEqual(self.client.post(self.url, {'confirm_delete':'yes'}).status_code,302)
        self.prep.refresh_from_db(); self.assertIsNotNone(self.prep.purged_at)
        self.assertFalse(Worksheet.objects.filter(pk=sheet.pk).exists())

    def test_active_lesson_or_linked_caption_refuses_without_closing_admission(self):
        from deploy import native_history
        turn = PreparationTurn.objects.create(preparation=self.prep, request_id=uuid.uuid4(),user_text='진행 중')
        self.assertEqual(self.client.post(self.url, {'confirm_delete':'yes'}).status_code,409)
        self.prep.refresh_from_db(); self.assertIsNone(self.prep.deleted_at)
        turn.delete()
        sheet = Worksheet.objects.create(owner=self.user,preparation=self.prep)
        job = WorksheetTextRequest.objects.create(worksheet=sheet,request_id=uuid.uuid4(),source_text='진행 중')
        self.assertEqual(self.client.post(self.url, {'confirm_delete':'yes'}).status_code,409)
        self.prep.refresh_from_db(); self.assertIsNone(self.prep.deleted_at)
        job.delete()
        with native_history.execution_lock(self.root,str(self.user.pk)):
            inode = (self.root/'users'/str(self.user.pk)/'execution.lock').stat().st_ino
            self.assertEqual(self.client.post(self.url, {'confirm_delete':'yes'}).status_code,409)
        self.assertEqual(self.client.post(self.url, {'confirm_delete':'yes'}).status_code,302)
        self.assertEqual((self.root/'users'/str(self.user.pk)/'execution.lock').stat().st_ino,inode)

    def register_synthetic_key(self):
        from .credentials import save_key
        master = Path(self.tmp.name)/'master'
        master.write_bytes(os.urandom(32)); master.chmod(0o600)
        policy = override_settings(SENIOR_MASTER_KEY_PATH=master)
        policy.enable(); self.addCleanup(policy.disable)
        save_key(self.user, 'sk-'+'synthetic-delete-fixture'*2)

    def test_stale_source_objects_cannot_dispatch_after_pending_or_completed_delete(self):
        from .preparation_service import run_turn, PreparationError
        self.register_synthetic_key()
        for backend in ['legacy', 'hermes']:
            for pending in [False,True]:
                with self.subTest(backend=backend,pending=pending):
                    row = Preparation.objects.create(user=self.user,history_backend=backend,
                        hermes_session_id=uuid.uuid4() if backend=='hermes' else None)
                    if pending:
                        with patch('deploy.preparation_purge.purge',side_effect=OSError('synthetic')):
                            self.assertEqual(self.client.post(f'/prepare/{row.pk}/delete/',{'confirm_delete':'yes'}).status_code,503)
                    else:
                        self.assertEqual(self.client.post(f'/prepare/{row.pk}/delete/',{'confirm_delete':'yes'}).status_code,302)
                    with patch('deploy.native_runner.generate') as provider:
                        with self.assertRaises(PreparationError):
                            run_turn(self.user,row,'삭제 후 낡은 요청',uuid.uuid4())
                        provider.assert_not_called()
                    self.assertFalse(row.turns.exists())

    def test_native_pending_delete_rejects_existing_request_recovery(self):
        from .preparation_service import run_turn, PreparationError
        self.register_synthetic_key()
        row = Preparation.objects.create(user=self.user,history_backend='hermes',hermes_session_id=uuid.uuid4())
        request_id = uuid.uuid4()
        with patch('deploy.native_runner.generate',return_value={'text':'합성 답변'}):
            run_turn(self.user,row,'합성 질문',request_id)
        with patch('deploy.preparation_purge.purge',side_effect=OSError('synthetic')):
            self.assertEqual(self.client.post(f'/prepare/{row.pk}/delete/',{'confirm_delete':'yes'}).status_code,503)
        with patch('deploy.native_runner.generate') as provider:
            with self.assertRaises(PreparationError): run_turn(self.user,row,'합성 질문',request_id)
            provider.assert_not_called()

    def test_initial_post_retry_never_recreates_or_bills_deleted_request(self):
        from .lesson_forms import InitialLessonForm
        self.register_synthetic_key()
        for native in [False,True]:
            for pending in [False,True]:
                with self.subTest(native=native,pending=pending), override_settings(SENIOR_NATIVE_SESSIONS=native):
                    payload = {'request_id':str(uuid.uuid4()),'lesson_date':'2026-12-10',
                        'start_time':'14:00','duration_minutes':'45','topic':'삭제된 합성 수업'}
                    form = InitialLessonForm(payload); self.assertTrue(form.is_valid(),form.errors)
                    row = Preparation.objects.create(user=self.user,creation_request_id=payload['request_id'],
                        lecture_context=form.lecture_context(),history_backend='hermes' if native else 'legacy',
                        hermes_session_id=uuid.uuid4() if native else None)
                    if pending:
                        with patch('deploy.preparation_purge.purge',side_effect=OSError('synthetic')):
                            self.client.post(f'/prepare/{row.pk}/delete/',{'confirm_delete':'yes'})
                    else: self.client.post(f'/prepare/{row.pk}/delete/',{'confirm_delete':'yes'})
                    with patch('deploy.native_runner.generate') as provider:
                        for endpoint in ['/prepare/new/','/prepare/']:
                            response = self.client.post(endpoint,payload)
                            self.assertEqual(response.status_code,200)
                            self.assertContains(response,'삭제된 준비 대화')
                        provider.assert_not_called()
                    self.assertEqual(Preparation.objects.filter(user=self.user,creation_request_id=payload['request_id']).count(),1)
                    self.assertFalse(row.turns.exists())

    def test_late_archive_calls_cannot_resurrect_pending_or_purged_files(self):
        from .preparation_service import archive_turn
        from .approval_service import archive_approval
        from .worksheet_service import archive
        for pending in [False,True]:
            with self.subTest(pending=pending):
                self.prep = Preparation.objects.create(user=self.user)
                self.url = f'/prepare/{self.prep.pk}/delete/'
                turn, final, sheet, approved, share = self.associated()
                if pending:
                    with patch('deploy.preparation_purge.purge',side_effect=OSError('synthetic')):
                        self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,503)
                else: self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,302)
                before = {str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
                for writer, args in [(archive_turn,(self.prep,turn)),(archive_approval,(final,)),(archive,(approved,))]:
                    with self.subTest(writer=writer.__name__):
                        with self.assertRaises(OSError): writer(*args)
                after = {str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
                self.assertEqual(before,after)
                if pending: self.client.post(self.url,{'confirm_delete':'yes'})
                self.prep = Preparation.objects.create(user=self.user)
                self.url = f'/prepare/{self.prep.pk}/delete/'

    def test_legacy_execution_lock_blocks_deletion_even_if_running_ledger_was_settled(self):
        from .preparation_service import run_turn
        from django.db import connection
        self.register_synthetic_key()
        def provider(*args,**kwargs):
            self.assertFalse(connection.in_atomic_block)
            # Simulate the existing age-based recovery changing a slow ledger.
            self.prep.turns.update(status='failed')
            self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,409)
            return {'text':'합성 결과'}
        with patch('deploy.native_runner.generate',side_effect=provider):
            turn = run_turn(self.user,self.prep,'합성 질문',uuid.uuid4())
        self.assertEqual(turn.status,'succeeded')
        self.prep.refresh_from_db(); self.assertIsNone(self.prep.deleted_at)
        self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,302)

    def test_caption_execution_blocks_deletion_after_age_recovery_changes_ledger(self):
        from .worksheet_service import rewrite_caption
        from django.db import connection
        self.register_synthetic_key()
        sheet = Worksheet.objects.create(owner=self.user,preparation=self.prep)
        statuses = []
        def provider(*args,**kwargs):
            self.assertFalse(connection.in_atomic_block)
            WorksheetTextRequest.objects.filter(worksheet=sheet).update(status='failed')
            statuses.append(self.client.post(self.url,{'confirm_delete':'yes'}).status_code)
            return {'text':'짧은 합성 문장'}
        with patch('deploy.native_runner.generate',side_effect=provider):
            try: suggestion = rewrite_caption(self.user,sheet.pk,{'text':'합성 문장','request_id':str(uuid.uuid4())})
            except Exception: suggestion = None
        self.assertEqual(statuses,[409])
        self.assertEqual(suggestion,'짧은 합성 문장')
        self.prep.refresh_from_db(); self.assertIsNone(self.prep.deleted_at)
        self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,302)

    def test_publication_rechecks_durable_tombstone_after_provider_io(self):
        from .preparation_service import run_turn
        from .worksheet_service import rewrite_caption, WorksheetError
        from django.db import connection
        from django.conf import settings
        from django.utils import timezone
        import sqlite3
        self.register_synthetic_key()
        for kind in ['legacy','hermes','caption']:
            with self.subTest(kind=kind):
                row = Preparation.objects.create(user=self.user,history_backend='hermes' if kind=='hermes' else 'legacy',
                    hermes_session_id=uuid.uuid4() if kind=='hermes' else None)
                sheet = Worksheet.objects.create(owner=self.user,preparation=row) if kind=='caption' else None
                def provider(*args,**kwargs):
                    self.assertFalse(connection.in_atomic_block)
                    db = sqlite3.connect(settings.DATABASES['default']['NAME'],timeout=1)
                    try:
                        db.execute('UPDATE accounts_preparation SET deleted_at=? WHERE id=?',(timezone.now().isoformat(),row.pk.hex))
                        db.commit()
                    finally: db.close()
                    return {'text':'삭제 후 표시하면 안 되는 합성 응답'}
                with patch('deploy.native_runner.generate',side_effect=provider):
                    if kind=='caption':
                        with self.assertRaises(WorksheetError):
                            rewrite_caption(self.user,sheet.pk,{'text':'합성 문장','request_id':str(uuid.uuid4())})
                        self.assertEqual(WorksheetTextRequest.objects.get(worksheet=sheet).suggestion,'')
                    else:
                        result = run_turn(self.user,row,'합성 질문',uuid.uuid4())
                        self.assertEqual(result.status,'failed')
                        self.assertEqual(row.turns.get().assistant_text,'')
                        self.assertFalse(row.turns.get().archived)
                self.assertFalse((self.root/'users'/str(self.user.pk)/'hermes'/str(row.hermes_session_id)).exists())

    def test_stale_approval_token_is_rejected_while_delete_is_pending(self):
        from .approval_service import approve_latest, approval_token, ApprovalError
        turn = PreparationTurn.objects.create(preparation=self.prep,request_id=uuid.uuid4(),
            user_text='합성 질문',assistant_text='합성 답변',status='succeeded')
        token = approval_token(self.prep,turn)
        approve_latest(self.user,self.prep.pk,token)
        with patch('deploy.preparation_purge.purge',side_effect=OSError('synthetic')):
            self.client.post(self.url,{'confirm_delete':'yes'})
        with self.assertRaises(ApprovalError): approve_latest(self.user,self.prep.pk,token)

    def test_attachment_racing_delete_serializes_without_orphan_or_server_error(self):
        import threading
        from django.db import connections
        from . import worksheet_views, deletion_service
        attempted = threading.Event(); errors=[]; workers=[]
        lookup = worksheet_views.get_object_or_404
        barrier = deletion_service.owner_write_barrier
        def deletion_barrier(owner):
            attempted.set()
            return barrier(owner)
        def remove():
            try: deletion_service.delete_preparation(self.user,self.prep.pk)
            except Exception as exc: errors.append(type(exc).__name__)
            finally: connections.close_all()
        def after_lookup(*args,**kwargs):
            result = lookup(*args,**kwargs)
            worker=threading.Thread(target=remove);workers.append(worker);worker.start()
            self.assertTrue(attempted.wait(3))
            return result
        self.client.raise_request_exception=False
        with patch.object(worksheet_views,'get_object_or_404',side_effect=after_lookup), patch.object(deletion_service,'owner_write_barrier',side_effect=deletion_barrier):
            response = self.client.post(f'/prepare/{self.prep.pk}/worksheet/new/')
            for worker in workers: worker.join(10)
        self.assertEqual(response.status_code,302)
        self.assertEqual(errors,[])
        self.assertFalse(any(worker.is_alive() for worker in workers))
        self.prep.refresh_from_db();self.assertIsNotNone(self.prep.purged_at)
        self.assertFalse(Worksheet.objects.filter(preparation=self.prep).exists())

    def test_purge_refuses_links_special_files_and_unsafe_directories_without_touching_victim(self):
        from deploy import native_history
        victim = Path(self.tmp.name)/'outside-victim'; victim.write_bytes(b'synthetic victim'); victim.chmod(0o600)
        for kind in ['symlink-file','hardlink','fifo','unsafe-directory','symlink-directory']:
            with self.subTest(kind=kind):
                row = Preparation.objects.create(user=self.user)
                with native_history._directory(self.root,('users',str(self.user.pk),'conversations',str(row.pk)),True): pass
                folder = self.root/'users'/str(self.user.pk)/'conversations'/str(row.pk)
                target = folder/'unsafe'
                if kind=='symlink-file': target.symlink_to(victim)
                elif kind=='hardlink': os.link(victim,target)
                elif kind=='fifo': os.mkfifo(target,0o600)
                elif kind=='unsafe-directory': target.mkdir(mode=0o755)
                else: target.symlink_to(victim.parent,target_is_directory=True)
                response = self.client.post(f'/prepare/{row.pk}/delete/',{'confirm_delete':'yes'})
                self.assertEqual(response.status_code,503)
                self.assertNotContains(response,str(victim),status_code=503)
                row.refresh_from_db();self.assertIsNotNone(row.deleted_at);self.assertIsNone(row.purged_at)
                self.assertEqual(victim.read_bytes(),b'synthetic victim')
                if kind=='unsafe-directory': target.rmdir()
                else: target.unlink()
                self.assertEqual(self.client.post(f'/prepare/{row.pk}/delete/',{'confirm_delete':'yes'}).status_code,302)
                self.assertFalse(folder.exists())
                self.assertEqual(victim.read_bytes(),b'synthetic victim')

    def test_bounded_purge_failure_resumes_without_changing_public_root_mode(self):
        from deploy import preparation_purge
        turn, final, sheet, approved, share = self.associated()
        self.root.chmod(0o755)
        with patch.object(preparation_purge,'MAX_ENTRIES',1):
            self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,503)
        self.prep.refresh_from_db();self.assertIsNone(self.prep.purged_at)
        self.assertEqual(self.root.stat().st_mode & 0o777,0o755)
        self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,302)
        self.assertEqual(self.root.stat().st_mode & 0o777,0o755)

    def test_foreign_anonymous_csrf_json_get_and_unsupported_methods_never_delete(self):
        from .models import MemberAPIKey
        self.register_synthetic_key()
        other = User.objects.create_user('other-delete-synthetic@example.test','fixture-password')
        foreign = Preparation.objects.create(user=other,title='foreign-private-fixture')
        foreign_url=f'/prepare/{foreign.pk}/delete/'
        for verb in ['get','post']:
            response=getattr(self.client,verb)(foreign_url,{'confirm_delete':'yes'})
            self.assertEqual(response.status_code,404)
            self.assertNotContains(response,'foreign-private-fixture',status_code=404)
        anonymous=Client()
        for verb in ['get','post']:
            self.assertEqual(getattr(anonymous,verb)(self.url,{'confirm_delete':'yes'}).status_code,302)
        secure=Client(enforce_csrf_checks=True);secure.force_login(self.user)
        self.assertEqual(secure.post(self.url,{'confirm_delete':'yes'}).status_code,403)
        for verb in ['put','patch','delete','head','options']:
            self.assertEqual(getattr(self.client,verb)(self.url).status_code,405)
        self.assertEqual(self.client.get(self.url,{'confirm_delete':'yes'}).status_code,200)
        self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'},content_type='application/json').status_code,400)
        self.prep.refresh_from_db();self.assertIsNone(self.prep.deleted_at)
        self.assertTrue(MemberAPIKey.objects.filter(user=self.user).exists())
        self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,302)
        self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,302)
        self.assertTrue(MemberAPIKey.objects.filter(user=self.user).exists())

    def test_process_death_after_real_file_removal_resumes_owned_purge(self):
        from django.conf import settings
        import subprocess, sys
        turn, final, sheet, approved, share = self.associated()
        env = {'PATH':'/usr/bin:/bin','HOME':self.tmp.name,'TMPDIR':tempfile.gettempdir(),
            'PYTHONPATH':str(settings.BASE_DIR),'DJANGO_SETTINGS_MODULE':'web.server.authsite.settings_test'}
        result = subprocess.run([sys.executable,str(settings.BASE_DIR/'tests/delete_crash_worker.py'),
            settings.DATABASES['default']['NAME'],str(self.root),str(self.user.pk),str(self.prep.pk)],
            env=env,cwd=settings.BASE_DIR,capture_output=True,timeout=30)
        self.assertEqual(result.returncode,71,result.stderr.decode()[-2000:])
        self.prep.refresh_from_db();share.refresh_from_db()
        self.assertIsNotNone(self.prep.deleted_at);self.assertIsNone(self.prep.purged_at)
        self.assertFalse(share.active)
        ownerdir = self.root/'users'/str(self.user.pk)
        self.assertFalse((ownerdir/'conversations'/str(self.prep.pk)).exists())
        self.assertTrue((ownerdir/'approvals'/str(self.prep.pk)).is_dir())
        self.assertTrue(self.prep.turns.exists())
        inode=(ownerdir/'execution.lock').stat().st_ino
        self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,302)
        self.assertFalse(self.prep.turns.exists());self.assertFalse(self.prep.approvals.exists())
        self.assertFalse((ownerdir/'approvals'/str(self.prep.pk)).exists())
        self.assertFalse((ownerdir/'worksheets'/str(sheet.pk)).exists())
        self.assertEqual((ownerdir/'execution.lock').stat().st_ino,inode)

    def test_final_db_failure_does_not_claim_success_and_retry_finishes(self):
        from django.db import DatabaseError
        turn, final, sheet, approved, share = self.associated()
        original = Preparation.save
        def fail_completion(instance,*args,**kwargs):
            if 'purged_at' in (kwargs.get('update_fields') or []):
                raise DatabaseError('synthetic completion failure')
            return original(instance,*args,**kwargs)
        with patch.object(Preparation,'save',new=fail_completion):
            self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,503)
        self.prep.refresh_from_db();self.assertIsNotNone(self.prep.deleted_at);self.assertIsNone(self.prep.purged_at)
        self.assertTrue(self.prep.turns.exists())
        self.assertFalse((self.root/'users'/str(self.user.pk)/'conversations'/str(self.prep.pk)).exists())
        self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,302)
        self.prep.refresh_from_db();self.assertIsNotNone(self.prep.purged_at)
        self.assertFalse(self.prep.turns.exists())

    def test_delete_between_approval_commit_and_archive_returns_not_found_without_resurrection(self):
        from . import approval_service, worksheet_service
        from .deletion_service import delete_preparation
        for kind in ['lesson','worksheet']:
            with self.subTest(kind=kind):
                self.prep = Preparation.objects.create(user=self.user,title='경합 합성 자료')
                turn = PreparationTurn.objects.create(preparation=self.prep,request_id=uuid.uuid4(),
                    user_text='합성 질문',assistant_text='경합 비공개 합성 답변',status='succeeded')
                if kind=='lesson':
                    module=approval_service; name='archive_approval'
                    endpoint=f'/prepare/{self.prep.pk}/approve/'
                    token=approval_service.approval_token(self.prep,turn)
                else:
                    # Reuse image/snapshot fixtures without importing test classes.
                    turn.delete()
                    turn, final, sheet, approved, share = self.associated()
                    module=worksheet_service; name='archive'
                    endpoint=f'/worksheets/{sheet.pk}/approve/'
                    token=worksheet_service.review_token(sheet,worksheet_service.snapshot(sheet))
                writer=getattr(module,name)
                def late(approval):
                    delete_preparation(self.user,self.prep.pk)
                    return writer(approval)
                self.client.raise_request_exception=False
                with patch.object(module,name,side_effect=late):
                    response=self.client.post(endpoint,{'approval_token':token})
                self.assertEqual(response.status_code,404)
                self.assertNotContains(response,'경합 비공개 합성 답변',status_code=404)
                self.assertFalse(self.prep.approvals.exists());self.assertFalse(self.prep.turns.exists())

    def test_unsafe_execution_lock_still_closes_admission_without_touching_link(self):
        turn, final, sheet, approved, share = self.associated()
        victim=Path(self.tmp.name)/'outside-lock-victim';victim.write_bytes(b'keep');victim.chmod(0o600)
        lock=self.root/'users'/str(self.user.pk)/'execution.lock'
        lock.symlink_to(victim)
        self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,503)
        self.prep.refresh_from_db();share.refresh_from_db()
        self.assertIsNotNone(self.prep.deleted_at);self.assertIsNone(self.prep.purged_at)
        self.assertFalse(share.active);self.assertTrue(lock.is_symlink())
        self.assertEqual(victim.read_bytes(),b'keep')
        self.assertContains(self.client.get('/prepare/'),'삭제 마무리')
        lock.unlink()  # Synthetic fixture repair, never operator/customer repair.
        self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,302)
        self.assertEqual(victim.read_bytes(),b'keep')

    def test_running_confirmation_disables_final_submit_without_dispatch_or_history_read(self):
        for kind in ['lesson','caption']:
            with self.subTest(kind=kind):
                if kind=='lesson':
                    job=PreparationTurn.objects.create(preparation=self.prep,request_id=uuid.uuid4(),user_text='진행 중')
                else:
                    sheet=Worksheet.objects.create(owner=self.user,preparation=self.prep)
                    job=WorksheetTextRequest.objects.create(worksheet=sheet,request_id=uuid.uuid4(),source_text='진행 중')
                with patch('deploy.native_runner.generate') as provider, patch('deploy.native_history.read') as history:
                    page=self.client.get(self.url)
                    self.assertContains(page,'<button type="submit" disabled>',html=False)
                    self.assertContains(page,'AI 응답을 준비 중입니다.')
                    provider.assert_not_called();history.assert_not_called()
                self.prep.refresh_from_db();self.assertIsNone(self.prep.deleted_at)
                job.delete()

    def test_native_storage_reader_lock_defers_purge_and_retry_removes_real_store(self):
        from deploy import native_history
        from .preparation_service import run_turn
        self.register_synthetic_key()
        row=Preparation.objects.create(user=self.user,history_backend='hermes',hermes_session_id=uuid.uuid4())
        with patch('deploy.native_runner.generate',return_value={'text':'합성 native 답변'}):
            run_turn(self.user,row,'합성 native 질문',uuid.uuid4())
        folder=self.root/'users'/str(self.user.pk)/'hermes'/str(row.hermes_session_id)
        self.assertTrue((folder/'state.db').is_file())
        with native_history._directory(self.root,('users',str(self.user.pk),'hermes',str(row.hermes_session_id)),False) as fd:
            with native_history._lock(fd,'storage.lock',False):
                self.assertEqual(self.client.post(f'/prepare/{row.pk}/delete/',{'confirm_delete':'yes'}).status_code,409)
                self.assertTrue((folder/'state.db').is_file())
                row.refresh_from_db();self.assertIsNotNone(row.deleted_at);self.assertIsNone(row.purged_at)
                self.assertEqual(self.client.get(f'/prepare/{row.pk}/').status_code,404)
        self.assertEqual(self.client.post(f'/prepare/{row.pk}/delete/',{'confirm_delete':'yes'}).status_code,302)
        self.assertFalse(folder.exists())
        self.assertEqual(native_history.read(self.root,str(self.user.pk),str(row.pk),str(row.hermes_session_id)),{'pairs':[],'history':[]})

    def test_directory_inode_substitution_is_refused_before_deleting_victim_children(self):
        from deploy import native_history, preparation_purge
        with native_history._directory(self.root,('users',str(self.user.pk),'conversations',str(self.prep.pk)),True): pass
        folder=self.root/'users'/str(self.user.pk)/'conversations'/str(self.prep.pk)
        original=folder/'original.json';original.write_bytes(b'owned');original.chmod(0o600)
        victim=Path(self.tmp.name)/'outside-directory';victim.mkdir(mode=0o700)
        (victim/'keep.json').write_bytes(b'outside keep');(victim/'keep.json').chmod(0o600)
        displaced=Path(self.tmp.name)/'displaced-owned'
        real_open=os.open;swapped=[]
        def swap_before_open(name,flags,*args,**kwargs):
            if name==str(self.prep.pk) and flags & os.O_DIRECTORY and not swapped:
                folder.rename(displaced);victim.rename(folder);swapped.append(True)
            return real_open(name,flags,*args,**kwargs)
        with patch.object(preparation_purge.os,'open',side_effect=swap_before_open):
            self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,503)
        self.assertTrue((folder/'keep.json').is_file(),'An inode substitution removed a victim child before refusal')
        self.assertEqual((folder/'keep.json').read_bytes(),b'outside keep')
        self.assertEqual((displaced/'original.json').read_bytes(),b'owned')
        folder.rename(victim);displaced.rename(folder)
        self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,302)
        self.assertEqual((victim/'keep.json').read_bytes(),b'outside keep')

    def test_file_inode_substitution_is_refused_before_unlinking_victim(self):
        from deploy import native_history, preparation_purge
        with native_history._directory(self.root,('users',str(self.user.pk),'conversations',str(self.prep.pk)),True): pass
        folder=self.root/'users'/str(self.user.pk)/'conversations'/str(self.prep.pk)
        original=folder/'original.json';original.write_bytes(b'owned');original.chmod(0o600)
        victim=Path(self.tmp.name)/'outside-file';victim.write_bytes(b'outside keep');victim.chmod(0o600)
        displaced=Path(self.tmp.name)/'displaced-owned-file'
        real_open=os.open;swapped=[]
        def swap_before_open(name,flags,*args,**kwargs):
            if name=='original.json' and not swapped:
                original.rename(displaced);victim.rename(original);swapped.append(True)
            return real_open(name,flags,*args,**kwargs)
        with patch.object(preparation_purge.os,'open',side_effect=swap_before_open):
            self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,503)
        self.assertTrue(original.is_file(),'An inode substitution unlinked a victim before refusal')
        self.assertEqual(original.read_bytes(),b'outside keep')
        original.rename(victim);displaced.rename(original)
        self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,302)
        self.assertEqual(victim.read_bytes(),b'outside keep')

    def test_send_lookup_racing_pending_delete_does_not_render_hidden_history(self):
        from . import preparation_service
        self.register_synthetic_key()
        turn, final, sheet, approved, share = self.associated()
        original=preparation_service.run_turn
        def close_then_send(*args,**kwargs):
            with patch('deploy.preparation_purge.purge',side_effect=OSError('synthetic')):
                self.assertEqual(self.client.post(self.url,{'confirm_delete':'yes'}).status_code,503)
            return original(*args,**kwargs)
        with patch.object(preparation_service,'run_turn',side_effect=close_then_send), patch('deploy.native_runner.generate') as provider:
            response=self.client.post(f'/prepare/{self.prep.pk}/send/',{'request_id':str(uuid.uuid4()),'message':'낡은 화면 요청'})
            self.assertEqual(response.status_code,404)
            self.assertNotContains(response,'합성 답변',status_code=404)
            provider.assert_not_called()

    def test_worksheet_approval_error_racing_pending_delete_does_not_render_hidden_snapshot(self):
        from . import worksheet_service
        turn, final, sheet, approved, share = self.associated()
        original=worksheet_service.approve
        def close_then_approve(*args,**kwargs):
            with patch('deploy.preparation_purge.purge',side_effect=OSError('synthetic')):
                self.client.post(self.url,{'confirm_delete':'yes'})
            return original(*args,**kwargs)
        with patch.object(worksheet_service,'approve',side_effect=close_then_approve):
            response=self.client.post(f'/worksheets/{sheet.pk}/approve/',{'approval_token':'invalid-token'})
        self.assertEqual(response.status_code,404)
        self.assertNotContains(response,'연결 합성 실습지',status_code=404)

    def test_confirmation_then_explicit_post_purges_and_retains_content_free_dedupe(self):
        turn = PreparationTurn.objects.create(preparation=self.prep, request_id=uuid.uuid4(),
            user_text='합성 질문', assistant_text='합성 답변', status='succeeded')
        with patch('deploy.native_runner.generate') as provider:
            page = self.client.get(self.url)
            self.assertEqual(page.status_code, 200)
            self.assertContains(page, '삭제')
            self.assertContains(page, 'name="confirm_delete"')
            self.assertTrue(PreparationTurn.objects.filter(pk=turn.pk).exists())
            self.assertEqual(self.client.post(self.url, {}).status_code, 400)
            response = self.client.post(self.url, {'confirm_delete':'yes'})
            self.assertEqual(response.status_code, 302)
            provider.assert_not_called()
        self.prep.refresh_from_db()
        self.assertIsNotNone(self.prep.deleted_at)
        self.assertIsNotNone(self.prep.purged_at)
        self.assertEqual(self.prep.title, '')
        self.assertEqual(self.prep.lecture_context, {})
        self.assertIsNotNone(self.prep.creation_request_id)
        self.assertFalse(PreparationTurn.objects.filter(pk=turn.pk).exists())
        self.assertNotContains(self.client.get('/prepare/'), '삭제할 합성 대화')
        for suffix in ['', 'status/']:
            self.assertEqual(self.client.get(f'/prepare/{self.prep.pk}/{suffix}').status_code, 404)
        for suffix in ['send/', 'approve/', 'worksheet/new/']:
            self.assertEqual(self.client.post(f'/prepare/{self.prep.pk}/{suffix}', {}).status_code, 404)
