"""Explicitly approved password-only signup; keep email ownership unverified."""
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from allauth.account.models import EmailAddress
from .models import User


@override_settings(ACCOUNT_EMAIL_VERIFICATION='none', AUTH_MAIL_READY=False)
class PasswordOnlySignupTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_signup_without_smtp_logs_in_and_does_not_verify_email(self):
        response = self.client.post('/accounts/signup/', {
            'email': 'password-only@example.test',
            'password1': 'test-password-123', 'password2': 'test-password-123',
        })
        self.assertRedirects(response, '/home/')
        user = User.objects.get()
        self.assertTrue(user.check_password('test-password-123'))
        self.assertEqual(str(user.pk), self.client.session['_auth_user_id'])
        self.assertFalse(EmailAddress.objects.get(user=user).verified)
        self.assertEqual(len(mail.outbox), 0)
        home = self.client.get('/home/')
        self.assertNotContains(home, '이메일 인증을 마친')
        self.assertNotContains(home, '회원가입·확인 메일 재발송')
        self.client.post('/accounts/logout/')
        self.assertNotIn('_auth_user_id', self.client.session)
        response = self.client.post('/accounts/login/', {'login': user.email, 'password': 'test-password-123'})
        self.assertRedirects(response, '/home/')

    def test_reset_stays_fail_closed_without_mail(self):
        self.client.post('/accounts/password/reset/', {'email': 'unknown@example.test'})
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(User.objects.exists())

    def test_signup_copy_matches_password_only_mode(self):
        self.assertNotContains(self.client.get('/accounts/signup/'), '메일 확인을 마쳐야 로그인할 수 있습니다')
        self.assertNotContains(self.client.get('/'), '받은 메일에서 소유권 확인')
        self.assertNotContains(self.client.get('/accounts/login/'), '인증한 이메일')

    def test_duplicate_email_cannot_replace_account(self):
        data = {'email': 'same@example.test', 'password1': 'first-password-123', 'password2': 'first-password-123'}
        self.assertRedirects(self.client.post('/accounts/signup/', data), '/home/')
        original_id = User.objects.get().pk
        self.client.post('/accounts/logout/')
        response = self.client.post('/accounts/signup/', {**data, 'email': 'SAME@EXAMPLE.TEST',
                                    'password1': 'different-password-123', 'password2': 'different-password-123'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.count(), 1)
        user = User.objects.get()
        self.assertEqual(user.pk, original_id)
        self.assertTrue(user.check_password('first-password-123'))
        self.assertFalse(user.check_password('different-password-123'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_short_password_rejected(self):
        response = self.client.post('/accounts/signup/', {
            'email': 'short@example.test', 'password1': '1234567', 'password2': '1234567',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.exists())
