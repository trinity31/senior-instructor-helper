"""Browser -> auth -> encrypted key -> real native HTTP -> synthetic upstream.
Disposable accounts, DB, master and member-folder archives only; no real billing.
"""
import json
import os
from pathlib import Path
import tempfile
import threading
import uuid
import asyncio
from asgiref.sync import sync_to_async
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from django.test import LiveServerTestCase, override_settings
from playwright.async_api import async_playwright, expect
from .models import User, MemberAPIKey, Preparation, PreparationTurn, PreparationApproval
from deploy.native_runner import generate as real_generate

SEEN = []


class SyntheticProvider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"data":[]}')
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/show':
            self.send_response(200); self.end_headers(); self.wfile.write(b'{}'); return
        SEEN.append(data)
        if len(SEEN) == 1:
            last_user = json.dumps(data['messages'][-1], ensure_ascii=False)
            assert '2026-12-09T11:00:00+09:00' in last_user
            assert 'Asia/Seoul' in last_user
            assert '서버 기준 한국 날짜' in json.dumps(data, ensure_ascii=False)
        content = '합성 테스트 강사용 강의안\n사진 촬영 60분 초안\n\n강사 실습 진행\n1. 사진 촬영을 안내하고 성공 화면을 확인합니다.\n그림 실습지용 실제 캡처 준비 · 기종/화면 확인 필요 · 시간 검증 전'
        self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.end_headers()
        for delta, reason in [({'role': 'assistant', 'content': content}, None), ({}, 'stop')]:
            chunk = {'id': 'fixture', 'object': 'chat.completion.chunk', 'model': 'gpt-6.1-sol',
                     'choices': [{'index': 0, 'delta': delta, 'finish_reason': reason}]}
            self.wfile.write(('data: ' + json.dumps(chunk) + '\n\n').encode())
        self.wfile.write(b'data: [DONE]\n\n')


class PreparationBrowserTests(LiveServerTestCase):
    host = '127.0.0.1'

    def setUp(self):
        SEEN.clear()
        self.tmp = tempfile.TemporaryDirectory(dir=tempfile.gettempdir())
        self.addCleanup(self.tmp.cleanup)
        master = Path(self.tmp.name) / 'master'
        master.write_bytes(os.urandom(32)); master.chmod(0o600)
        self.policy = override_settings(SENIOR_MASTER_KEY_PATH=str(master),
                    SENIOR_DATA_ROOT=Path(self.tmp.name) / 'data', ACCOUNT_EMAIL_VERIFICATION='none',
                    AUTH_MAIL_READY=False, SITE_URL=self.live_server_url)
        self.policy.enable(); self.addCleanup(self.policy.disable)
        self.user = User.objects.create_user('browser-prepare-a@example.test', 'synthetic-password')
        self.other = User.objects.create_user('browser-prepare-b@example.test', 'synthetic-password')
        self.provider = ThreadingHTTPServer(('127.0.0.1', 0), SyntheticProvider)
        threading.Thread(target=self.provider.serve_forever, daemon=True).start()
        self.addCleanup(self.provider.server_close); self.addCleanup(self.provider.shutdown)
        self.transport_patch = patch('deploy.native_runner.generate', side_effect=lambda key, history, **kw:
            real_generate(key, history, request_id=kw.get('request_id'), _fixture_base_url=f'http://127.0.0.1:{self.provider.server_port}/v1'))
        self.transport_patch.start(); self.addCleanup(self.transport_patch.stop)

    async def test_real_browser_owned_multiturn_native_http_and_key_deletion(self):
        token = 'sk-synthetic-browser-member-key-1234567890'
        output = Path(__file__).resolve().parents[3] / 'evidence/preparation-browser'
        output.mkdir(parents=True, exist_ok=True)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            context = await browser.new_context(viewport={'width': 1280, 'height': 900})
            page = await context.new_page()
            errors = []
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            await page.goto(self.live_server_url + '/accounts/login/')
            await page.locator('[name=login]').fill(self.user.email)
            await page.locator('[name=password]').fill('synthetic-password')
            await page.get_by_role('button', name='로그인', exact=True).click()
            await page.get_by_role('link', name='내 API 키 설정').click()
            self.assertEqual(await page.locator('form').get_attribute('method'), 'post')
            await page.locator('[name=api_key]').fill(token)
            await page.get_by_role('button', name='암호화 저장').click()
            await expect(page.locator('strong')).to_contain_text('등록됨')
            self.assertNotIn(token, await page.content())
            self.assertEqual(await page.locator('[name=api_key]').input_value(), '')
            await page.screenshot(path=str(output / 'key-empty-after-save.png'), full_page=True)
            await page.get_by_role('link', name='강의 준비로 이동').click()
            await page.get_by_role('link', name='다음 강의 준비', exact=True).click()
            await page.locator('[name=lesson_date]').fill('2026-12-09')
            await page.locator('[name=start_time]').select_option('11:00')
            await page.locator('[name=duration_minutes]').fill('60')
            await page.locator('[name=topic]').fill('사진 촬영 강의')
            await page.screenshot(path=str(output / 'initial-form-desktop.png'), full_page=True)
            await page.set_viewport_size({'width': 390, 'height': 844})
            self.assertTrue(await page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            await page.screenshot(path=str(output / 'initial-form-mobile.png'), full_page=True)
            await page.get_by_role('button', name='강의안 초안 만들기').click(timeout=100000)
            await expect(page.locator('article')).to_contain_text('강사용 강의안', timeout=100000)
            await expect(page.locator('article')).not_to_contain_text('학습자 실습지')
            await expect(page.get_by_role('button',name='이 강의의 그림 실습지 만들기',exact=True)).to_be_visible()
            conversation_url = page.url
            await expect(page.get_by_role('region', name='처음 선택한 강의 조건')).to_contain_text('2026년 12월 09일 11:00')
            await page.locator('[name=message]').fill('사진 촬영 실습 시간을 조금 더 늘려 주세요.')
            await page.get_by_role('button', name='에이전트에게 보내기').click(timeout=100000)
            await expect(page.locator('article').last).to_contain_text('강사용 강의안', timeout=100000)
            await page.reload()
            self.assertEqual(await page.locator('article').count(), 2)
            await page.set_viewport_size({'width': 390, 'height': 844})
            self.assertTrue(await page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            await page.screenshot(path=str(output / 'lesson-draft-mobile.png'), full_page=True)
            self.assertEqual(len(SEEN), 2)
            self.assertTrue(all(not row.get('tools') for row in SEEN))
            self.assertIn('2026-12-09T11:00:00+09:00', json.dumps(SEEN[-1], ensure_ascii=False))
            row = await PreparationTurn.objects.filter(status='succeeded').afirst()
            self.assertTrue(row.archived)
            encrypted = await MemberAPIKey.objects.aget(user=self.user)
            self.assertNotIn(token.encode(), bytes(encrypted.encrypted_key))
            foreign = await Preparation.objects.acreate(user=self.other, title='foreign-private-marker')
            response = await context.request.get(self.live_server_url + f'/prepare/{foreign.pk}/')
            self.assertEqual(response.status, 404)
            await page.goto(self.live_server_url + '/prepare/key/')
            await page.get_by_role('button', name='등록 키 삭제').click()
            await expect(page.locator('strong')).to_contain_text('미등록')
            await page.goto(conversation_url)
            await expect(page.locator('.card')).to_contain_text('본인의 OpenAI API 키를 등록')
            self.assertEqual(await page.locator('[name=message]').count(), 0)
            self.assertFalse(await MemberAPIKey.objects.filter(user=self.user).aexists())
            self.assertEqual(errors, [])
            await context.close(); await browser.close()
        report = {'actual_browser_and_native_hermes_http': True, 'upstream': 'explicit_synthetic_no_real_billing',
                  'initial_date_time_duration_topic_form': True, 'explicit_year_and_kst_reached_model': True,
                  'key_encrypted_and_not_redisplayed': True, 'owned_multiturn_and_reload': True,
                  'member_folder_copy': True, 'foreign_conversation_denied': True,
                  'key_delete_blocks_future_send': True, 'mobile_overflow': False, 'page_errors': errors}
        (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))

    async def test_polling_displays_completion_without_reload_or_losing_draft(self):
        from .credentials import save_key
        await sync_to_async(save_key)(self.user, 'sk-' + 'synthetic-polling-member' * 2)
        prep = await Preparation.objects.acreate(user=self.user, title='자동 응답 표시 합성 테스트')
        turn = await PreparationTurn.objects.acreate(preparation=prep, request_id=uuid.uuid4(),
                user_text='합성 대기 요청', status='running')
        output = Path(__file__).resolve().parents[3] / 'evidence/preparation-browser'
        output.mkdir(parents=True, exist_ok=True)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            page = await browser.new_page(viewport={'width': 390, 'height': 844})
            errors, requests = [], []
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            page.on('request', lambda req: requests.append((req.method, req.url)) if '/prepare/' in req.url else None)
            await page.goto(self.live_server_url + '/accounts/login/')
            await page.locator('[name=login]').fill(self.user.email)
            await page.locator('[name=password]').fill('synthetic-password')
            await page.get_by_role('button', name='로그인', exact=True).click()
            await page.goto(self.live_server_url + f'/prepare/{prep.pk}/')
            await expect(page.locator('#preparation-turns')).to_contain_text('자동으로 표시')
            await expect(page.locator('#response-check')).to_be_hidden()
            await page.locator('[name=message]').fill('아직 보내지 않은 수정 초안')
            origin = await page.evaluate('performance.timeOrigin')
            nonce = await page.locator('[name=request_id]').input_value()
            from .test_chat_rendering import SAMPLE
            rich_reply = ('## 합성 완료: 자동 표시된 강의안\n\n' + SAMPLE +
                '\n## 학습자 실습지\n오늘 할 일: 유튜브 앱을 열어요.\n\n'
                '### 1. 유튜브 앱을 찾아보세요\n빨간 바탕에 흰 삼각형 모양을 찾으세요.\n\n'
                '### 2. 유튜브 앱을 한 번 누르세요\n유튜브 화면이 열리면 성공입니다.\n\n'
                '## 강사용 화면 준비\n실제 스마트폰 캡처를 준비해 주세요.\n\n' +
                '\n| 순서 | 활동 | 준비물 | 확인 사항 |\n| --- | --- | --- | --- |\n| 1 | 채널 만들기 | 스마트폰 | 화면 확인 |\n' +
                '\n```text\n' + 'long-code-without-spaces-' * 30 + '\n```\n' +
                '\n![외부 이미지 설명](https://tracking.invalid/pixel)\n')
            await PreparationTurn.objects.filter(pk=turn.pk).aupdate(status='succeeded', assistant_text=rich_reply)
            await expect(page.locator('#preparation-turns')).to_contain_text('자동 표시된 강의안', timeout=15000)
            await expect(page.locator('#response-status')).to_contain_text('완료된 답변')
            await expect(page.locator('#response-check')).to_be_hidden()
            self.assertEqual(await page.locator('[name=message]').input_value(), '아직 보내지 않은 수정 초안')
            self.assertEqual(await page.locator('[name=request_id]').input_value(), nonce)
            self.assertEqual(await page.evaluate('performance.timeOrigin'), origin)
            self.assertTrue(await page.locator('[name=message]').evaluate('el => el === document.activeElement'))
            await expect(page.locator('.chat-message--assistant strong')).to_contain_text('유튜브 채널')
            await expect(page.locator('.markdown-content table')).to_have_count(2)
            self.assertEqual(await page.locator('.learner-step').count(), 2)
            self.assertEqual(await page.locator('.learner-step p').first.evaluate('el => getComputedStyle(el).fontSize'), '24px')
            self.assertEqual(await page.locator('.message-bubble img, .message-bubble script').count(), 0)
            for width, suffix in [(390, 'mobile'), (1280, 'desktop')]:
                await page.set_viewport_size({'width': width, 'height': 900})
                self.assertTrue(await page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                self.assertEqual(await page.locator('.learner-step p').first.evaluate('el => getComputedStyle(el).fontSize'), '24px')
                user_box = await page.locator('.chat-message--user').bounding_box()
                assistant_box = await page.locator('.chat-message--assistant').bounding_box()
                self.assertGreater(user_box['x'], assistant_box['x'])
                self.assertAlmostEqual(user_box['x'] + user_box['width'], assistant_box['x'] + assistant_box['width'], delta=2)
                await page.locator('#preparation-turns').screenshot(path=str(output / f'chat-markdown-{suffix}.png'))
            count = len(requests)
            await asyncio.sleep(2.3)
            self.assertEqual(len(requests), count, 'Completed polling must stop')
            await page.screenshot(path=str(output / 'automatic-response-mobile.png'), full_page=True)

            # A connection failure offers read-only retry; it never resubmits inference.
            turn2 = await PreparationTurn.objects.acreate(preparation=prep, request_id=uuid.uuid4(),
                    user_text='합성 실패 요청', status='running')
            async def unavailable(route):
                await route.fulfill(status=503, body='synthetic connection interruption')
            pattern = '**/prepare/*/status/'
            await page.route(pattern, unavailable)
            await page.reload()
            await page.locator('[name=message]').fill('연결 중단 중에도 유지할 초안')
            await expect(page.locator('#response-check')).to_be_visible(timeout=15000)
            await expect(page.locator('#response-status')).to_contain_text('로그인·연결 상태', timeout=15000)
            await PreparationTurn.objects.filter(pk=turn2.pk).aupdate(status='failed', error='합성 모델 연결 실패')
            await page.unroute(pattern)
            await page.locator('#response-check').click()
            await expect(page.locator('#preparation-turns')).to_contain_text('합성 모델 연결 실패', timeout=15000)
            await expect(page.locator('#response-status')).to_contain_text('오류 안내')
            self.assertEqual(await page.locator('[name=message]').input_value(), '연결 중단 중에도 유지할 초안')
            self.assertTrue(all(method == 'GET' for method, url in requests))
            self.assertEqual(SEEN, [], 'Result polling must not reach the provider')
            self.assertEqual(errors, [])
            self.assertTrue(await page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            await browser.close()
        (output / 'polling-report.json').write_text(json.dumps({
            'automatic_success_and_failure_display': True, 'no_page_reload_on_completion': True,
            'unsent_draft_nonce_and_focus_preserved': True, 'polling_stops_after_completion': True,
            'connection_failure_read_only_retry': True, 'provider_calls': len(SEEN)}, indent=2))

    async def test_human_approval_freezes_versions_without_inference(self):
        from .credentials import save_key
        await sync_to_async(save_key)(self.user, 'sk-' + 'synthetic-approval-member' * 2)
        prep = await Preparation.objects.acreate(user=self.user, title='합성 강의 최종 승인')
        original = '## 강의안\n\n**첫 확정 자료**\n\n## 학습자 실습지\n1. 채널 만들기'
        await PreparationTurn.objects.acreate(preparation=prep, request_id=uuid.uuid4(),
            user_text='첫 강의 준비', assistant_text=original, status='succeeded')
        output = Path(__file__).resolve().parents[3] / 'evidence/preparation-browser'
        output.mkdir(parents=True, exist_ok=True)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            context = await browser.new_context(viewport={'width': 390, 'height': 844})
            page = await context.new_page()
            await page.goto(self.live_server_url+'/accounts/login/')
            await page.locator('[name=login]').fill(self.user.email)
            await page.locator('[name=password]').fill('synthetic-password')
            await page.get_by_role('button', name='로그인', exact=True).click()
            own_url = self.live_server_url+f'/prepare/{prep.pk}/'
            await page.goto(own_url)
            await page.locator('[name=message]').fill('아직 보내지 않은 수정')
            await page.get_by_role('button', name='최종 승인', exact=True).click()
            await expect(page.locator('#response-status')).to_contain_text('미전송 수정 내용')
            self.assertFalse(await PreparationApproval.objects.filter(preparation=prep).aexists())
            await page.locator('[name=message]').fill('')
            await page.get_by_role('button', name='최종 승인', exact=True).click()
            await expect(page.locator('.approval-summary')).to_contain_text('수업에 사용할 강의안을 저장했어요')
            await page.locator('.approval-history summary').click()
            await expect(page.locator('.approval-history').get_by_text('확정본 v1', exact=True)).to_be_visible()
            first_url = page.url
            first = await PreparationApproval.objects.aget(preparation=prep, version=1)
            self.assertTrue(first.archived)
            self.assertEqual(first.snapshot['content'], original)
            await page.screenshot(path=str(output/'approved-v1-mobile.png'), full_page=True)

            await PreparationTurn.objects.acreate(preparation=prep, request_id=uuid.uuid4(),
                user_text='수정 요청', assistant_text='## 수정한 두 번째 초안', status='succeeded')
            await page.goto(own_url)
            await expect(page.locator('.approval-summary')).to_contain_text('새 초안')
            # A second tab must not approve material replaced by a newer answer.
            stale = await context.new_page()
            await stale.goto(own_url)
            await PreparationTurn.objects.acreate(preparation=prep, request_id=uuid.uuid4(),
                user_text='한 번 더 수정', assistant_text='## 최신 세 번째 자료', status='succeeded')
            response_future = stale.expect_response(lambda r: r.url.endswith('/approve/'))
            async with response_future as info:
                await stale.get_by_role('button', name='최종 승인', exact=True).click()
            self.assertEqual((await info.value).status, 409)
            self.assertEqual(await PreparationApproval.objects.filter(preparation=prep).acount(), 1)
            await expect(stale.locator('[role=alert]')).to_contain_text('더 최신 요청')
            await stale.get_by_role('button', name='최종 승인', exact=True).click()
            await expect(stale.locator('.approval-summary')).to_contain_text('수업에 사용할 강의안을 저장했어요')
            await stale.locator('.approval-history summary').click()
            await expect(stale.locator('.approval-history').get_by_text('확정본 v2', exact=True)).to_be_visible()
            await page.goto(first_url)
            await expect(page.locator('.approved-material')).to_contain_text('첫 확정 자료')
            self.assertNotIn('최신 세 번째 자료', await page.locator('.approved-material').inner_text())
            self.assertTrue(await page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            self.assertEqual(SEEN, [])
            await browser.close()
