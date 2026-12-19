from os import environ
from pathlib import Path

from django.conf import settings
from django.test import LiveServerTestCase
from django.urls import reverse
from playwright.async_api import async_playwright, expect

from .models import Preparation, User, Worksheet


class JuiceDesignBrowserTests(LiveServerTestCase):
    def setUp(self):
        user = User.objects.create_user('juice-design@example.test')
        prep = Preparation.objects.create(user=user, title='스마트폰 사진 보내기')
        sheet = Worksheet.objects.create(owner=user, title='사진 실습지')
        self.client.force_login(user)
        self.session = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        self.routes = [
            ('home', []), ('member_preparations', []), ('member_preparation_new', []),
            ('member_preparation', [prep.pk]), ('member_key', []), ('worksheets', []),
            ('worksheet_new', []), ('worksheet_edit', [sheet.pk]), ('sheet_notes', [sheet.pk]),
        ]

    async def test_landing_preview_and_consistent_real_screens(self):
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch()
            for width in (390, 1280):
                for scheme, ground in (('light', 'rgb(240, 238, 234)'), ('dark', 'rgb(23, 24, 21)')):
                    with self.subTest(width=width, scheme=scheme):
                        ctx = await browser.new_context(viewport={'width': width, 'height': 900}, color_scheme=scheme, java_script_enabled=False)
                        page = await ctx.new_page()
                        page.set_default_timeout(2200)
                        errors, posts = [], []
                        page.on('pageerror', lambda err: errors.append(str(err)))
                        async def guard(route):
                            if route.request.method != 'GET' or not route.request.url.startswith(self.live_server_url + '/'):
                                posts.append(route.request.method)
                                await route.abort()
                            else:
                                await route.continue_()
                        await page.route('**/*', guard)
                        response = await page.goto(self.live_server_url + '/')
                        self.assertIn("script-src 'none'", response.headers['content-security-policy'])
                        await expect(page.locator('body')).to_have_css('background-color', ground, timeout=1000)
                        await expect(page.get_by_role('link', name='이메일로 시작하기')).to_have_attribute('href', reverse('account_signup'))
                        for key in ('prep', 'sheet', 'plan'):
                            await page.locator(f'label[for="tab-{key}"]').click()
                            await expect(page.locator(f'.stack #{key}')).to_be_visible()
                        await expect(page.locator('footer .footer-wordmark')).to_have_text('수업공방')
                        self.assertTrue(await page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                        captures = environ.get('JUICE_SCREENSHOTS')
                        if captures:
                            await page.screenshot(path=Path(captures) / f'landing-{width}-{scheme}.png', full_page=True)
                        routes = [('account_login', []), ('account_signup', []), ('account_reset_password', [])]
                        for signed_in in (False, True):
                            if signed_in:
                                await ctx.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': self.session, 'url': self.live_server_url}])
                            for name, args in (self.routes if signed_in else routes):
                                response = await page.goto(self.live_server_url + reverse(name, args=args))
                                self.assertEqual(response.status, 200, name)
                                await expect(page.locator('body')).to_have_css('background-color', ground)
                                await expect(page.locator('main h1')).to_be_visible()
                                self.assertTrue(await page.evaluate('document.documentElement.scrollWidth <= innerWidth'), name)
                                if captures and name in ('home', 'account_login', 'member_preparations', 'member_preparation', 'worksheet_edit'):
                                    await page.screenshot(path=Path(captures) / f'{name}-{width}-{scheme}.png', full_page=True)
                                if name == 'member_preparation_new':
                                    form = page.locator('.lesson-setup-form')
                                    self.assertEqual(await form.locator(':scope > .form-field').count(), 3)
                                    bounds = [await form.locator(selector).bounding_box() for selector in (
                                        '.schedule-fields', 'label[for="id_location"]', '#id_location',
                                        'label[for="id_class_name"]', '#id_class_name', 'label[for="id_topic"]',
                                    )]
                                    for prior, following in zip(bounds[::2], bounds[1::2]):
                                        self.assertAlmostEqual(following['y'] - prior['y'] - prior['height'], 24, delta=1)
                                if name == 'home':
                                    await expect(page.locator('.theme-picker')).to_have_count(1)
                                elif signed_in:
                                    await expect(page.locator('header .theme-picker')).to_have_count(0)
                        self.assertEqual(errors, [])
                        self.assertEqual(posts, [])
                        await ctx.close()
            await browser.close()
