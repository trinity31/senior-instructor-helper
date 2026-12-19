from io import BytesIO
from tempfile import TemporaryDirectory

from django.conf import settings
from django.test import LiveServerTestCase
from django.urls import reverse
from PIL import Image
from playwright.async_api import async_playwright, expect

from .models import User, Worksheet


class WorksheetEditorLayoutTests(LiveServerTestCase):
    def setUp(self):
        data_root = self.enterContext(TemporaryDirectory(prefix='worksheet-layout-'))
        self.enterContext(self.settings(SENIOR_DATA_ROOT=data_root))
        user = User.objects.create_user('worksheet-layout@example.test')
        sheet = Worksheet.objects.create(owner=user, title='편집 화면 확인')
        self.client.force_login(user)
        self.session = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        self.path = reverse('worksheet_edit', args=[sheet.pk])
        self.upload_path = reverse('worksheet_upload', args=[sheet.pk])

    async def test_editor_spacing_and_unboxed_controls(self):
        image = BytesIO()
        Image.new('RGB', (120, 200), '#d4be98').save(image, 'PNG')
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch()
            for width in (390, 1280):
                for scheme in ('light', 'dark'):
                    with self.subTest(width=width, scheme=scheme):
                        ctx = await browser.new_context(viewport={'width': width, 'height': 900}, color_scheme=scheme)
                        await ctx.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': self.session, 'url': self.live_server_url}])
                        page = await ctx.new_page()
                        posts = []
                        async def intercept(route):
                            if route.request.method == 'POST':
                                posts.append(route.request.url)
                                if route.request.url != self.live_server_url + self.upload_path:
                                    await route.abort()
                                    return
                            await route.continue_()
                        await page.route('**/*', intercept)
                        await page.goto(self.live_server_url + self.path)
                        await page.evaluate('document.fonts.ready')
                        file = page.locator('#screenshots')
                        await expect(file).to_be_enabled()
                        await expect(file).to_have_css('background-color', 'rgba(0, 0, 0, 0)', timeout=800)
                        await expect(file).to_have_css('padding-left', '0px')
                        await expect(file).to_have_css('border-left-width', '0px')
                        upload = page.locator('.upload-box')
                        notes = upload.locator('p')
                        self.assertEqual(await notes.count(), 2)
                        picker, first, second, outer = [await x.bounding_box() for x in (file, notes.nth(0), notes.nth(1), upload)]
                        self.assertGreaterEqual(first['y'] - picker['y'] - picker['height'], 10)
                        self.assertLessEqual(second['y'] - first['y'] - first['height'], 6)
                        self.assertLessEqual(outer['y'] + outer['height'] - second['y'] - second['height'], 11)
                        reflection = page.get_by_role('link', name='수업 복기')
                        rb, nb = [await x.bounding_box() for x in (reflection, page.locator('main .notice').first)]
                        self.assertGreaterEqual(nb['y'] - rb['y'] - rb['height'], 20)
                        await expect(reflection).to_have_css('border-radius', '12px')
                        self.assertEqual(posts, [])
                        previous_steps = await page.locator('.edit-step').count()
                        async with page.expect_response(self.live_server_url + self.upload_path) as result:
                            await file.set_input_files({'name': '화면_1.png', 'mimeType': 'image/png', 'buffer': image.getvalue()})
                        self.assertEqual((await result.value).status, 200)
                        await expect(page.locator('.edit-step')).to_have_count(previous_steps + 1)
                        tools = page.get_by_role('group', name='그리기 도구').last
                        await expect(tools).to_have_css('background-color', 'rgba(0, 0, 0, 0)')
                        await expect(tools).to_have_css('border-left-width', '0px')
                        await expect(tools.get_by_role('button', name='누를 곳')).to_have_css('border-radius', '12px')
                        for text in ('입력한 문장만 AI에 보냅니다', '재시도와 중복 사용료 안내'):
                            await expect(page.get_by_text(text, exact=False)).to_have_count(0)
                        self.assertTrue(await page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                        self.assertEqual(posts, [self.live_server_url + self.upload_path])
                        await ctx.close()
            await browser.close()
