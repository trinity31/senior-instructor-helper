"""Mobile lecture geometry using actual owner preview/image serving; no inference."""
import io
import tempfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw
from django.conf import settings
from django.test import LiveServerTestCase,override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from playwright.async_api import async_playwright,expect
from .models import User,Worksheet
from . import worksheet_service as ws


class MobileLectureTests(LiveServerTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        override=override_settings(SENIOR_DATA_ROOT=Path(self.tmp.name)/'data',
            ACCOUNT_EMAIL_VERIFICATION='none',AUTH_MAIL_READY=False,SITE_URL=self.live_server_url)
        override.enable();self.addCleanup(override.disable)
        self.user=User.objects.create_user('mobile-lecture@example.test','synthetic-password')
        self.client.force_login(self.user);self.cookie=self.client.cookies[settings.SESSION_COOKIE_NAME].value
        self.sheet=Worksheet.objects.create(owner=self.user,title='합성 모바일 강의 검증')
        for n in range(2):
            out=io.BytesIO();im=Image.new('RGB',(400,800),'#dce8fa')
            ImageDraw.Draw(im).text((20,30),f'SYNTHETIC TEST {n} / NOT A PHONE CAPTURE',fill='black');im.save(out,'PNG')
            self.sheet=ws.upload_image(self.user,self.sheet.pk,self.sheet.revision,
                SimpleUploadedFile(f'synthetic-{n}.png',out.getvalue()))
            self.sheet.steps[-1].update(heading="검색창에 '뮤즈'를 입력하세요.",caption='',marker={'x':.5,'y':.2,'r':.08})
            self.sheet.save(update_fields=['steps'])
        self.final=ws.approve(self.user,self.sheet.pk,ws.review_token(self.sheet,ws.snapshot(self.sheet)))

    async def test_mobile_image_text_single_navigation_row_and_restore(self):
        out=settings.BASE_DIR/'evidence/mobile-lecture';out.mkdir(parents=True,exist_ok=True)
        before=self.final.content_hash;posts=[];errors=[]
        with patch('deploy.native_runner.generate',side_effect=AssertionError('No inference')) as provider:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True)
                try:
                    context=await browser.new_context(is_mobile=True,has_touch=True)
                    await context.add_cookies([{'name':settings.SESSION_COOKIE_NAME,'value':self.cookie,'url':self.live_server_url}])
                    page=await context.new_page()
                    page.on('request',lambda req:posts.append(req.url) if req.method=='POST' else None)
                    page.on('pageerror',lambda err:errors.append(str(err)))
                    await page.goto(self.live_server_url+f'/worksheets/{self.sheet.pk}/approved/{self.final.pk}/')
                    await page.evaluate('() => {document.documentElement.requestFullscreen=undefined;}')
                    await expect(page.locator('#worksheet-step-jump')).to_be_visible()
                    for width,height in [(390,844),(320,640),(430,932),(844,390)]:
                        await page.set_viewport_size({'width':width,'height':height})
                        await page.get_by_role('button',name='강의 시작',exact=True).click()
                        await page.evaluate('() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
                        await expect(page.locator('#worksheet-step-jump')).to_be_hidden()
                        assert not await page.get_by_text('바로 이동',exact=False).is_visible()
                        ids=['worksheet-step-prev','worksheet-step-position','worksheet-step-next','worksheet-lecture-start']
                        boxes=[await page.locator('#'+name).bounding_box() for name in ids]
                        assert all(box is not None for box in boxes)
                        assert max(b['y']+b['height']/2 for b in boxes)-min(b['y']+b['height']/2 for b in boxes)<3,boxes
                        assert all(boxes[i]['x']+boxes[i]['width']<=boxes[i+1]['x']+1 for i in range(3)),boxes
                        slide=page.locator('.worksheet-page-step:visible')
                        image=slide.locator('.preview-image img')
                        await image.evaluate('(im)=>im.decode()')
                        font=await slide.locator('h2').evaluate('e=>parseFloat(getComputedStyle(e).fontSize)')
                        assert 20<=font<=32,font
                        ibox=await image.bounding_box();overlay=await slide.locator('.marker-layer').bounding_box()
                        assert abs(ibox['width']-overlay['width'])<1 and abs(ibox['height']-overlay['height'])<1
                        if height>width:assert ibox['width']>=width*.5,ibox
                        assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                        await page.screenshot(path=str(out/f'mobile-{width}x{height}.png'))
                        await page.locator('#worksheet-step-next').click()
                        await expect(page.locator('#worksheet-step-position')).to_have_text('2 / 2')
                        await page.locator('#worksheet-step-prev').click()
                        await page.locator('#worksheet-font-scale').evaluate("e=>{e.value='140';e.dispatchEvent(new Event('input',{bubbles:true}));}")
                        await page.evaluate('() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
                        assert await slide.locator('h2').evaluate('e=>parseFloat(getComputedStyle(e).fontSize)')>font
                        await page.locator('#worksheet-font-scale').evaluate("e=>{e.value='100';e.dispatchEvent(new Event('input',{bubbles:true}));}")
                        await page.get_by_role('button',name='강의 종료',exact=True).click()
                        await expect(page.locator('#worksheet-step-jump')).to_be_visible()
                    await context.close()
                finally:await browser.close()
            provider.assert_not_called()
        await self.final.arefresh_from_db();self.assertEqual(self.final.content_hash,before)
        self.assertEqual(posts,[]);self.assertEqual(errors,[])
