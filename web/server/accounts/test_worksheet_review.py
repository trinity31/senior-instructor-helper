"""Focused worksheet review API regression using only an isolated synthetic DB."""
from unittest.mock import patch
from django.test import TransactionTestCase
from .models import User


class WorksheetRewritePayloadTests(TransactionTestCase):
    def test_array_and_null_rewrite_payloads_return_400_without_provider(self):
        user=User.objects.create_user('worksheet-payload@example.test','synthetic-password')
        self.client.force_login(user)
        created=self.client.post('/worksheets/',{'title':'합성 입력 검증'})
        self.assertEqual(created.status_code,302)
        url=created['Location'].removesuffix('edit/')+'rewrite/'
        with patch('deploy.native_runner.generate') as provider:
            for payload in ['[]','null']:
                with self.subTest(payload=payload):
                    response=self.client.post(url,data=payload,content_type='application/json')
                    self.assertEqual(response.status_code,400)
            provider.assert_not_called()
