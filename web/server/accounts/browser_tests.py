"""Real Chromium journeys using disposable HTTP/SQLite and a test mail outbox.
No real email delivery and no writes to the service member database.
"""
from contextlib import asynccontextmanager
from pathlib import Path
import json
import re
import secrets
from django.core import mail
from django.core.cache import cache
from django.test import LiveServerTestCase, override_settings
from playwright.async_api import async_playwright, expect
from allauth.account.models import EmailAddress
from .models import User

EVIDENCE = Path(__file__).resolve().parents[3] / "evidence/auth-browser"


class BrowserAuthTests(LiveServerTestCase):
    host = "127.0.0.1"

    def setUp(self):
        cache.clear()
        self.policy = override_settings(SITE_URL=self.live_server_url, CSRF_TRUSTED_ORIGINS=[self.live_server_url])
        self.policy.enable()
        self.addCleanup(self.policy.disable)
        EVIDENCE.mkdir(parents=True, exist_ok=True)

    @asynccontextmanager
    async def browser_page(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            context = await browser.new_context(viewport={"width": 1280, "height": 900})
            self.context = context
            self.page = await context.new_page()
            self.errors = []
            self.page.on("pageerror", lambda error: self.errors.append(str(error)))
            try:
                yield self.page
            finally:
                await context.close()
                await browser.close()

    async def login(self, email, password):
        await self.page.goto(self.live_server_url + "/accounts/login/")
        await self.page.locator('[name="login"]').fill(email)
        await self.page.locator('[name="password"]').fill(password)
        await self.page.get_by_role("button", name="로그인", exact=True).click()

    async def assert_no_overflow(self):
        self.assertTrue(await self.page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))

    async def test_real_signup_confirm_logout_reset_and_mobile(self):
        email = "browser-member@example.test"
        password = "fixture-" + secrets.token_hex(12)
        replacement = "replacement-" + secrets.token_hex(12)
        async with self.browser_page() as page:
            await page.goto(self.live_server_url + "/home/")
            await expect(page).to_have_url(re.compile(r"/accounts/login/"))
            await page.goto(self.live_server_url + "/accounts/signup/")
            self.assertEqual(await page.locator('form').get_attribute('method'), 'post')
            await page.screenshot(path=str(EVIDENCE / "signup-desktop.png"), full_page=True)
            await self.assert_no_overflow()
            await page.locator('[name="email"]').fill(email)
            await page.locator('[name="password1"]').fill(password)
            await page.locator('[name="password2"]').fill(password)
            await page.get_by_role("button", name="계정 만들기").click()
            await expect(page).to_have_url(re.compile(r"/accounts/confirm-email/$"))
            self.assertFalse((await EmailAddress.objects.aget()).verified)
            confirmation_url = re.search(r'http://127\.0\.0\.1:\d+/accounts/confirm-email/[^\s]+', mail.outbox[-1].body).group()
            await page.goto(confirmation_url)
            self.assertFalse((await EmailAddress.objects.aget()).verified)
            await page.get_by_role("button", name="이메일 확인 완료").click()
            await expect(page.get_by_role('heading', name='로그인되었습니다')).to_be_visible()
            self.assertTrue((await EmailAddress.objects.aget()).verified)
            await page.screenshot(path=str(EVIDENCE / "verified-account-desktop.png"), full_page=True)
            user = await User.objects.aget()
            await expect(page.get_by_text(str(user.pk), exact=True)).to_have_count(0)
            await expect(page.get_by_text(user.email, exact=True)).to_be_visible()
            from django.contrib.sessions.models import Session
            cookies={c['name']:c for c in await self.context.cookies()}
            session=await Session.objects.aget(pk=cookies['senior_instructor_sessionid']['value'])
            self.assertEqual(session.get_decoded().get('_auth_user_id'),str(user.pk))
            await page.get_by_role("button", name="안전하게 로그아웃").click()
            await page.goto(self.live_server_url + '/home/')
            await expect(page).to_have_url(re.compile(r'/accounts/login/'))
            await page.goto(self.live_server_url + '/accounts/password/reset/')
            await page.locator('[name="email"]').fill(email)
            await page.get_by_role('button', name='재설정 메일 요청').click()
            reset_url = re.search(r'http://127\.0\.0\.1:\d+/accounts/password/reset/key/[^\s]+', mail.outbox[-1].body).group()
            await page.goto(reset_url)
            await page.locator('[name="password1"]').fill(replacement)
            await page.locator('[name="password2"]').fill(replacement)
            await page.get_by_role('button', name='비밀번호 변경', exact=True).click()
            await expect(page).to_have_url(re.compile(r'/accounts/password/reset/key/done/'))
            await self.login(email, password)
            await expect(page).to_have_url(re.compile(r'/accounts/login/'))
            await self.login(email, replacement)
            await expect(page.get_by_role('heading', name='로그인되었습니다')).to_be_visible()
            await page.set_viewport_size({'width': 390, 'height': 844})
            await self.assert_no_overflow()
            await page.screenshot(path=str(EVIDENCE / 'verified-account-mobile.png'), full_page=True)
            cookies = {c['name']: c for c in await self.context.cookies()}
            self.assertTrue(cookies['senior_instructor_sessionid']['httpOnly'])
            self.assertEqual(cookies['senior_instructor_sessionid']['sameSite'], 'Lax')
            csrf_response = await self.context.request.post(self.live_server_url + '/accounts/logout/')
            self.assertEqual(csrf_response.status, 403)
            private_response = await self.context.request.get(self.live_server_url + '/.env')
            self.assertEqual(private_response.status, 404)
            self.assertEqual(self.errors, [])
            report = {
                'kind': 'real_chromium_disposable_database_and_mail_outbox_not_actual_delivery',
                'signup_confirmation_post_login_logout_password_reset': True,
                'old_password_rejected_new_password_accepted': True,
                'mobile_overflow': False, 'csrf_without_token_denied': True,
                'private_env_path_denied': True, 'page_errors': self.errors,
            }
            (EVIDENCE / 'journey.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    @override_settings(AUTH_MAIL_READY=False)
    async def test_real_browser_missing_mail_does_not_create_account(self):
        async with self.browser_page() as page:
            await page.goto(self.live_server_url + '/accounts/signup/')
            await page.locator('[name="email"]').fill('blocked-browser@example.test')
            await page.locator('[name="password1"]').fill('syntheticpassword')
            await page.locator('[name="password2"]').fill('syntheticpassword')
            await page.get_by_role('button', name='계정 만들기').click()
            await expect(page.locator('.card')).to_contain_text('메일 발송을 사용할 수 없습니다')
            self.assertFalse(await User.objects.aexists())
            await page.set_viewport_size({'width': 390, 'height': 844})
            await self.assert_no_overflow()
            await page.screenshot(path=str(EVIDENCE / 'mail-not-configured-mobile.png'), full_page=True,
                                  mask=[page.locator('input[type=password]')])
