"""Actual local browser; credential-free legacy/native storage fixture."""
import json
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.test import LiveServerTestCase, override_settings
from playwright.async_api import async_playwright, expect
from .models import User, Preparation, PreparationTurn, MemberAPIKey, ManualRevision
from .manual_edit_fixture import native_document


class ManualEditBrowserTests(LiveServerTestCase):
    host = '127.0.0.1'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)/'data'
        policy = override_settings(SENIOR_DATA_ROOT=self.data, ACCOUNT_EMAIL_VERIFICATION='none', AUTH_MAIL_READY=False)
        policy.enable(); self.addCleanup(policy.disable)
        self.user = User.objects.create_user('manual-browser@example.test', 'synthetic-password')
        # Metadata-only composer visibility; resolve/decrypt is a tripwire below.
        MemberAPIKey.objects.create(user=self.user, encrypted_key=b'not-a-credential')
        self.original = '## 보존할 AI 원본\n\n**첫 문단**\n\n' + '\n\n'.join(f'### {i}. 강의 진행\n홈 화면에서 앱을 찾아보세요.' for i in range(35))
        self.prep = Preparation.objects.create(user=self.user, title='강사 편집 브라우저')
        self.turn = PreparationTurn.objects.create(preparation=self.prep, request_id=uuid.uuid4(),
            user_text='원본 요청', assistant_text=self.original, status='succeeded')
        self.native, self.native_turn = native_document(self.user, self.data, self.original)
        self.client.force_login(self.user)
        self.cookie = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        for target in ['deploy.native_runner.generate', 'web.server.accounts.credentials.resolve_key',
                       'web.server.accounts.credentials.master_key', 'web.server.accounts.native_sessions.resolve_key']:
            tripwire = patch(target, side_effect=AssertionError('Manual path must not resolve credentials or inference'))
            tripwire.start(); self.addCleanup(tripwire.stop)

    async def test_actual_edit_save_preview_reload_approve_cancel_and_draft_guard_desktop_mobile_native(self):
        out = Path(__file__).resolve().parents[3]/'evidence/manual-edit/browser'
        out.mkdir(parents=True, exist_ok=True)
        requests, errors = [], []
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            try:
                context = await browser.new_context()
                await context.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': self.cookie, 'url': self.live_server_url}])
                page = await context.new_page()
                page.on('pageerror', lambda exc: errors.append(str(exc)))
                page.on('request', lambda req: requests.append({'method': req.method, 'path': req.url.split(self.live_server_url)[-1]}) if '/prepare/' in req.url else None)
                for prep, width in [(self.prep,1280), (self.prep,390), (self.native,390)]:
                    await page.set_viewport_size({'width': width,'height': 850})
                    url = self.live_server_url+f'/prepare/{prep.pk}/'
                    await page.goto(url)
                    await page.locator('[name=message]').fill('미전송 요청 보존')
                    before = len(requests)
                    await page.get_by_role('link', name='직접 편집', exact=True).click()
                    await expect(page.locator('#response-status')).to_contain_text('미전송')
                    self.assertEqual(page.url, url)
                    self.assertEqual(await page.locator('[name=message]').input_value(), '미전송 요청 보존')
                    self.assertEqual(len(requests), before)
                    await page.locator('[name=message]').fill('')
                    await page.get_by_role('link', name='직접 편집', exact=True).click()
                    editor = page.locator('textarea[name=body]')
                    self.assertTrue((await editor.input_value()).startswith('##'))
                    if prep.pk == self.prep.pk and width == 1280:
                        await page.get_by_role('button', name='수정본 저장', exact=True).click()
                        self.assertEqual(await ManualRevision.objects.filter(preparation=prep).acount(), 0)
                        await page.get_by_role('link', name='직접 편집', exact=True).click()
                    before_oversize = len(requests)
                    await editor.fill('가'*(120000//3+1))
                    await expect(page.get_by_role('button',name='수정본 저장',exact=True)).to_be_disabled()
                    self.assertEqual(len(await editor.input_value()), 120000//3+1)
                    self.assertEqual(len(requests), before_oversize)
                    edited = f'## 강사 직접 수정 {width}\n\n**안전한 미리보기**\n\n' + self.original + '\n<script>window.manualXSS=true</script>\n[위험](javascript:alert(1))'
                    await editor.fill(edited)
                    self.assertEqual(await ManualRevision.objects.filter(preparation=prep).acount(), 0 if prep.pk==self.native.pk or width==1280 else 1)
                    self.assertTrue(await page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                    metrics = await editor.evaluate('el => ({scroll:el.scrollHeight,client:el.clientHeight,height:el.style.height,css:getComputedStyle(el).height,width:el.clientWidth})')
                    self.assertLessEqual(metrics['scroll'], metrics['client']+2, metrics)
                    await page.screenshot(path=str(out/f'editor-{prep.history_backend}-{width}.png'),full_page=True)
                    await page.get_by_role('button',name='수정본 저장',exact=True).click()
                    await expect(page.locator('.manual-preview strong').first).to_have_text('안전한 미리보기')
                    self.assertEqual(await page.locator('.manual-preview script, .manual-preview img, .manual-preview a[href^="javascript:"]').count(), 0)
                    self.assertFalse(await page.evaluate('Boolean(window.manualXSS)'))
                    preview_url = page.url
                    await page.reload()
                    await expect(page.locator('.manual-preview')).to_contain_text(f'강사 직접 수정 {width}')
                    self.assertTrue(await page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                    self.assertFalse(await page.locator('.manual-preview').evaluate('el => ["auto","scroll"].includes(getComputedStyle(el).overflowY) && el.scrollHeight>el.clientHeight'))
                    await page.screenshot(path=str(out/f'preview-{prep.history_backend}-{width}.png'),full_page=True)
                    await page.get_by_role('link',name='직접 편집',exact=True).click()
                    self.assertEqual(await editor.input_value(), edited)
                    saved_count = await ManualRevision.objects.filter(preparation=prep).acount()
                    await editor.fill('저장하지 않고 취소할 입력')
                    await page.get_by_role('link',name='취소 · 대화로 돌아가기',exact=True).click()
                    self.assertEqual(await ManualRevision.objects.filter(preparation=prep).acount(), saved_count)
                    await page.goto(preview_url)
                    await page.get_by_role('button',name='최종 승인',exact=True).click()
                    await expect(page.locator('.approved-material')).to_contain_text(f'강사 직접 수정 {width}')
                    await page.screenshot(path=str(out/f'approved-{prep.history_backend}-{width}.png'),full_page=True)
                # Removing member-key metadata must not remove edit/save/approval access.
                await MemberAPIKey.objects.filter(user=self.user).adelete()
                await page.goto(self.live_server_url+f'/prepare/{self.native.pk}/edit/')
                await editor.fill('## 키 삭제 후에도 직접 편집')
                await page.get_by_role('button',name='수정본 저장',exact=True).click()
                await page.get_by_role('button',name='최종 승인',exact=True).click()
                await expect(page.locator('.approved-material')).to_contain_text('키 삭제 후에도 직접 편집')
                legacy = await PreparationTurn.objects.aget(pk=self.turn.pk)
                native = await PreparationTurn.objects.aget(pk=self.native_turn.pk)
                self.assertEqual(legacy.assistant_text, self.original)
                self.assertEqual((native.user_text, native.assistant_text), ('',''))
                self.assertTrue(all(r['path'].endswith('/edit/') or r['path'].endswith('/approve/') for r in requests if r['method']=='POST'))
                self.assertEqual(errors, [])
                (out/'report.json').write_text(json.dumps({'legacy_and_real_native_storage': True,
                    'widths': [1280,390], 'provider_calls': 0, 'credential_resolution': 0,
                    'draft_guard': True, 'explicit_save_preview_reload_approval_cancel': True,
                    'key_deleted_edit_approve': True, 'page_errors': errors, 'requests': requests}, ensure_ascii=False, indent=2))
            finally:
                await browser.close()
