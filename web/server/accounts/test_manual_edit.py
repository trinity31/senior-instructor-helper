"""Explicit instructor editing; no provider or member credential required."""
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch
from django.test import TransactionTestCase, override_settings
from .models import User, Preparation, PreparationTurn


class ManualEditTests(TransactionTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        policy = override_settings(SENIOR_DATA_ROOT=Path(self.tmp.name))
        policy.enable(); self.addCleanup(policy.disable)
        self.user = User.objects.create_user('manual@example.test', 'synthetic-password')
        self.client.force_login(self.user)
        self.prep = Preparation.objects.create(user=self.user, title='직접 수정 강의')
        self.original = '## AI 원본\n\n**보존할 내용**'
        self.turn = PreparationTurn.objects.create(preparation=self.prep, request_id=uuid.uuid4(),
            user_text='준비 요청', assistant_text=self.original, status='succeeded')
        self.url = f'/prepare/{self.prep.pk}/'
        self.edit = self.url + 'edit/'

    def save(self, body, editor=None):
        editor = editor or self.client.get(self.edit)
        return self.client.post(self.edit, {'body': body, 'editor_token': editor.context['editor_token']})

    def test_save_identity_noop_cas_validation_and_immutable_revisions(self):
        editor = self.client.get(self.edit)
        unchanged = self.save(self.original, editor)
        self.assertEqual(unchanged.status_code, 302)
        self.assertEqual(self.prep.manual_revisions.count(), 0)
        first = self.save('첫 수정', editor)
        self.assertEqual(first.status_code, 302)
        self.assertEqual(self.save('첫 수정', editor)['Location'], first['Location'])
        self.assertEqual(self.prep.manual_revisions.count(), 1)
        conflict = self.save('다른 수정', editor)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.context['body'], '다른 수정')
        from .manual_service import editor_context, MAX_BODY
        tab1 = self.client.get(self.edit)
        tab2 = self.client.get(self.edit)
        self.assertEqual(self.save('두 번째 수정', tab1).status_code, 302)
        stale = self.save('보존해야 할 탭2 입력', tab2)
        self.assertEqual(stale.status_code, 409)
        self.assertContains(stale, '보존해야 할 탭2 입력', status_code=409)
        self.assertEqual(self.prep.manual_revisions.count(), 2)
        self.assertEqual(self.save('두 번째 수정').status_code, 302)
        self.assertEqual(self.prep.manual_revisions.count(), 2)
        for invalid in ['', '   \n', '가'*(MAX_BODY+1)]:
            self.assertEqual(self.save(invalid).status_code, 400)
        revision = self.prep.manual_revisions.first()
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            revision.body = '덮어쓰기'; revision.save()
        self.assertEqual(self.client.get(first['Location']).context['revision'].body, '첫 수정')
        self.assertContains(self.client.get(self.url), first['Location'])
        self.assertIn('owner', __import__('django.core.signing', fromlist=['loads']).loads(editor_context(self.prep)['editor_token'], salt='senior-instructor-manual-editor-v1'))

    def test_original_v1_and_manual_v2_v3_approval_bytes_history_and_stale_tokens(self):
        import json
        from .approval_service import approval_token, material, material_hash
        original_material = material(self.prep, self.turn)
        original_hash = material_hash(original_material)
        original_token = approval_token(self.prep, self.turn)
        first = self.client.post(self.url+'approve/', {'approval_token': original_token})
        self.assertEqual(first.status_code, 302)
        approval1 = self.prep.approvals.get()
        archive = next(Path(self.tmp.name).rglob(str(approval1.pk)+'.json'))
        archive_bytes = archive.read_bytes()
        p2 = self.save('## 강사 수정 v2\n\n**직접 확인**')['Location']
        preview2 = self.client.get(p2)
        self.assertContains(preview2, '최종 승인')
        manual_token2 = preview2.context['approval_token']
        with patch('deploy.native_runner.generate', side_effect=AssertionError('No inference')), \
             patch('web.server.accounts.credentials.resolve_key', side_effect=AssertionError('No key')):
            second = self.client.post(self.url+'approve/', {'approval_token': manual_token2})
            self.assertEqual(second.status_code, 302)
            self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': manual_token2})['Location'], second['Location'])
            p3 = self.save('## 강사 수정 v3')['Location']
            self.assertTrue(self.client.get(self.url).context['has_unapproved_changes'])
            self.assertNotContains(self.client.get(p2), '<button type="submit">최종 승인</button>')
            token3 = self.client.get(p3).context['approval_token']
            self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': token3}).status_code, 302)
        self.assertFalse(self.client.get(self.url).context['has_unapproved_changes'])
        self.assertEqual(list(self.prep.approvals.order_by('version').values_list('version', flat=True)), [1,2,3])
        a2 = self.prep.approvals.get(version=2)
        self.assertEqual(a2.snapshot['content'], '## 강사 수정 v2\n\n**직접 확인**')
        self.assertEqual(a2.snapshot['human_source']['label'], '강사 수정본')
        self.assertEqual(a2.source_revision_id, self.client.get(p2).context['revision'].pk)
        approval1.refresh_from_db()
        self.assertEqual(approval1.snapshot, original_material)
        self.assertEqual(approval1.content_hash, original_hash)
        self.assertEqual(archive.read_bytes(), archive_bytes)
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': original_token})['Location'], first['Location'])
        self.assertContains(self.client.get(first['Location']), 'AI 원본')

    def test_unsaved_original_token_and_stale_manual_token_cannot_approve_after_save(self):
        token = self.client.get(self.url).context['approval_token']
        first_preview = self.client.get(self.save('첫 수정')['Location'])
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': token}).status_code, 409)
        manual_token = first_preview.context['approval_token']
        self.save('새 수정')
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': manual_token}).status_code, 409)
        self.assertFalse(self.prep.approvals.exists())
        self.assertFalse(self.client.get(self.url).context['approval_token'])
        self.assertContains(self.client.get(self.url), '강사 수정본')

    def test_pending_deletion_blocks_stale_editor_and_all_routes_then_purges_rows(self):
        from .manual_service import editor_context, save_revision
        from .approval_service import ApprovalError
        editor = self.client.get(self.edit)
        preview_url = self.save('삭제할 수정본', editor)['Location']
        token = self.client.get(preview_url).context['approval_token']
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': token}).status_code, 302)
        with patch('deploy.preparation_purge.purge', side_effect=OSError('synthetic')):
            self.assertEqual(self.client.post(self.url+'delete/', {'confirm_delete': 'yes'}).status_code, 503)
        with self.assertRaises(ApprovalError):
            editor_context(self.prep)  # Deliberately stale Python object.
        with self.assertRaises(ApprovalError):
            save_revision(self.user, self.prep.pk, editor.context['editor_token'], '삭제 후 저장')
        for url in [self.edit, preview_url]:
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.save('삭제 후 입력', editor).status_code, 404)
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': token}).status_code, 404)
        self.assertEqual(self.client.post(self.url+'delete/', {'confirm_delete': 'yes'}).status_code, 302)
        self.assertFalse(self.prep.manual_revisions.exists())
        self.assertFalse(self.prep.approvals.exists())
        self.assertFalse(self.prep.turns.exists())
        self.assertFalse((Path(self.tmp.name)/'users'/str(self.user.pk)/'approvals'/str(self.prep.pk)).exists())

    def test_saved_history_after_new_answer_running_and_corrupt_source_refuses_edit(self):
        first = self.save('과거 수정본')['Location']
        stale_editor = self.client.get(self.edit)
        old_token = self.client.get(first).context['approval_token']
        newer = PreparationTurn.objects.create(preparation=self.prep, request_id=uuid.uuid4(),
            user_text='새 요청', assistant_text='## 새 AI 원본', status='succeeded')
        self.assertEqual(self.client.get(self.edit).context['body'], newer.assistant_text)
        self.assertEqual(self.save('과거 탭 입력', stale_editor).status_code, 409)
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token': old_token}).status_code, 409)
        self.assertContains(self.client.get(self.url), first)
        self.assertFalse(self.client.get(first).context['approval_token'])
        pending = PreparationTurn.objects.create(preparation=self.prep, request_id=uuid.uuid4(), user_text='대기')
        self.assertEqual(self.client.get(self.edit).status_code, 409)
        pending.delete()
        self.save('새 원본 수정')
        self.prep.manual_revisions.filter(source_turn=newer).update(body='변조')
        self.assertEqual(self.client.get(self.edit).status_code, 409)

    def test_access_csrf_token_binding_ownership_and_user_delete_cascade(self):
        from django.test import Client
        editor = self.client.get(self.edit)
        preview = self.save('수정본')['Location']
        checked = Client(enforce_csrf_checks=True); checked.force_login(self.user)
        self.assertEqual(checked.post(self.edit, {'body': '수정', 'editor_token': editor.context['editor_token']}).status_code, 403)
        self.assertEqual(self.client.put(self.edit).status_code, 405)
        self.assertEqual(self.client.post(preview).status_code, 405)
        self.assertEqual(self.client.post(self.edit, {'body': '수정', 'editor_token': 'bad'}).status_code, 400)
        other = User.objects.create_user('manual-other@example.test', 'synthetic-password')
        self.client.force_login(other)
        for url in [self.edit, preview]:
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.save('다른 계정 수정', editor).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.edit).status_code, 302)
        self.user.delete()  # No PROTECT-induced fixture/customer deletion blocker.
        from .models import ManualRevision
        self.assertFalse(ManualRevision.objects.exists())

    def test_existing_request_budget_is_preserved_for_manual_documents(self):
        # Multipart editor text plus signed token stays below the existing128KiB request cap.
        self.assertEqual(self.save('가'*(120000//3+1)).status_code, 400)
        accepted = self.save('x'*120000)
        self.assertEqual(accepted.status_code, 302)
        revision = self.prep.manual_revisions.get()
        self.assertEqual(len(revision.body.encode('utf-8')), 120000)

    def test_purge_tombstone_alone_blocks_even_duplicate_manual_approval(self):
        from django.utils import timezone
        from .approval_service import approve_latest, ApprovalError
        preview = self.client.get(self.save('지울 문서')['Location'])
        token = preview.context['approval_token']
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token':token}).status_code,302)
        Preparation.objects.filter(pk=self.prep.pk).update(purged_at=timezone.now())
        self.assertEqual(self.client.get(self.edit).status_code,404)
        self.assertEqual(self.client.post(self.url+'approve/', {'approval_token':token}).status_code,404)
        with self.assertRaises(ApprovalError):
            approve_latest(self.user,self.prep.pk,token)

    def test_native_textarea_transport_line_endings_do_not_create_unchanged_copy(self):
        self.assertEqual(self.save(self.original.replace('\n', '\r\n')).status_code, 302)
        self.assertEqual(self.prep.manual_revisions.count(), 0)

    def test_concurrent_manual_approval_and_cas_save_are_serialized(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        from .manual_service import save_revision
        from .approval_service import approve_latest, ApprovalError
        token = self.client.get(self.edit).context['editor_token']
        barrier = Barrier(2)
        def save(body):
            try:
                user = User.objects.get(pk=self.user.pk)
                barrier.wait(timeout=15)
                try:
                    return str(save_revision(user, self.prep.pk, token, body).pk)
                except ApprovalError as exc:
                    return exc.status
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as workers:
            futures = [workers.submit(save, body) for body in ['탭 A', '탭 B']]
            values = [future.result(timeout=30) for future in futures]
        self.assertEqual(sum(v == 409 for v in values), 1)
        self.assertEqual(self.prep.manual_revisions.count(), 1)
        revision = self.prep.manual_revisions.get()
        from django.urls import reverse
        preview = self.client.get(reverse('member_manual_preview', args=[self.prep.pk, revision.pk]))
        token = preview.context['approval_token']; barrier = Barrier(2)
        def approve():
            try:
                user = User.objects.get(pk=self.user.pk)
                barrier.wait(timeout=15)
                return approve_latest(user, self.prep.pk, token).pk
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as workers:
            futures = [workers.submit(approve) for _ in range(2)]
            ids = [future.result(timeout=30) for future in futures]
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(self.prep.approvals.count(), 1)
        self.assertEqual(len(list(Path(self.tmp.name).rglob(str(ids[0])+'.json'))), 1)

    def test_real_native_store_edit_approval_do_not_mutate_transcript_and_purge_cleanly(self):
        from .manual_edit_fixture import native_document
        from deploy import native_history
        prep, turn = native_document(self.user, Path(self.tmp.name), self.original)
        url = f'/prepare/{prep.pk}/'
        store = Path(self.tmp.name)/'users'/str(self.user.pk)/'hermes'/str(prep.hermes_session_id)/'state.db'
        before = store.read_bytes()
        editor = self.client.get(url+'edit/')
        self.assertEqual(editor.context['body'], self.original)
        with patch('deploy.native_runner.generate', side_effect=AssertionError('No inference')), \
             patch('web.server.accounts.native_sessions.resolve_key', side_effect=AssertionError('No key')):
            response = self.client.post(url+'edit/', {'body': '## 네이티브 강사 수정', 'editor_token': editor.context['editor_token']})
            self.assertEqual(response.status_code, 302)
            preview = self.client.get(response['Location'])
            self.assertEqual(self.client.post(url+'approve/', {'approval_token': preview.context['approval_token']}).status_code, 302)
        self.assertEqual(store.read_bytes(), before)
        turn.refresh_from_db()
        self.assertEqual((turn.user_text,turn.assistant_text), ('',''))
        self.assertEqual(prep.approvals.get().snapshot['content'], '## 네이티브 강사 수정')
        history = native_history.read(Path(self.tmp.name), str(self.user.pk), str(prep.pk), str(prep.hermes_session_id))
        self.assertEqual(history['history'][-1]['content'], self.original)
        self.assertEqual(self.client.post(url+'delete/', {'confirm_delete':'yes'}).status_code, 302)
        self.assertFalse(store.exists())
        self.assertFalse(prep.manual_revisions.exists())
        self.assertFalse(prep.approvals.exists())

    def test_explicit_save_safe_preview_reload_preserves_original_without_key_or_model(self):
        with patch('deploy.native_runner.generate', side_effect=AssertionError('No inference')), \
             patch('web.server.accounts.credentials.resolve_key', side_effect=AssertionError('No key')):
            editor = self.client.get(self.edit)
            self.assertEqual(editor.status_code, 200)
            self.assertEqual(editor.context['body'], self.original)
            self.assertContains(editor, '강의안 내용')
            self.assertContains(editor, '수정본 저장')
            self.assertFalse(self.prep.approvals.exists())
            body = '## 강사 편집\n\n**확인**\n<script>alert(1)</script>\n[위험](javascript:alert(1))'
            response = self.save(body, editor)
            self.assertEqual(response.status_code, 302)
            preview = self.client.get(response['Location'])
            self.assertContains(preview, '강사 수정본')
            self.assertContains(preview, '<strong>확인</strong>')
            self.assertNotContains(preview, '<script>alert(1)</script>')
            self.assertNotContains(preview, 'href="javascript:')
            self.assertEqual(self.client.get(self.edit).context['body'], body)
            self.turn.refresh_from_db()
            self.assertEqual(self.turn.assistant_text, self.original)
            self.assertEqual(self.prep.turns.count(), 1)
            self.assertFalse(self.prep.approvals.exists())
