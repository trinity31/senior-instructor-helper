"""HTTPS reverse-proxy acceptance using disposable test data only."""
from django.test import Client, TestCase, override_settings


@override_settings(
    PRODUCTION=True, SITE_URL="https://seniors.trinityai.cloud",
    ALLOWED_HOSTS=["seniors.trinityai.cloud"],
    CSRF_TRUSTED_ORIGINS=["https://seniors.trinityai.cloud"],
    SESSION_COOKIE_SECURE=True, CSRF_COOKIE_SECURE=True,
    SECURE_SSL_REDIRECT=True, SECURE_HSTS_SECONDS=31536000,
)
class PublicHTTPSTests(TestCase):
    def test_forwarded_https_has_no_redirect_loop(self):
        response = self.client.get('/accounts/login/', HTTP_HOST='seniors.trinityai.cloud', HTTP_X_FORWARDED_PROTO='https')
        self.assertEqual(response.status_code, 200)
        cookie = response.cookies['senior_instructor_csrftoken']
        self.assertTrue(cookie['secure'])
        self.assertTrue(cookie['httponly'])
        self.assertFalse(cookie['domain'])

    def test_plain_backend_http_redirects_to_https(self):
        response = self.client.get('/accounts/login/', HTTP_HOST='seniors.trinityai.cloud')
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response['Location'], 'https://seniors.trinityai.cloud/accounts/login/')

    def test_untrusted_origin_still_rejected(self):
        client = Client(enforce_csrf_checks=True)
        response = client.get('/accounts/login/', HTTP_HOST='seniors.trinityai.cloud', HTTP_X_FORWARDED_PROTO='https')
        token = response.cookies['senior_instructor_csrftoken'].value
        response = client.post('/accounts/login/', {}, HTTP_HOST='seniors.trinityai.cloud', HTTP_X_FORWARDED_PROTO='https', HTTP_ORIGIN='https://untrusted.example', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 403)
