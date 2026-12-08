"""Read-only response polling: owner-only, no provider dispatch."""
import uuid
from unittest.mock import patch
from django.test import TestCase
from .models import User, Preparation, PreparationTurn


class PreparationPollingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('poll-owner@example.test', 'synthetic-password')
        self.other = User.objects.create_user('poll-other@example.test', 'synthetic-password')
        self.preparation = Preparation.objects.create(user=self.user)
        self.turn = PreparationTurn.objects.create(preparation=self.preparation,
            request_id=uuid.uuid4(), user_text='합성 준비 요청', status='running')
        self.url = f'/prepare/{self.preparation.pk}/status/'
        self.client.force_login(self.user)

    def test_status_is_read_only_and_never_dispatches_model(self):
        with patch('deploy.native_runner.generate') as generate:
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json()['running'])
            self.assertIn('자동으로 표시', response.json()['html'])
            self.assertNotIn('페이지를 다시 열어', response.json()['html'])
            generate.assert_not_called()
        self.turn.refresh_from_db()
        self.assertEqual(self.turn.status, 'running')
        self.assertEqual(self.preparation.turns.count(), 1)
        self.assertIn('no-store', response['Cache-Control'])

    def test_completed_and_failed_statuses_are_safely_rendered(self):
        self.turn.status = 'succeeded'
        self.turn.assistant_text = '완성된 초안 <script>alert(1)</script>'
        self.turn.save(update_fields=['status', 'assistant_text'])
        data = self.client.get(self.url).json()
        self.assertFalse(data['running'])
        self.assertFalse(data['failed'])
        self.assertIn('완성된 초안', data['html'])
        self.assertIn('&lt;script&gt;', data['html'])
        self.assertNotIn('<script>', data['html'])
        self.turn.status = 'failed'; self.turn.error = '합성 연결 실패'
        self.turn.save(update_fields=['status', 'error'])
        data = self.client.get(self.url).json()
        self.assertTrue(data['failed'])
        self.assertIn('합성 연결 실패', data['html'])

    def test_anonymous_foreign_and_mutation_denied(self):
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.client.force_login(self.other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 404)
        self.assertNotContains(response, '합성 준비 요청', status_code=404)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_detail_has_external_polling_script_and_scoped_csp(self):
        response = self.client.get(f'/prepare/{self.preparation.pk}/')
        self.assertContains(response, 'data-running="true"')
        self.assertContains(response, '/static/preparation.js')
        self.assertIn("script-src 'self'", response['Content-Security-Policy'])
        login = self.client.get('/accounts/login/')
        self.assertIn("script-src 'none'", login['Content-Security-Policy'])
        asset = self.client.get('/static/preparation.js')
        self.assertEqual(asset.status_code, 200)
