"""Full browser feature test with labeled synthetic images and synthetic AI transport."""
import os, tempfile, json, asyncio
from playwright.async_api import expect
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw
from django.test import LiveServerTestCase,override_settings
from playwright.async_api import async_playwright
from .models import User,Worksheet,WorksheetImage,WorksheetApproval
from .credentials import save_key
from .worksheet_browser_journey import exercise_worksheet


class WorksheetBrowserTests(LiveServerTestCase):
    host='127.0.0.1'
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=tempfile.gettempdir());self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name);master=root/'master';master.write_bytes(os.urandom(32));master.chmod(0o600)
        self.policy=override_settings(SENIOR_DATA_ROOT=root/'data',SENIOR_MASTER_KEY_PATH=str(master),
            ACCOUNT_EMAIL_VERIFICATION='none',AUTH_MAIL_READY=False,SITE_URL=self.live_server_url)
        self.policy.enable();self.addCleanup(self.policy.disable)
        self.user=User.objects.create_user('worksheet-browser@example.test','synthetic-password')
        self.other=User.objects.create_user('worksheet-other@example.test','synthetic-password')
        save_key(self.user,'sk-'+'synthetic-worksheet-browser'*2)
        self.images=[]
        for n,color in enumerate(['#d5e4ed','#e7dfbb']):
            p=root/f'synthetic-test-{n}.png';im=Image.new('RGB',(400,800),color)
            draw=ImageDraw.Draw(im);draw.text((20,30),'TEST IMAGE / NOT AN APP SCREEN',fill='black')
            draw.rectangle((80,200,250,360),outline='black',width=3);im.save(p);self.images.append(p)

    async def open_editor(self, browser):
        page=await browser.new_page()
        await page.goto(self.live_server_url+'/accounts/login/')
        await page.locator('[name=login]').fill(self.user.email)
        await page.locator('[name=password]').fill('synthetic-password')
        await page.get_by_role('button',name='로그인',exact=True).click()
        await expect(page).to_have_url(self.live_server_url+'/home/')
        await page.goto(self.live_server_url+'/worksheets/')
        await page.get_by_role('link',name='새 그림 실습지 만들기',exact=True).click()
        await page.locator('[name=title]').fill('합성 회귀 실습지')
        await page.get_by_role('button',name='그림 실습지 만들기',exact=True).click()
        await expect(page.locator('#worksheet-editor')).to_have_attribute('data-ready','true')
        return page

    async def test_anonymous_shared_lecture_copy_revoke_and_rotation(self):
        from .worksheet_sharing_journey import exercise_sharing
        with patch('deploy.native_runner.generate') as provider:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True)
                try:
                    page=await self.open_editor(browser)
                    await page.locator('#screenshots').set_input_files([str(p) for p in self.images])
                    await expect(page.locator('#worksheet-status')).to_contain_text('2장 업로드 완료')
                    await page.locator('.step-heading').nth(0).fill('유튜브 앱을 한 번 누르세요.')
                    await page.locator('.step-heading').nth(1).fill('화면을 확인하세요.')
                    await page.locator('.step-caption').first.fill('빨간 아이콘입니다.')
                    await page.locator('.image-stage').first.focus();await page.locator('.image-stage').first.press('Enter')
                    await page.locator('#preview-worksheet').click()
                    await page.get_by_role('button',name='실습지 최종 승인',exact=True).click()
                    approval=await WorksheetApproval.objects.aget(worksheet__owner_id=self.user.pk)
                    before=approval.content_hash
                    await exercise_sharing(page,browser,self.live_server_url)
                    await approval.arefresh_from_db();self.assertEqual(approval.content_hash,before)
                    provider.assert_not_called()
                finally:await browser.close()

    async def test_manual_fullscreen_lecture_zoom_font_and_fallback_preserve_approval(self):
        from .worksheet_lecture_journey import exercise_lecture
        with patch('deploy.native_runner.generate') as provider:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True)
                try:
                    page=await self.open_editor(browser)
                    await page.locator('#screenshots').set_input_files([str(p) for p in self.images])
                    await expect(page.locator('#worksheet-status')).to_contain_text('2장 업로드 완료')
                    await page.locator('.step-heading').nth(0).fill('유튜브 앱을 한 번 누르세요.')
                    await page.locator('.step-heading').nth(1).fill('화면을 확인하세요.')
                    await page.locator('.step-caption').first.fill('빨간 바탕에 흰 삼각형이 있는 아이콘입니다.')
                    await page.locator('.image-stage').first.focus();await page.locator('.image-stage').first.press('Enter')
                    await page.locator('#preview-worksheet').click()
                    await page.get_by_role('button',name='실습지 최종 승인',exact=True).click()
                    approval=await WorksheetApproval.objects.aget(worksheet__owner_id=self.user.pk)
                    before=approval.content_hash
                    await exercise_lecture(page)
                    await approval.arefresh_from_db();self.assertEqual(approval.content_hash,before)
                    provider.assert_not_called()
                finally:
                    await browser.close()

    async def test_thirty_step_viewer_navigation_print_and_approved_integrity(self):
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True)
            try:
                page=await self.open_editor(browser)
                raw=self.images[0].read_bytes()
                await page.locator('#screenshots').set_input_files([
                    {'name':f'test-{n:02}.png','mimeType':'image/png','buffer':raw} for n in range(30)])
                await expect(page.locator('#worksheet-status')).to_contain_text('30장 업로드 완료',timeout=60000)
                await page.locator('.edit-step').evaluate_all('''cards=>cards.forEach((card,i)=>{
                    const input=card.querySelector('.step-heading');input.value=`${i+1}번째 동작`;
                    input.dispatchEvent(new Event('input',{bubbles:true}));
                })''')
                await page.locator('#preview-worksheet').click()
                await expect(page.locator('.worksheet-page-step:visible')).to_have_count(1)
                await expect(page.locator('#worksheet-step-position')).to_have_text('1 / 30')
                await expect(page.locator('#worksheet-step-prev')).to_be_disabled()
                posts=[];page.on('request',lambda r:posts.append(r.url) if r.method=='POST' else None)
                await page.locator('#worksheet-step-next').click()
                await expect(page.locator('.worksheet-page-step:visible h2')).to_have_text('2. 2번째 동작')
                await page.locator('.worksheet-document').focus();await page.keyboard.press('ArrowRight')
                await expect(page.locator('#worksheet-step-position')).to_have_text('3 / 30')
                await page.keyboard.press('ArrowLeft')
                await expect(page.locator('#worksheet-step-position')).to_have_text('2 / 30')
                await page.locator('#worksheet-step-jump').select_option('30')
                await expect(page.locator('.worksheet-page-step:visible h2')).to_have_text('30. 30번째 동작')
                await expect(page.locator('#worksheet-step-next')).to_be_disabled()
                await page.locator('#worksheet-view-all').click()
                await expect(page.locator('.worksheet-page-step:visible')).to_have_count(30)
                await page.locator('#worksheet-view-all').click()
                await expect(page.locator('.worksheet-page-step:visible')).to_have_count(1)
                await page.locator('#worksheet-step-jump').select_option('1')
                await page.set_viewport_size({'width':390,'height':844})
                viewer=page.locator('.worksheet-document')
                await viewer.dispatch_event('touchstart',{'touches':[{'identifier':1,'clientX':300,'clientY':200}]})
                await viewer.dispatch_event('touchend',{'changedTouches':[{'identifier':1,'clientX':100,'clientY':205}]})
                await expect(page.locator('#worksheet-step-position')).to_have_text('2 / 30')
                await viewer.dispatch_event('touchstart',{'touches':[{'identifier':1,'clientX':100,'clientY':200}]})
                await viewer.dispatch_event('touchend',{'changedTouches':[{'identifier':1,'clientX':105,'clientY':400}]})
                await expect(page.locator('#worksheet-step-position')).to_have_text('2 / 30')
                self.assertTrue(await page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                await page.emulate_media(media='print')
                await expect(page.locator('.worksheet-page-step:visible')).to_have_count(30)
                await expect(page.locator('#worksheet-viewer-controls')).to_be_hidden()
                await page.emulate_media(media='screen')
                await expect(page.locator('.worksheet-page-step:visible')).to_have_count(1)
                self.assertEqual(posts,[],'Viewing must not POST or call inference')
                await page.get_by_role('button',name='실습지 최종 승인',exact=True).click()
                await expect(page.locator('#worksheet-step-position')).to_have_text('1 / 30')
                approval=await WorksheetApproval.objects.aget(worksheet__owner_id=self.user.pk)
                before=approval.content_hash
                await page.locator('#worksheet-step-jump').select_option('30')
                await page.locator('#worksheet-step-prev').click()
                await expect(page.locator('#worksheet-step-position')).to_have_text('29 / 30')
                await approval.arefresh_from_db();self.assertEqual(approval.content_hash,before)
                self.assertEqual(len(approval.snapshot['steps']),30)
                self.assertEqual(len(posts),1,'Only explicit approval may POST')
            finally:
                await browser.close()

    async def test_filename_numbers_sort_upload_batches_without_reordering_existing_steps(self):
        import re
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True)
            try:
                page=await self.open_editor(browser)
                names=[]
                async def capture_upload(route):
                    match=re.search(br'filename="([^"]+)"',route.request.post_data_buffer)
                    names.append(match.group(1).decode('utf-8'))
                    await route.continue_()
                await page.route('**/upload/',capture_upload)
                def selection(filenames):
                    return [{'name':name,'mimeType':'image/png','buffer':self.images[i%len(self.images)].read_bytes()}
                            for i,name in enumerate(filenames)]
                await page.locator('#screenshots').set_input_files(selection(['화면_10.png','화면_2.png','화면_1.png','화면_02.png']))
                await expect(page.locator('#worksheet-status')).to_contain_text('4장 업로드 완료')
                self.assertEqual(names,['화면_1.png','화면_2.png','화면_02.png','화면_10.png'])
                await page.locator('.step-caption').first.fill('수동으로 정한 기존 순서 유지')
                await page.locator('.move-down').first.click()
                before=await page.locator('.edit-step').evaluate_all('els=>els.map(el=>el.dataset.stepId)')
                await page.locator('#screenshots').set_input_files(selection(['추가_10.png','추가_2.png','추가_1.png']))
                await expect(page.locator('#worksheet-status')).to_contain_text('3장 업로드 완료')
                self.assertEqual(names[-3:],['추가_1.png','추가_2.png','추가_10.png'])
                after=await page.locator('.edit-step').evaluate_all('els=>els.map(el=>el.dataset.stepId)')
                self.assertEqual(after[:len(before)],before)
                await page.reload()
                await expect(page.locator('.edit-step')).to_have_count(7)
                self.assertEqual((await page.locator('.edit-step').evaluate_all('els=>els.map(el=>el.dataset.stepId)'))[:len(before)],before)
                await expect(page.locator('.step-caption').nth(1)).to_have_value('수동으로 정한 기존 순서 유지')
            finally:
                await browser.close()

    async def test_action_is_larger_than_supporting_text_on_screen_and_print(self):
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True)
            try:
                page=await self.open_editor(browser)
                await page.locator('#screenshots').set_input_files(str(self.images[0]))
                await expect(page.locator('#worksheet-status')).to_contain_text('1장 업로드 완료')
                await page.locator('.step-heading').fill('유튜브 앱을 한 번 누르세요.')
                await page.locator('.step-caption').fill('빨간 바탕에 흰 삼각형이 있는 아이콘입니다.')
                await page.locator('#preview-worksheet').click()
                await expect(page.locator('.supporting-caption')).to_have_count(1)
                for width in [1280,390]:
                    await page.set_viewport_size({'width':width,'height':900})
                    sizes=await page.locator('.worksheet-page-step').evaluate('''el=>({
                        action:parseFloat(getComputedStyle(el.querySelector('h2')).fontSize),
                        detail:parseFloat(getComputedStyle(el.querySelector('.supporting-caption')).fontSize)
                    })''')
                    self.assertGreater(sizes['action'],sizes['detail']);self.assertGreaterEqual(sizes['detail'],18)
                    self.assertTrue(await page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                await page.emulate_media(media='print')
                sizes=await page.locator('.worksheet-page-step').evaluate('''el=>({
                    action:parseFloat(getComputedStyle(el.querySelector('h2')).fontSize),
                    detail:parseFloat(getComputedStyle(el.querySelector('.supporting-caption')).fontSize)
                })''')
                self.assertGreater(sizes['action'],sizes['detail']);self.assertGreaterEqual(sizes['detail'],18)
            finally:
                await browser.close()

    async def test_multi_upload_rerender_keeps_controls_busy_and_preserves_edits(self):
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True)
            try:
                page=await self.open_editor(browser)
                await page.locator('#screenshots').set_input_files(str(self.images[0]))
                await expect(page.locator('#worksheet-status')).to_contain_text('1장 업로드 완료')
                await page.locator('.step-caption').fill('업로드 전 작성한 문장')
                waiting=asyncio.Event();release=asyncio.Event();uploads=0
                async def delay_second(route):
                    nonlocal uploads
                    uploads+=1
                    if uploads==2:
                        waiting.set();await release.wait()
                    await route.continue_()
                await page.route('**/upload/',delay_second)
                await page.locator('#screenshots').set_input_files([str(p) for p in self.images])
                await asyncio.wait_for(waiting.wait(),15)
                try:
                    await expect(page.locator('.edit-step')).to_have_count(2)
                    self.assertEqual(await page.locator('#worksheet-editor input:enabled, #worksheet-editor textarea:enabled, #worksheet-editor button:enabled').count(),0)
                    # Even dispatched events must not mutate data while busy.
                    await page.locator('.edit-step').first.evaluate("""card=>{
                        for(const selector of ['.step-heading','.step-caption','.marker-size']){
                            const el=card.querySelector(selector);el.value='12';el.dispatchEvent(new Event('input',{bubbles:true}));
                        }
                        for(const selector of ['.clear-marker','.move-down','.ai-apply','.remove-step'])
                            card.querySelector(selector).dispatchEvent(new MouseEvent('click',{bubbles:true}));
                    }""")
                finally:
                    release.set()
                await expect(page.locator('#worksheet-status')).to_contain_text('2장 업로드 완료')
                await expect(page.locator('.edit-step')).to_have_count(3)
                await expect(page.locator('.step-caption').first).to_have_value('업로드 전 작성한 문장')
                await expect(page.locator('.step-heading').first).to_have_value('')
                await expect(page.locator('.step-caption').first).to_be_enabled()
                await page.locator('.step-caption').first.fill('업로드 후 작성한 문장')
                await page.locator('#save-worksheet').click()
                await expect(page.locator('#worksheet-status')).to_contain_text('저장했습니다')
                await page.reload()
                await expect(page.locator('.step-caption').first).to_have_value('업로드 후 작성한 문장')
            finally:
                await browser.close()

    async def test_rewrite_transport_loss_reuses_attempt_after_rerender(self):
        for original in ['앱에 접근하여 진입합니다.', ' \n앱에 접근하여 진입합니다.\n ',
                         '\u0085 \n앱에 접근하여 진입합니다.\n \u001c']:
            with self.subTest(original=repr(original)):
                await self.assert_rewrite_retry_after_save(original)

    async def assert_rewrite_retry_after_save(self, original):
        with patch('deploy.native_runner.generate',return_value={'text':'앱을 한 번 누르세요.'}) as provider:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True)
                try:
                    page=await self.open_editor(browser)
                    await page.locator('#screenshots').set_input_files(str(self.images[0]))
                    await expect(page.locator('#worksheet-status')).to_contain_text('1장 업로드 완료')
                    await page.locator('.step-caption').fill(original)
                    requests=[]
                    async def lose_first_response(route):
                        requests.append(route.request.post_data_json)
                        # Dispatch to the real local view, then lose its completed response.
                        if len(requests) in (1,4):
                            response=await route.fetch()
                            self.assertEqual(response.status,200)
                            self.assertEqual((await response.json())['suggestion'],'앱을 한 번 누르세요.')
                            await route.abort('failed')
                        else:
                            await route.continue_()
                    await page.route('**/rewrite/',lose_first_response)
                    await page.locator('.ai-rewrite').click()
                    await expect(page.locator('.ai-rewrite')).to_be_enabled()
                    await expect(page.locator('.ai-result')).to_be_hidden()
                    self.assertEqual(provider.call_count,1)
                    # A save replaces step objects and DOM; changing back must still recover.
                    await page.locator('.step-caption').fill('임시로 고친 문장')
                    await page.locator('.step-caption').fill(original)
                    await page.locator('#save-worksheet').click()
                    await expect(page.locator('#worksheet-status')).to_contain_text('저장했습니다')
                    await expect(page.locator('.step-caption')).to_have_value(original.strip())
                    await page.locator('.ai-rewrite').click()
                    await expect(page.locator('.ai-result')).to_be_visible()
                    self.assertEqual(len(requests),2)
                    self.assertEqual(requests[0]['text'],original)
                    self.assertEqual(requests[1]['text'],original.strip())
                    self.assertEqual(requests[0]['request_id'],requests[1]['request_id'])
                    self.assertEqual(provider.call_count,1)
                    # Unchanged text is recovery, not a fresh billed generation.
                    await page.locator('.ai-rewrite').click()
                    await expect(page.locator('.ai-rewrite')).to_be_enabled()
                    self.assertEqual(provider.call_count,1)
                    await page.locator('.ai-apply').click()
                    await expect(page.locator('.step-caption')).to_have_value('앱을 한 번 누르세요.')
                    # A genuinely edited source must not inherit the lost attempt on save.
                    await page.locator('.step-caption').fill(' \n다른 원본 문장입니다.\n ')
                    await page.locator('.ai-rewrite').click()
                    await expect(page.locator('.ai-rewrite')).to_be_enabled()
                    self.assertEqual(provider.call_count,2)
                    await page.locator('.step-caption').fill('\u0085\n실제로 변경한 문장입니다.\n\u001c')
                    await page.locator('#save-worksheet').click()
                    await expect(page.locator('#worksheet-status')).to_contain_text('저장했습니다')
                    await page.locator('.ai-rewrite').click()
                    await expect(page.locator('.ai-result')).to_be_visible()
                    self.assertEqual(len(requests),5)
                    self.assertNotEqual(requests[3]['request_id'],requests[4]['request_id'])
                    self.assertEqual(requests[4]['text'],'실제로 변경한 문장입니다.')
                    self.assertEqual(provider.call_count,3)
                finally:
                    await browser.close()

    async def test_optional_action_discloses_gateway_logging_and_retry_scope(self):
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True)
            try:
                page=await self.open_editor(browser)
                await page.locator('#screenshots').set_input_files(str(self.images[0]))
                await expect(page.locator('#worksheet-status')).to_contain_text('1장 업로드 완료')
                disclosure=page.locator('.ai-rewrite + p')
                await expect(disclosure).to_contain_text('Cloudflare AI Gateway')
                await expect(disclosure).to_contain_text('요청·응답 내용은 운영자의 게이트웨이에 기록됩니다')
                await expect(disclosure).to_be_visible()
                retry=page.locator('.help-disclosure')
                await expect(retry.locator('p')).to_be_hidden()
                await retry.locator('summary').click()
                await expect(retry.locator('p')).to_be_visible()
                await expect(retry).to_contain_text('같은 문장')
                await expect(retry).to_contain_text('페이지를 새로 열면')
            finally:
                await browser.close()

    async def test_real_upload_click_resize_reorder_preview_approval_and_private_access(self):
        out=Path(self.tmp.name)/'worksheet-browser-evidence'
        with patch('deploy.native_runner.generate',return_value={'text':'앱을 한 번 누르세요.'}) as model:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True)
                context=await browser.new_context(viewport={'width':1280,'height':900})
                page=await context.new_page();errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)))
                await page.goto(self.live_server_url+'/accounts/login/')
                await page.locator('[name=login]').fill(self.user.email)
                await page.locator('[name=password]').fill('synthetic-password')
                await page.get_by_role('button',name='로그인',exact=True).click()
                result=await exercise_worksheet(page,self.live_server_url,self.images,out,test_ai=True)
                approval=await WorksheetApproval.objects.aget(worksheet_id=result['worksheet_id'])
                self.assertTrue(approval.archived)
                self.assertEqual(len(approval.snapshot['steps']),2)
                self.assertEqual(await WorksheetImage.objects.filter(worksheet_id=result['worksheet_id']).acount(),2)
                self.assertEqual(errors,[])
                other=await browser.new_context()
                other_page=await other.new_page();await other_page.goto(self.live_server_url+'/accounts/login/')
                await other_page.locator('[name=login]').fill(self.other.email)
                await other_page.locator('[name=password]').fill('synthetic-password')
                await other_page.get_by_role('button',name='로그인',exact=True).click()
                for key in ['edit_url','approved_url','image_url']:
                    self.assertEqual((await other.request.get(result[key])).status,404)
                anonymous=await browser.new_context()
                self.assertEqual((await anonymous.request.get(result['image_url'],max_redirects=0)).status,302)
                await browser.close()
            self.assertEqual(model.call_count,1)
            self.assertEqual(model.call_args.kwargs['_purpose'],'worksheet-caption')
            self.assertEqual(model.call_args.args[1],[{'role':'user','content':'앱에 접근하여 진입합니다.'}])
        (out/'report.json').write_text(json.dumps({'real_browser':True,'images':'explicit_synthetic_not_app_captures',
            'upload_click_resize_clear_reorder_save_reload':True,'image_coordinate_scale_and_large_type':True,
            'ai_candidate_review_before_apply':'synthetic_only','snapshot_images_and_markers_immutable':True,
            'foreign_and_anonymous_denied':True,'page_errors':errors},ensure_ascii=False,indent=2))
