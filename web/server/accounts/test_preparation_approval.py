"""Human approval binds the exact displayed latest material; never inference."""
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch
from django.test import TransactionTestCase, override_settings, Client
from .models import User, Preparation, PreparationTurn


class PreparationApprovalTests(TransactionTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=tempfile.gettempdir())
        self.addCleanup(self.tmp.cleanup)
        self.policy = override_settings(SENIOR_DATA_ROOT=Path(self.tmp.name))
        self.policy.enable(); self.addCleanup(self.policy.disable)
        self.user = User.objects.create_user('approval-owner@example.test', 'synthetic-password')
        self.other = User.objects.create_user('approval-other@example.test', 'synthetic-password')
        self.client.force_login(self.user)
        self.prep = Preparation.objects.create(user=self.user, title='유튜브 강의')
        self.turn = PreparationTurn.objects.create(preparation=self.prep, request_id=uuid.uuid4(),
            user_text='실습 중심으로 준비', assistant_text='## 강의안\n\n**확인할 자료**\n\n## 학습자 실습지\n1. 채널 만들기', status='succeeded')
        self.url = f'/prepare/{self.prep.pk}/'

    def token(self):
        response = self.client.get(self.url)
        self.assertContains(response, '최종 승인')
        return response.context['approval_token']

    def test_approve_snapshot_replay_and_later_draft_preserve_final(self):
        token = self.token()
        with patch('deploy.native_runner.generate') as generate:
            response = self.client.post(self.url+'approve/', {'approval_token': token})
            self.assertEqual(response.status_code, 302)
            repeated = self.client.post(self.url+'approve/', {'approval_token': token})
            self.assertEqual(repeated['Location'], response['Location'])
            generate.assert_not_called()
        approval = self.prep.approvals.get()
        self.assertEqual(approval.version, 1)
        self.assertEqual(approval.snapshot['content'], self.turn.assistant_text)
        self.assertTrue(approval.archived)
        detail = self.client.get(self.url)
        self.assertContains(detail, '<strong>수업에 사용할 강의안을 저장했어요</strong>', html=True)
        self.assertContains(detail, f'<a href="{response["Location"]}">저장한 강의안 보기</a>', html=True)
        self.assertNotContains(detail, '확정본 v1')
        saved = self.client.get(response['Location'])
        self.assertContains(saved, '<strong>확인할 자료</strong>')
        self.assertContains(saved, '<strong>수업에 사용할 강의안을 저장했어요</strong>', html=True)
        self.assertContains(saved, '<span class="resource-title">확정본 v1</span>', html=True)
        files = list(Path(self.tmp.name).rglob(str(approval.pk)+'.json'))
        self.assertEqual(len(files), 1)
        original = files[0].read_bytes()
        newer = PreparationTurn.objects.create(preparation=self.prep, request_id=uuid.uuid4(),
            user_text='수정해 주세요', assistant_text='## 수정한 새 초안', status='succeeded')
        token2 = self.token()
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': token2}).status_code, 302)
        self.assertEqual(list(self.prep.approvals.order_by('version').values_list('version',flat=True)), [1, 2])
        approval.refresh_from_db()
        self.assertEqual(approval.snapshot['content'], self.turn.assistant_text)
        self.assertEqual(files[0].read_bytes(), original)

    def test_stale_modified_running_and_empty_material_cannot_approve(self):
        token = self.token()
        self.turn.assistant_text = '승인 화면과 다른 내용'
        self.turn.save(update_fields=['assistant_text'])
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': token}).status_code, 409)
        token = self.token()
        pending = PreparationTurn.objects.create(preparation=self.prep, request_id=uuid.uuid4(), user_text='새 요청', status='running')
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': token}).status_code, 409)
        pending.status='succeeded'; pending.assistant_text='새 답변'; pending.save(update_fields=['status','assistant_text'])
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': token}).status_code, 409)
        pending.assistant_text=''; pending.save(update_fields=['assistant_text'])
        self.assertFalse(self.client.get(self.url).context['approval_token'])
        self.assertFalse(self.prep.approvals.exists())

    def test_foreign_anonymous_csrf_and_tampered_token_denied(self):
        token = self.token()
        self.assertEqual(self.client.get(self.url+'approve/').status_code, 405)
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': token+'bad'}).status_code, 400)
        checked = Client(enforce_csrf_checks=True); checked.force_login(self.user)
        self.assertEqual(checked.post(self.url+'approve/', {'approval_token': token}).status_code, 403)
        approved = self.client.post(self.url+'approve/', {'approval_token': token})
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': token}).status_code, 404)
        self.assertEqual(self.client.get(approved['Location']).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': token}).status_code, 302)

    def test_snapshot_cannot_be_overwritten_and_copy_failure_is_explicit(self):
        token = self.token()
        with patch('web.server.accounts.approval_service.archive_approval', side_effect=OSError('synthetic disk error')):
            response = self.client.post(self.url+'approve/', {'approval_token': token})
        approval = self.prep.approvals.get()
        self.assertFalse(approval.archived)
        self.assertContains(self.client.get(response['Location']), '폴더 복사본 저장에 실패')
        from django.core.exceptions import ValidationError
        approval.snapshot['content']='덮어쓰기 시도'
        with self.assertRaises(ValidationError): approval.save()
        approval.refresh_from_db()
        self.assertEqual(approval.snapshot['content'], self.turn.assistant_text)

    def test_symlink_and_mismatched_copy_fail_closed_without_overwrite(self):
        token = self.token()
        foreign = Path(self.tmp.name)/'unrelated'
        foreign.mkdir()
        (Path(self.tmp.name)/'users').symlink_to(foreign, target_is_directory=True)
        self.client.post(self.url+'approve/', {'approval_token': token})
        approval = self.prep.approvals.get()
        self.assertFalse(approval.archived)
        self.assertEqual(list(foreign.iterdir()), [])
        (Path(self.tmp.name)/'users').unlink()
        folder = Path(self.tmp.name)/'users'/str(self.user.pk)/'approvals'/str(self.prep.pk)
        folder.mkdir(parents=True)
        target = folder/(str(approval.pk)+'.json')
        target.write_text('unrelated existing bytes')
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': token}).status_code, 302)
        approval.refresh_from_db()
        self.assertFalse(approval.archived)
        self.assertEqual(target.read_text(), 'unrelated existing bytes')
        self.assertEqual(len(list(folder.iterdir())), 1)

    def test_expired_token_is_not_an_approval(self):
        import time
        token = self.token()
        with patch('django.core.signing.time.time', return_value=time.time()+25*60*60):
            self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': token}).status_code, 400)
        self.assertFalse(self.prep.approvals.exists())

    def test_concurrent_duplicate_approvals_create_one_version(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        from .approval_service import approve_latest
        token = self.token()
        barrier = Barrier(2)
        def approve():
            try:
                user = User.objects.get(pk=self.user.pk)
                barrier.wait(timeout=10)
                return approve_latest(user, self.prep.pk, token).pk
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as workers:
            tasks = [workers.submit(approve) for _ in range(2)]
            ids = [task.result(timeout=20) for task in tasks]
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(self.prep.approvals.count(), 1)
        self.assertEqual(len(list(Path(self.tmp.name).rglob(str(ids[0])+'.json'))), 1)
