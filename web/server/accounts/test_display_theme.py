from django.conf import settings
from django.test import Client, LiveServerTestCase, TestCase
from playwright.async_api import async_playwright, expect
from .models import User


class DisplayThemeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('appearance@example.test')
        self.client.force_login(self.user)

    def test_choice_persists_across_pages_and_system_resets_it(self):
        self.assertContains(self.client.get('/home/'), '기기 설정 따르기')
        for mode in ('light', 'dark'):
            response = self.client.post('/display-theme/', {'theme': mode, 'next': '/prepare/?page=2'})
            self.assertRedirects(response, '/prepare/?page=2', fetch_redirect_response=False)
            self.assertTrue(response.cookies['gongbang_theme']['httponly'])
            for path in ('/home/', '/prepare/', '/worksheets/'):
                self.assertContains(self.client.get(path), f'data-theme="{mode}"')
        self.client.post('/display-theme/', {'theme': 'system'})
        self.assertNotContains(self.client.get('/home/'), 'data-theme=')

    def test_endpoint_validates_input_and_keeps_csrf(self):
        self.assertEqual(self.client.get('/display-theme/').status_code, 405)
        self.assertEqual(self.client.post('/display-theme/', {'theme': 'other'}).status_code, 400)
        response = self.client.post('/display-theme/', {'theme': 'light', 'next': '//example.test/'})
        self.assertRedirects(response, '/home/', fetch_redirect_response=False)
        checked = Client(enforce_csrf_checks=True)
        checked.force_login(self.user)
        self.assertEqual(checked.post('/display-theme/', {'theme': 'dark'}).status_code, 403)


class DisplayThemeBrowserTests(LiveServerTestCase):
    def setUp(self):
        user = User.objects.create_user('theme-browser@example.test')
        self.client.force_login(user)
        self.session = self.client.cookies[settings.SESSION_COOKIE_NAME].value

    async def test_switch_without_javascript_and_follow_device_again(self):
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch()
            for width in (320, 390, 1280):
                with self.subTest(width=width):
                    context = await browser.new_context(viewport={'width': width, 'height': 800},
                                                        color_scheme='dark', java_script_enabled=False)
                    await context.add_cookies([{'name': settings.SESSION_COOKIE_NAME,
                                                'value': self.session, 'url': self.live_server_url}])
                    page = await context.new_page()
                    for choice, bg in (('밝게', 'rgb(240, 238, 234)'),
                                              ('어둡게', 'rgb(23, 24, 21)'),
                                              ('기기 설정 따르기', 'rgb(23, 24, 21)')):
                        route = "/home/"
                        await page.goto(self.live_server_url + route)
                        self.assertIn("script-src 'none'", (await page.request.get(self.live_server_url + '/home/')).headers['content-security-policy'])
                        toggle = page.locator('.theme-picker summary')
                        account = page.get_by_role('navigation', name='계정 메뉴').get_by_role('link', name='내 계정')
                        a, t = await account.bounding_box(), await toggle.bounding_box()
                        self.assertGreaterEqual(t['x'], a['x'] + a['width'] - 1)
                        self.assertLess(abs(t['y'] + t['height']/2 - a['y'] - a['height']/2), 4)
                        await toggle.press('Enter')
                        panel = page.locator('.theme-picker form')
                        box = await panel.bounding_box()
                        self.assertGreaterEqual(box['x'], 0)
                        self.assertLessEqual(box['x'] + box['width'], width)
                        self.assertTrue(await page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                        await panel.get_by_role('button', name=choice, exact=True).click()
                        await expect(page).to_have_url(self.live_server_url + route)
                        await expect(page.locator('body')).to_have_css('background-color', bg)
                    await page.goto(self.live_server_url + "/prepare/")
                    await expect(page.locator(".theme-picker")).to_have_count(0)
                    await page.emulate_media(color_scheme='light')
                    await expect(page.locator('body')).to_have_css('background-color','rgb(240, 238, 234)')
                    await context.close()
            await browser.close()
