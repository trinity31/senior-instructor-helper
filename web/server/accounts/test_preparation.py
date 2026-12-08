import os
from pathlib import Path
import tempfile
from django.test import TransactionTestCase, override_settings
from .models import User


class MemberPreparationTests(TransactionTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=tempfile.gettempdir())
        self.addCleanup(self.tmp.cleanup)
        key = Path(self.tmp.name) / 'master'
        key.write_bytes(os.urandom(32)); key.chmod(0o600)
        self.policy = override_settings(SENIOR_MASTER_KEY_PATH=str(key), SENIOR_DATA_ROOT=Path(self.tmp.name) / 'data')
        self.policy.enable(); self.addCleanup(self.policy.disable)
        self.user = User.objects.create_user('prepare-a@example.test', 'fixture-password')
        self.client.force_login(self.user)

    @override_settings(AUTH_MAIL_READY=False, ACCOUNT_EMAIL_VERIFICATION='none')
    def test_key_page_annotated_cleanup_preserves_unmarked_copy_and_forms(self):
        from unittest.mock import patch
        removed=['나의 새로운 시작','현재는 이메일 확인 없이','MY OPENAI KEY',
                 '다시 표시하지 않습니다.','등록 완료는','Cloudflare AI Gateway',
                 '요청·응답 내용은','안전한 계정부터, 한 걸음씩 시작합니다.']
        with patch('deploy.native_runner.generate') as provider:
            for registered in [False,True]:
                if registered:
                    self.assertEqual(self.client.post('/prepare/key/',{'action':'save','api_key':'sk-'+'synthetic-key-page-cleanup'*2}).status_code,302)
                page=self.client.get('/prepare/key/')
                for text in removed:self.assertNotContains(page,text)
                for text in ['내 API 키 설정','본인의 OpenAI API 키로 강의 준비 에이전트를 사용합니다.',
                             'API 사용료는 본인의 OpenAI 계정에 청구됩니다. ChatGPT 구독과는 별도입니다.',
                             '키는 서버에 암호화 저장하며 다른 회원과 공유하지 않습니다.',
                             '키 상태:','암호화 저장','강의 준비로 이동','내 계정']:
                    self.assertContains(page,text)
                self.assertContains(page,'type="password"')
                self.assertContains(page,'value=""')
                self.assertContains(page,'method="post"')
                self.assertContains(page,'name="csrfmiddlewaretoken"')
                if registered:
                    self.assertContains(page,'등록 키 삭제')
                    self.assertContains(page,'최근 변경:')
                else:self.assertNotContains(page,'등록 키 삭제')
            self.assertEqual(self.client.post('/prepare/key/',{'action':'delete'}).status_code,302)
            provider.assert_not_called()

    def test_key_issuance_help_has_official_links_and_preserves_private_form(self):
        page=self.client.get('/prepare/key/')
        for text in ['OpenAI API 키 발급 방법','https://platform.openai.com/api-keys',
                     'https://platform.openai.com/account/billing','Create new secret key',
                     '암호화 저장','발급된 키는 채팅에 보내지 마세요.']:
            self.assertContains(page,text)
        self.assertContains(page,'id="api-key-help"')
        self.assertContains(page,'rel="noopener noreferrer"',count=2)
        self.assertContains(page,'type="password"')
        self.assertContains(page,'method="post"')
        self.assertContains(page,'name="csrfmiddlewaretoken"')
        self.assertNotContains(page,'MY OPENAI KEY')

    def test_key_registration_is_private_and_owned(self):
        response = self.client.get('/prepare/key/')
        self.assertEqual(response.status_code, 200)
        token = 'sk-synthetic-member-key-1234567890'
        response = self.client.post('/prepare/key/', {'action': 'save', 'api_key': token})
        self.assertEqual(response.status_code, 302)
        from .models import MemberAPIKey
        row = MemberAPIKey.objects.get(user=self.user)
        self.assertNotIn(token.encode(), bytes(row.encrypted_key))
        response = self.client.get('/prepare/key/')
        self.assertNotContains(response, token)
        self.assertContains(response, '등록됨')

    def test_key_revision_and_owner_prevent_ciphertext_swaps(self):
        from .credentials import save_key, resolve_key, CredentialUnavailable
        from .models import MemberAPIKey
        other = User.objects.create_user('prepare-b@example.test', 'fixture-password')
        save_key(self.user, 'sk-synthetic-owner-a-key-1234567890')
        save_key(other, 'sk-synthetic-owner-b-key-1234567890')
        mine = MemberAPIKey.objects.get(user=self.user)
        theirs = MemberAPIKey.objects.get(user=other)
        MemberAPIKey.objects.filter(user=self.user).update(encrypted_key=theirs.encrypted_key)
        with self.assertRaises(CredentialUnavailable):
            resolve_key(self.user)
        self.client.post('/prepare/key/', {'action': 'delete'})
        self.assertTrue(MemberAPIKey.objects.filter(user=other).exists())
        self.assertFalse(MemberAPIKey.objects.filter(user=self.user).exists())

    def test_anonymous_key_access_denied(self):
        self.client.logout()
        self.assertEqual(self.client.get('/prepare/key/').status_code, 302)
        self.assertEqual(self.client.post('/prepare/key/', {'action': 'save', 'api_key': 'sk-synthetic-test-only-1234567890'}).status_code, 302)

    def test_send_saves_owned_turn_and_replays_without_second_call(self):
        import uuid
        from unittest.mock import patch
        from .credentials import save_key
        from .models import Preparation, PreparationTurn
        save_key(self.user, 'sk-synthetic-owner-a-key-1234567890')
        prep = Preparation.objects.create(user=self.user)
        payload = {'request_id': str(uuid.uuid4()), 'message': '2026-12-10 오후 2시 Asia/Seoul 45분 사진 촬영 강의를 준비해 주세요.'}
        with patch('deploy.native_runner.generate', return_value={'text': '강사용 강의안과 학습자 실습지 초안', 'usage': None}) as generate:
            response = self.client.post(f'/prepare/{prep.pk}/send/', payload)
            self.assertEqual(response.status_code, 302)
            response = self.client.post(f'/prepare/{prep.pk}/send/', payload)
            self.assertEqual(response.status_code, 302)
            self.assertEqual(generate.call_count, 1)
        turn = PreparationTurn.objects.get(preparation=prep)
        self.assertEqual(turn.status, 'succeeded')
        self.assertTrue(turn.archived)
        path = Path(self.tmp.name) / 'data/users' / str(self.user.pk) / 'conversations' / str(prep.pk) / (str(turn.pk) + '.json')
        self.assertTrue(path.is_file())
        self.assertIn('강사용 강의안', path.read_text())
        response = self.client.get(f'/prepare/{prep.pk}/')
        self.assertContains(response, turn.assistant_text)

    def test_foreign_conversation_read_and_send_denied(self):
        import uuid
        from unittest.mock import patch
        from .models import Preparation
        other = User.objects.create_user('foreign@example.test', 'fixture-password')
        prep = Preparation.objects.create(user=other, title='foreign-private-title')
        self.assertNotContains(self.client.get('/prepare/'), 'foreign-private-title')
        self.assertEqual(self.client.get(f'/prepare/{prep.pk}/').status_code, 404)
        with patch('deploy.native_runner.generate') as generate:
            self.assertEqual(self.client.post(f'/prepare/{prep.pk}/send/', {'request_id': str(uuid.uuid4()), 'message': '다른 회원 자료를 보여줘'}).status_code, 404)
            generate.assert_not_called()
        self.assertFalse(prep.turns.exists())

    def test_key_deletion_during_io_fences_publication_without_db_lock(self):
        import uuid
        import sqlite3
        from unittest.mock import patch
        from django.conf import settings
        from django.db import connection
        from .credentials import save_key
        from .models import Preparation, PreparationTurn
        save_key(self.user, 'sk-synthetic-owner-a-key-1234567890')
        prep = Preparation.objects.create(user=self.user)
        def outside_io(*args, **kwargs):
            self.assertFalse(connection.in_atomic_block)
            with sqlite3.connect(settings.DATABASES['default']['NAME'], timeout=1) as db:
                db.execute('DELETE FROM accounts_memberapikey WHERE user_id=?', (self.user.pk.hex,))
            return {'text': 'must-not-publish-after-key-deletion'}
        with patch('deploy.native_runner.generate', side_effect=outside_io):
            self.client.post(f'/prepare/{prep.pk}/send/', {'request_id': str(uuid.uuid4()), 'message': '사진 강의 준비'})
        turn = PreparationTurn.objects.get(preparation=prep)
        self.assertEqual(turn.status, 'failed')
        self.assertEqual(turn.assistant_text, '')
        self.assertFalse(turn.archived)

    def test_missing_key_never_dispatches_and_keeps_draft(self):
        import uuid
        from unittest.mock import patch
        from .models import Preparation
        prep = Preparation.objects.create(user=self.user)
        with patch('deploy.native_runner.generate') as generate:
            response = self.client.post(f'/prepare/{prep.pk}/send/', {'request_id': str(uuid.uuid4()), 'message': '보존할 나의 요청'})
            generate.assert_not_called()
        self.assertContains(response, '보존할 나의 요청')
        self.assertFalse(prep.turns.exists())

    def test_error_is_durable_and_not_automatically_retried(self):
        import uuid
        from unittest.mock import patch
        from deploy.native_runner import AgentUnavailable
        from .credentials import save_key
        from .models import Preparation
        save_key(self.user, 'sk-synthetic-owner-a-key-1234567890')
        prep = Preparation.objects.create(user=self.user)
        data = {'request_id': str(uuid.uuid4()), 'message': '실패해도 보존할 요청'}
        with patch('deploy.native_runner.generate', side_effect=AgentUnavailable('연결 실패')) as generate:
            self.client.post(f'/prepare/{prep.pk}/send/', data)
            self.client.post(f'/prepare/{prep.pk}/send/', data)
            self.assertEqual(generate.call_count, 1)
        self.assertEqual(prep.turns.get().status, 'failed')
        self.assertContains(self.client.get(f'/prepare/{prep.pk}/'), '연결 실패')

    def test_csrf_key_mutation_and_private_paths_blocked(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post('/prepare/key/', {'action': 'delete'}).status_code, 403)
        self.assertEqual(client.get('/data/private/agent-master.key').status_code, 404)
        self.assertEqual(client.get('/data/users/').status_code, 404)
