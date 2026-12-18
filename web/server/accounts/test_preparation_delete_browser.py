"""Local synthetic browser deletion: real CSRF, native SessionDB, no model I/O."""
import hashlib
import json
from pathlib import Path
import tempfile
import uuid
from unittest.mock import patch
from asgiref.sync import sync_to_async
from django.test import LiveServerTestCase, override_settings
from django.conf import settings
from playwright.async_api import async_playwright, expect
from deploy import native_history
from .models import User, Preparation, PreparationTurn, Worksheet, WorksheetShare


class PreparationDeleteBrowserTests(LiveServerTestCase):
    host = '127.0.0.1'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=tempfile.gettempdir(),prefix='delete-browser-')
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)/'data'
        self.policy = override_settings(SENIOR_DATA_ROOT=self.data, ACCOUNT_EMAIL_VERIFICATION='none',
            AUTH_MAIL_READY=False, SITE_URL=self.live_server_url)
        self.policy.enable(); self.addCleanup(self.policy.disable)
        self.user = User.objects.create_user('synthetic-delete-browser@example.test','fixture-password')
        self.client.force_login(self.user)
        self.cookie = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        self.preps = []
        self.linked = {}
        Worksheet.objects.create(owner=self.user,title='보존할 별도 합성 실습지')
        for backend in ['legacy','hermes']:
            prep = Preparation.objects.create(user=self.user,title=f'{backend} 합성 삭제 수업',
                history_backend=backend,hermes_session_id=uuid.uuid4() if backend=='hermes' else None)
            turn = PreparationTurn.objects.create(preparation=prep,request_id=uuid.uuid4(),
                user_text='합성 질문',assistant_text='합성 답변',status='succeeded')
            if backend=='hermes':
                revision = uuid.uuid4()
                digest = hashlib.sha256('합성 질문'.encode()).hexdigest()
                receipt = native_history.commit(self.data,str(self.user.pk),str(prep.pk),str(prep.hermes_session_id),
                    turn_id=str(turn.pk),input_hash=digest,key_revision=str(revision),
                    user_text='합성 질문',assistant_text='합성 답변')
                turn.user_text = ''; turn.assistant_text = ''; turn.native_phase = 'committed'
                turn.input_hash=digest; turn.key_revision=revision; turn.response_hash=receipt['response_hash']
                turn.native_user_message_id=receipt['user_message_id'];turn.native_assistant_message_id=receipt['assistant_message_id']
                turn.save()
            from . import worksheet_service as ws
            from .approval_service import approve_latest, approval_token
            from django.core.files.uploadedfile import SimpleUploadedFile
            from PIL import Image
            import io
            lesson = approve_latest(self.user,prep.pk,approval_token(prep,turn))
            sheet = Worksheet.objects.create(owner=self.user,preparation=prep,title='연결 합성 실습지')
            output=io.BytesIO();Image.new('RGB',(64,64),'white').save(output,'PNG')
            sheet=ws.upload_image(self.user,sheet.pk,sheet.revision,SimpleUploadedFile('fixture.png',output.getvalue()))
            sheet.steps[0]['heading']='합성 화면을 누르세요';sheet.save(update_fields=['steps'])
            final=ws.approve(self.user,sheet.pk,ws.review_token(sheet,ws.snapshot(sheet)))
            share=WorksheetShare.objects.create(approval=final)
            self.linked[prep.pk]=(sheet,final,share,sheet.images.get(),lesson)
            self.preps.append(prep)

    async def test_pending_delete_navigation_and_explicit_retry_finish(self):
        from deploy import preparation_purge
        (settings.BASE_DIR/'evidence/delete/browser').mkdir(parents=True,exist_ok=True)
        prep=self.preps[0];sheet,final,share,image,lesson=self.linked[prep.pk]
        attempts=[];real_purge=preparation_purge.purge
        def fail_once(*args,**kwargs):
            attempts.append(1)
            if len(attempts)==1: raise OSError('synthetic transient cleanup failure')
            return real_purge(*args,**kwargs)
        with patch('deploy.preparation_purge.purge',side_effect=fail_once), patch('deploy.native_runner.generate') as provider:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True)
                try:
                    context=await browser.new_context(viewport={'width':390,'height':900})
                    await context.add_cookies([{'name':settings.SESSION_COOKIE_NAME,'value':self.cookie,'url':self.live_server_url}])
                    page=await context.new_page()
                    await page.goto(self.live_server_url+f'/prepare/{prep.pk}/delete/')
                    await page.locator('[name=confirm_delete]').check()
                    await page.get_by_role('button',name='영구 삭제',exact=True).click()
                    await expect(page.get_by_role('alert')).to_contain_text('자료 삭제를 완료하지 못했습니다.')
                    await page.get_by_role('link',name='취소 · 목록으로',exact=True).click()
                    await expect(page.get_by_role('link',name='삭제 마무리',exact=True)).to_be_visible()
                    await expect(page.get_by_text(prep.title,exact=True)).to_have_count(0)
                    public=self.live_server_url+f'/worksheets/shared/{share.token}/'
                    anonymous=await browser.new_context()
                    self.assertEqual((await anonymous.request.get(public)).status,404)
                    self.assertEqual((await anonymous.request.get(public+f'images/{image.pk}/')).status,404)
                    await page.get_by_role('link',name='삭제 마무리',exact=True).click()
                    await expect(page.get_by_text('삭제가 접수되어 자료 접근이 차단됐습니다. 삭제 마무리가 필요합니다.',exact=True)).to_be_visible()
                    await page.screenshot(path=str(settings.BASE_DIR/'evidence/delete/browser/pending-390.png'),full_page=True)
                    self.assertFalse(await page.locator('[name=confirm_delete]').is_checked())
                    await page.locator('[name=confirm_delete]').check()
                    await page.get_by_role('button',name='삭제 마무리',exact=True).click()
                    await expect(page.get_by_role('heading',name='보존된 준비 대화',exact=True)).to_be_visible()
                    await expect(page.get_by_role('link',name='삭제 마무리',exact=True)).to_have_count(0)
                    stored=await Preparation.objects.aget(pk=prep.pk)
                    self.assertIsNotNone(stored.purged_at)
                    await anonymous.close();await context.close()
                finally: await browser.close()
            provider.assert_not_called()
        self.assertEqual(len(attempts),2)

    async def test_desktop_mobile_cancel_confirm_and_native_store_absence(self):
        out = settings.BASE_DIR/'evidence/delete/browser'
        out.mkdir(parents=True,exist_ok=True)
        errors=[]; evidence=[]
        with patch('deploy.native_runner.generate',side_effect=AssertionError('No inference during deletion')) as provider:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True)
                try:
                    for width,prep in zip([1280,390],self.preps):
                        context = await browser.new_context(viewport={'width':width,'height':900})
                        await context.add_cookies([{'name':settings.SESSION_COOKIE_NAME,'value':self.cookie,'url':self.live_server_url}])
                        page = await context.new_page(); page.on('pageerror',lambda exc:errors.append(str(exc)))
                        sheet,final,share,image,lesson=self.linked[prep.pk]
                        anonymous=await browser.new_context()
                        public=f'/worksheets/shared/{share.token}/'
                        public_image=public+f'images/{image.pk}/'
                        for path in [public,public_image]:
                            self.assertEqual((await anonymous.request.get(self.live_server_url+path)).status,200)
                        self.assertEqual((await context.request.get(self.live_server_url+f'/worksheets/{sheet.pk}/images/{image.pk}/')).status,200)
                        await page.goto(self.live_server_url+'/prepare/')
                        row = page.locator('.preparation-list li').filter(has_text=prep.title)
                        await expect(row.get_by_role('link',name='삭제',exact=True)).to_be_visible()
                        self.assertEqual(await row.locator('a a, a form').count(),0)
                        await row.get_by_role('link',name='삭제',exact=True).click()
                        await expect(page.get_by_role('heading',name='준비 대화 삭제',exact=True)).to_be_visible()
                        self.assertFalse(await page.locator('[name=confirm_delete]').is_checked())
                        await expect(page.get_by_label('삭제되는 연결 자료')).to_contain_text('이미지: 1개')
                        self.assertNotIn(str(self.user.pk),await page.locator('body').inner_text())
                        self.assertTrue(await page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                        await page.screenshot(path=str(out/f'confirmation-{width}.png'),full_page=True)
                        await page.get_by_role('link',name='취소 · 목록으로',exact=True).click()
                        await expect(page.locator('.resource-title').filter(has_text=prep.title)).to_be_visible()
                        await page.get_by_role('link',name=prep.title,exact=False).first.click()
                        await page.get_by_role('link',name='삭제',exact=True).click()
                        csrf=await page.locator('[name=csrfmiddlewaretoken]').input_value()
                        await page.locator('[name=confirm_delete]').check()
                        await page.get_by_role('button',name='영구 삭제',exact=True).click()
                        await expect(page.get_by_role('heading',name='보존된 준비 대화',exact=True)).to_be_visible()
                        await expect(page.locator('.resource-title').filter(has_text=prep.title)).to_have_count(0)
                        await page.screenshot(path=str(out/f'list-after-{width}.png'),full_page=True)
                        for suffix in ['', 'status/']:
                            response = await context.request.get(self.live_server_url+f'/prepare/{prep.pk}/{suffix}')
                            self.assertEqual(response.status,404)
                        for path in [public,public_image]:
                            self.assertEqual((await anonymous.request.get(self.live_server_url+path)).status,404)
                        for path in [f'/prepare/{prep.pk}/approved/{lesson.pk}/',f'/worksheets/{sheet.pk}/edit/',
                                f'/worksheets/{sheet.pk}/preview/',f'/worksheets/{sheet.pk}/approved/{final.pk}/',
                                f'/worksheets/{sheet.pk}/images/{image.pk}/']:
                            self.assertEqual((await context.request.get(self.live_server_url+path)).status,404)
                        for suffix in ['send/','approve/','worksheet/new/']:
                            response=await context.request.post(self.live_server_url+f'/prepare/{prep.pk}/{suffix}',
                                form={'csrfmiddlewaretoken':csrf,'message':'삭제 뒤 합성 요청','request_id':str(uuid.uuid4())})
                            self.assertEqual(response.status,404)
                        await page.goto(self.live_server_url+'/worksheets/')
                        await expect(page.get_by_text('보존할 별도 합성 실습지',exact=True)).to_be_visible()
                        stored = await Preparation.objects.aget(pk=prep.pk)
                        self.assertIsNotNone(stored.purged_at)
                        if prep.history_backend=='hermes':
                            store = self.data/'users'/str(self.user.pk)/'hermes'/str(prep.hermes_session_id)
                            self.assertFalse(store.exists())
                            value = await sync_to_async(native_history.read)(self.data,str(self.user.pk),str(prep.pk),str(prep.hermes_session_id))
                            self.assertEqual(value,{'pairs':[],'history':[]})
                        evidence.append({'viewport':width,'backend':prep.history_backend,'purged':stored.purged_at is not None})
                        await anonymous.close()
                        await context.close()
                finally: await browser.close()
            provider.assert_not_called()
        self.assertEqual(errors,[])
        (out/'results.json').write_text(json.dumps(evidence,indent=2))
