"""Real browser -> Django -> isolated native HTTP -> synthetic provider -> native SessionDB.
Legacy history stays on the app path; no customer keys or real model requests.
"""
import json
import os
from pathlib import Path
import tempfile
import threading
import uuid
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from django.test import LiveServerTestCase, override_settings, tag
from playwright.async_api import async_playwright, expect
from . import test_preparation_browser as provider_fixture
from .models import User, Preparation, PreparationTurn, PreparationApproval
from .credentials import save_key
from deploy.native_runner import generate as real_generate


@tag('native-integration')
class NativeSessionBrowserTests(LiveServerTestCase):
    host='127.0.0.1'

    def setUp(self):
        provider_fixture.SEEN.clear()
        self.tmp=tempfile.TemporaryDirectory(prefix='native-browser-')
        self.addCleanup(self.tmp.cleanup)
        self.data=Path(self.tmp.name)/'data'
        master=Path(self.tmp.name)/'master';master.write_bytes(os.urandom(32));master.chmod(0o600)
        self.policy=override_settings(SENIOR_MASTER_KEY_PATH=master,SENIOR_DATA_ROOT=self.data,
            SENIOR_NATIVE_SESSIONS=True,ACCOUNT_EMAIL_VERIFICATION='none',AUTH_MAIL_READY=False,SITE_URL=self.live_server_url)
        self.policy.enable();self.addCleanup(self.policy.disable)
        self.user=User.objects.create_user('native-browser@example.test','synthetic-browser-password')
        self.key='sk-'+'synthetic-native-browser-fixture'*2
        save_key(self.user,self.key)
        self.legacy=Preparation.objects.create(user=self.user,title='기존 대화 보존')
        PreparationTurn.objects.create(preparation=self.legacy,request_id=uuid.uuid4(),status='succeeded',
            user_text='기존 이력 요청 전용',assistant_text='기존 이력 답변 전용')
        self.client.force_login(self.user)
        from django.conf import settings
        self.cookie_name=settings.SESSION_COOKIE_NAME
        self.cookie=self.client.cookies[self.cookie_name].value
        self.provider=ThreadingHTTPServer(('127.0.0.1',0),provider_fixture.SyntheticProvider)
        threading.Thread(target=self.provider.serve_forever,daemon=True).start()
        self.addCleanup(self.provider.server_close);self.addCleanup(self.provider.shutdown)
        def synthetic(key,messages,**kwargs):
            self.assertEqual(key,self.key)
            return real_generate(key,messages,request_id=kwargs.get('request_id'),
                _fixture_base_url=f'http://127.0.0.1:{self.provider.server_port}/v1')
        self.transport=patch('deploy.native_runner.generate',side_effect=synthetic)
        self.transport.start();self.addCleanup(self.transport.stop)

    async def test_native_restart_continuation_and_legacy_coexist_with_approval(self):
        out=Path(__file__).resolve().parents[3]/'evidence/native-sessions/browser'
        out.mkdir(parents=True,exist_ok=True)
        errors=[]
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True)
            try:
                context=await browser.new_context(viewport={'width':1280,'height':900})
                await context.add_cookies([{'name':self.cookie_name,'value':self.cookie,'url':self.live_server_url}])
                page=await context.new_page();page.on('pageerror',lambda exc:errors.append(str(exc)))
                await page.goto(self.live_server_url+f'/prepare/{self.legacy.pk}/')
                await expect(page.locator('article').first).to_contain_text('기존 이력 답변 전용')
                self.assertEqual(len(provider_fixture.SEEN),0)
                await page.goto(self.live_server_url+'/prepare/new/')
                await page.locator('[name=lesson_date]').fill('2026-12-09')
                await page.locator('[name=start_time]').select_option('11:00')
                await page.locator('[name=duration_minutes]').fill('60')
                await page.locator('[name=topic]').fill('사진 촬영 강의')
                await page.get_by_role('button',name='강의안 초안 만들기',exact=True).click(timeout=100000)
                await expect(page.locator('article').first).to_contain_text('합성 테스트 강사용 강의안',timeout=100000)
                await expect(page.locator('.message-meta')).to_contain_text('Hermes 세션에 저장됨')
                native=await Preparation.objects.exclude(pk=self.legacy.pk).aget(user=self.user)
                self.assertEqual(native.history_backend,'hermes');self.assertIsNotNone(native.hermes_session_id)
                first=await PreparationTurn.objects.aget(preparation=native)
                self.assertEqual((first.user_text,first.assistant_text),('',''))
                self.assertEqual(first.native_phase,'committed')
                self.assertIsNotNone(first.native_assistant_message_id)
                native_url=page.url
                await page.reload()
                self.assertEqual(len(provider_fixture.SEEN),1)
                # Every inference and history read uses a fresh isolated process.
                # With app bodies empty, this follow-up must be reconstructed from native storage.
                await page.locator('[name=message]').fill('새 세션 후속 조정 전용')
                await page.get_by_role('button',name='에이전트에게 보내기',exact=True).click(timeout=100000)
                await expect(page.locator('article')).to_have_count(2,timeout=100000)
                await expect(page.locator('article').last).to_contain_text('합성 테스트 강사용 강의안',timeout=100000)
                self.assertEqual(len(provider_fixture.SEEN),2)
                history=json.dumps(provider_fixture.SEEN[-1]['messages'],ensure_ascii=False)
                self.assertIn('2026-12-09T11:00:00+09:00',history)
                self.assertIn('합성 테스트 강사용 강의안',history)
                self.assertNotIn('기존 이력 답변 전용',history)
                self.assertTrue(all(not p.get('tools') for p in provider_fixture.SEEN))
                self.assertTrue(all('max_tokens' not in p and p.get('max_completion_tokens')==6000 for p in provider_fixture.SEEN))
                for turn in [t async for t in PreparationTurn.objects.filter(preparation=native)]:
                    self.assertEqual((turn.user_text,turn.assistant_text),('',''))
                before=len(provider_fixture.SEEN)
                await page.get_by_role('button',name='최종 승인',exact=True).click(timeout=30000)
                await expect(page.get_by_text('확정본 v1',exact=False).first).to_be_visible()
                self.assertEqual(len(provider_fixture.SEEN),before)
                approval=await PreparationApproval.objects.aget(preparation=native)
                self.assertIn('합성 테스트 강사용 강의안',approval.snapshot['content'])
                await page.goto(native_url)
                for width in [1280,390]:
                    await page.set_viewport_size({'width':width,'height':900})
                    self.assertTrue(await page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                    await page.screenshot(path=str(out/f'native-session-{width}.png'),full_page=True)
                await page.goto(self.live_server_url+f'/prepare/{self.legacy.pk}/')
                await page.locator('[name=message]').fill('기존 대화 후속 전용')
                await page.get_by_role('button',name='에이전트에게 보내기',exact=True).click(timeout=100000)
                await expect(page.locator('article').last).to_contain_text('합성 테스트 강사용 강의안',timeout=100000)
                self.assertEqual(len(provider_fixture.SEEN),3)
                old_history=json.dumps(provider_fixture.SEEN[-1]['messages'],ensure_ascii=False)
                self.assertIn('기존 이력 답변 전용',old_history)
                self.assertNotIn('새 세션 후속 조정 전용',old_history)
                last=await PreparationTurn.objects.filter(preparation=self.legacy).alast()
                self.assertTrue(last.user_text);self.assertTrue(last.assistant_text);self.assertTrue(last.archived)
                self.legacy=await Preparation.objects.aget(pk=self.legacy.pk)
                self.assertEqual(self.legacy.history_backend,'legacy');self.assertIsNone(self.legacy.hermes_session_id)
                store_dir=self.data/'users'/str(self.user.pk)/'hermes'/str(native.hermes_session_id)
                self.assertTrue((store_dir/'state.db').is_file())
                self.assertFalse((self.data/'users'/str(self.user.pk)/'conversations'/str(native.pk)).exists())
                for file in store_dir.iterdir():
                    if file.is_file():self.assertNotIn(self.key.encode(),file.read_bytes())
                self.assertEqual(errors,[])
            finally:await browser.close()
