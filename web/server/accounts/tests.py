import re
import uuid
from urllib.parse import urlsplit
from unittest.mock import patch
from django.test import TestCase, Client, override_settings
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError, transaction
from allauth.account.models import EmailAddress
from .models import User

PASSWORD = '  simple password  '

class AuthTests(TestCase):
    def setUp(self):
        cache.clear()

    def signup(self, email='person@example.test'):
        return self.client.post('/accounts/signup/', {'email': email, 'password1': PASSWORD, 'password2': PASSWORD})

    def verified_user(self):
        user = User.objects.create_user('member@example.test', PASSWORD)
        EmailAddress.objects.create(user=user, email=user.email, primary=True, verified=True)
        return user

    @override_settings(AUTH_MAIL_READY=False, ACCOUNT_EMAIL_VERIFICATION='none')
    def test_common_chrome_removed_from_all_templates_and_core_pages(self):
        from pathlib import Path
        from django.conf import settings
        from .models import Preparation,Worksheet
        removed=['나의 새로운 시작','현재는 이메일 확인 없이 가입·로그인할 수 있습니다.',
                 '안전한 계정부터, 한 걸음씩 시작합니다.']
        templates=list((Path(settings.BASE_DIR)/'web/templates').rglob('*.html'))
        self.assertTrue(templates)
        for template in templates:
            for text in removed:self.assertNotIn(text,template.read_text(),str(template.relative_to(settings.BASE_DIR)))
        for path in ['/','/accounts/login/','/accounts/signup/']:
            page=Client().get(path)
            for text in removed:self.assertNotContains(page,text)
        user=self.verified_user();self.client.force_login(user)
        prep=Preparation.objects.create(user=user,title='합성 강의')
        sheet=Worksheet.objects.create(owner=user,title='합성 그림 실습지')
        for path in ['/home/','/prepare/','/prepare/new/','/prepare/key/','/worksheets/','/worksheets/new/',
                     f'/prepare/{prep.pk}/',f'/worksheets/{sheet.pk}/edit/',f'/worksheets/{sheet.pk}/preview/']:
            page=self.client.get(path)
            for text in removed:self.assertNotContains(page,text)
        self.assertContains(self.client.get('/worksheets/'),'새 그림 실습지 만들기')
        self.assertEqual(self.client.session['_auth_user_id'],str(user.pk))

    @override_settings(AUTH_MAIL_READY=False, ACCOUNT_EMAIL_VERIFICATION='none')
    def test_home_annotated_cleanup_is_scoped_and_keeps_account_actions(self):
        user=self.verified_user();self.client.force_login(user)
        response=self.client.get('/home/')
        for removed in ['나의 새로운 시작','현재는 이메일 확인 없이','MY ACCOUNT',
                        '이메일과 비밀번호로 로그인한 나의 계정입니다.',
                        '고유 계정 ID','UUID',str(user.pk),'본인의 API 키로 다음 강의를 준비하고',
                        '안전한 계정부터, 한 걸음씩 시작합니다.']:
            self.assertNotContains(response,removed)
        for retained in ['시니어 강사','로그인되었습니다',user.email,'강의 준비 시작','내 API 키 설정','안전하게 로그아웃']:
            self.assertContains(response,retained)
        self.assertEqual(self.client.session['_auth_user_id'],str(user.pk))
        self.assertContains(response,'action="/accounts/logout/"')
        self.assertContains(response,'name="csrfmiddlewaretoken"')
        # The later global cleanup also removes identical chrome on other pages.
        for page in [Client().get('/accounts/login/'),self.client.get('/worksheets/')]:
            self.assertNotContains(page,'나의 새로운 시작')
            self.assertNotContains(page,'현재는 이메일 확인 없이')
            self.assertNotContains(page,'안전한 계정부터, 한 걸음씩 시작합니다.')

    def test_home_requires_login_and_landing_is_korean(self):
        self.assertRedirects(self.client.get('/home/'), '/accounts/login/?next=/home/')
        self.assertContains(self.client.get('/'), '이메일')
        user = self.verified_user()
        self.client.force_login(user)
        response = self.client.get('/home/')
        self.assertNotContains(response, str(user.pk))
        self.assertContains(response, user.email)
        self.assertContains(response, '강의 준비 시작')
        self.assertContains(response, '내 API 키 설정')
        self.assertNotContains(response, '시간 검증·PDF는 아직 제공하지 않습니다.')
        self.assertEqual(self.client.session['_auth_user_id'],str(user.pk))
        self.assertNotContains(response, '<textarea')

    def test_signup_confirmation_post_then_private_uuid_and_logout(self):
        response = self.signup('Person@Example.test')
        self.assertEqual(response.status_code, 302)
        user = User.objects.get()
        self.assertIsInstance(user.pk, uuid.UUID)
        self.assertEqual(user.email, 'person@example.test')
        self.assertTrue(user.check_password(PASSWORD))
        self.assertFalse(user.check_password(PASSWORD.strip()))
        self.assertTrue(user.password.startswith('pbkdf2_sha256$'))
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertFalse(EmailAddress.objects.get().verified)
        link = re.search(r'http://127\.0\.0\.1:8784/accounts/confirm-email/[^\s]+', mail.outbox[0].body).group()
        self.client.get(urlsplit(link).path)
        self.assertFalse(EmailAddress.objects.get().verified)
        self.client.post(urlsplit(link).path)
        self.assertTrue(EmailAddress.objects.get().verified)
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))
        self.client.get('/accounts/logout/')
        self.assertIn('_auth_user_id', self.client.session)
        self.client.post('/accounts/logout/')
        self.assertNotIn('_auth_user_id', self.client.session)

    @override_settings(AUTH_MAIL_READY=False)
    def test_missing_mail_fails_closed_with_korean_notice(self):
        self.assertContains(self.client.get('/accounts/signup/'), '메일 발송을 사용할 수 없습니다')
        self.assertContains(self.signup(), '메일 발송을 사용할 수 없습니다')
        self.assertFalse(User.objects.exists())
        self.assertContains(self.client.post('/accounts/password/reset/', {'email': 'any@example.test'}), '메일 발송을 사용할 수 없습니다')
        self.assertEqual(len(mail.outbox), 0)

    def test_unverified_login_denied_and_resends_with_cooldown(self):
        user = User.objects.create_user('waiting@example.test', PASSWORD)
        EmailAddress.objects.create(user=user, email=user.email, verified=False, primary=True)
        data = {'login': user.email, 'password': PASSWORD}
        self.client.post('/accounts/login/', data)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(len(mail.outbox), 1)
        self.client.post('/accounts/login/', data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertRedirects(self.client.get('/home/'), '/accounts/login/?next=/home/')

    def test_duplicate_email_case_and_database_constraint(self):
        self.verified_user()
        response = self.signup('MEMBER@EXAMPLE.TEST')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(User.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user('MEMBER@example.test', PASSWORD)
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.bulk_create([User(email='MEMBER@EXAMPLE.TEST')])

    def test_csrf_required_for_mutations(self):
        client = Client(enforce_csrf_checks=True)
        for path in ['/accounts/signup/', '/accounts/login/', '/accounts/logout/', '/accounts/password/reset/']:
            self.assertEqual(client.post(path, {}).status_code, 403, path)
        self.signup()
        key_path = urlsplit(re.search(r'http://127\.0\.0\.1:8784/accounts/confirm-email/[^\s]+', mail.outbox[0].body).group()).path
        self.assertEqual(client.post(key_path).status_code, 403)
        self.assertFalse(EmailAddress.objects.get().verified)

    def test_unsafe_next_ignored_and_login_is_email_only(self):
        user = self.verified_user()
        for target in ['https://evil.example/path', '//evil.example/path', 'http://testserver/home/']:
            self.client.logout()
            response = self.client.post('/accounts/login/?next=' + target, {'login': user.email.upper(), 'password': PASSWORD})
            self.assertRedirects(response, '/home/')
        self.assertEqual(self.client.get('/admin/').status_code, 404)
        self.assertNotIn('username', self.client.get('/accounts/signup/').content.decode())

    def test_reset_known_unknown_have_generic_response_and_trusted_link(self):
        user = self.verified_user()
        response = self.client.post('/accounts/password/reset/', {'email': user.email}, HTTP_HOST='localhost')
        unknown = self.client.post('/accounts/password/reset/', {'email': 'nobody@example.test'})
        self.assertEqual(response.status_code, unknown.status_code)
        self.assertEqual(response.url, unknown.url)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('http://127.0.0.1:8784/accounts/password/reset/key/', mail.outbox[0].body)
        self.assertNotIn('http://localhost/', mail.outbox[0].body)

    def reset_link(self):
        self.client.post('/accounts/password/reset/', {'email': 'member@example.test'})
        return urlsplit(re.search(r'http://127\.0\.0\.1:8784/accounts/password/reset/key/[^\s]+', mail.outbox[-1].body).group()).path

    def test_reset_single_use_old_password_fails_and_no_auto_login(self):
        user = self.verified_user()
        path = self.reset_link()
        response = self.client.get(path)
        self.assertEqual(response.status_code, 302)
        form_path = response.url
        self.assertNotIn(path, self.client.get(form_path).content.decode())
        changed = self.client.post(form_path, {'password1': 'newpassword', 'password2': 'newpassword'})
        self.assertEqual(changed.status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.check_password('newpassword'))
        self.assertFalse(user.check_password(PASSWORD))
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertContains(Client().get(path), '이미 사용되었습니다')
        self.client.post('/accounts/login/', {'login': user.email, 'password': PASSWORD})
        self.assertNotIn('_auth_user_id', self.client.session)
        self.client.post('/accounts/login/', {'login': user.email, 'password': 'newpassword'})
        self.assertIn('_auth_user_id', self.client.session)

    def test_expired_reset_token_rejected(self):
        from datetime import datetime, timedelta
        from allauth.account.forms import default_token_generator
        self.verified_user()
        path = self.reset_link()
        with patch.object(default_token_generator, '_now', return_value=datetime.now() + timedelta(hours=2)):
            self.assertContains(self.client.get(path), '만료되었거나')

    def test_minimum_eight_characters_without_composition_rules(self):
        data = {'email': 'short@example.test', 'password1': '1234567', 'password2': '1234567'}
        self.assertEqual(self.client.post('/accounts/signup/', data).status_code, 200)
        self.assertFalse(User.objects.exists())
        data.update(password1='12345678', password2='12345678')
        self.assertEqual(self.client.post('/accounts/signup/', data).status_code, 302)
        self.assertTrue(User.objects.get().check_password('12345678'))

    def test_login_rate_limit_uses_shared_database_cache(self):
        from django.conf import settings
        self.assertEqual(settings.CACHES['default']['BACKEND'], 'django.core.cache.backends.db.DatabaseCache')
        statuses = [self.client.post('/accounts/login/', {'login': 'missing@example.test', 'password': 'wrong-password'}).status_code for _ in range(35)]
        self.assertIn(429, statuses)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_smtp_failure_safe_and_rolls_back_signup(self):
        from smtplib import SMTPException
        with patch('django.core.mail.backends.locmem.EmailBackend.send_messages', side_effect=SMTPException('sensitive-provider-detail')):
            response = self.signup()
        self.assertContains(response, '메일 발송을 사용할 수 없습니다', status_code=503)
        self.assertFalse(User.objects.exists())

    def test_css_is_available_and_private_paths_are_not_served(self):
        response = self.client.get('/static/auth.css')
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/css', response['Content-Type'])
        self.assertTrue(b''.join(response.streaming_content))
        for path in ('/.env', '/data/db/auth.sqlite3', '/static/../.env', '/admin/', '/api/agent/'):
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_auth_responses_disable_caching_and_framing(self):
        response = self.client.get('/accounts/login/')
        self.assertIn('no-store', response.get('Cache-Control', ''))
        self.assertEqual(response.get('X-Frame-Options'), 'DENY')
        self.assertIn("frame-ancestors 'none'", response.get('Content-Security-Policy', ''))

    def test_local_cookie_names_and_flags(self):
        user = self.verified_user()
        response = self.client.post('/accounts/login/', {'login': user.email, 'password': PASSWORD})
        cookie = response.cookies['senior_instructor_sessionid']
        self.assertEqual(cookie['path'], '/')
        self.assertFalse(cookie['secure'])  # Loopback SSH preview; production uses Secure.
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')
        csrf = self.client.get('/accounts/logout/').cookies['senior_instructor_csrftoken']
        self.assertEqual(csrf['path'], '/')
        self.assertTrue(csrf['httponly'])

