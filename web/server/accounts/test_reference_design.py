"""Reference-language acceptance using only disposable records and GETs."""
import json
import uuid
from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.test import LiveServerTestCase, override_settings
from playwright.async_api import async_playwright
from .models import User, MemberAPIKey, Preparation, PreparationTurn, Worksheet


@override_settings(ACCOUNT_EMAIL_VERIFICATION='none', AUTH_MAIL_READY=False)
class ReferenceDesignTests(LiveServerTestCase):
    def setUp(self):
        self.user=User.objects.create_user('design-fixture@example.test','synthetic-design-password')
        # Metadata-only fixture: this is deliberately not a usable encrypted provider credential.
        MemberAPIKey.objects.create(user=self.user,encrypted_key=b'ui-only-no-provider')
        self.prep=Preparation.objects.create(user=self.user,title='사진으로 기록하는 하루',lecture_context={
            'starts_at':'2026-12-16T11:00:00+09:00','timezone':'Asia/Seoul','duration_minutes':50,'topic':'스마트폰 사진 촬영'})
        PreparationTurn.objects.create(preparation=self.prep,request_id=uuid.uuid4(),status='succeeded',
            user_text='카메라 앱을 여는 것부터 차근차근 알려 주세요.',
            assistant_text='## 이번 시간의 목표\n카메라 앱을 열고 사진 한 장을 촬영합니다.\n\n### 강사 진행 순서\n1. 홈 화면에서 카메라를 찾습니다.\n2. 화면을 보며 촬영 버튼을 누릅니다.\n\n**성공 확인:** 찍은 사진을 함께 확인합니다.')
        Worksheet.objects.create(owner=self.user,title='카메라 앱 열고 사진 찍기')
        self.client.force_login(self.user)
        self.cookie=self.client.cookies[settings.SESSION_COOKIE_NAME].value

    async def test_workspace_composition_and_responsive_form_preserve_actions(self):
        out=Path(settings.BASE_DIR)/'evidence/workspace-redesign';out.mkdir(parents=True,exist_ok=True)
        sheet=await Worksheet.objects.aget(owner=self.user)
        posts=[];errors=[]
        with patch('deploy.native_runner.generate',side_effect=AssertionError('Design inspection must never generate')) as generate:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True)
                try:
                    context=await browser.new_context()
                    await context.add_cookies([{'name':settings.SESSION_COOKIE_NAME,'value':self.cookie,'url':self.live_server_url}])
                    page=await context.new_page()
                    page.on('request',lambda r:posts.append(r.url) if r.method=='POST' else None)
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    for name,path in [('lessons','/prepare/'),('new','/prepare/new/'),('conversation',f'/prepare/{self.prep.pk}/'),('worksheets','/worksheets/'),('editor',f'/worksheets/{sheet.pk}/edit/'),('key','/prepare/key/'),('account','/home/')]:
                        await page.goto(self.live_server_url+path)
                        await page.evaluate('document.fonts.ready')
                        for width in [1280,390,320]:
                            await page.set_viewport_size({'width':width,'height':900})
                            await page.screenshot(path=str(out/(name+'-'+str(width)+'.png')),full_page=True)
                            self.assertTrue(await page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(name,width))
                            header=await page.locator('body > header').bounding_box()
                            main=await page.locator('main').bounding_box()
                            if width==1280:
                                self.assertEqual(await page.locator('body > header').evaluate('e=>getComputedStyle(e).position'),'fixed')
                                self.assertGreaterEqual(header['height'],890)
                                self.assertLessEqual(header['width'],240)
                                self.assertGreaterEqual(main['x'],header['width'])
                            else:
                                self.assertLess(header['height'],200)
                                self.assertGreaterEqual(main['y'],header['y']+header['height'])
                            self.assertEqual(await page.locator('header nav a').count(),4)
                            if name=='new':
                                fields=[await page.locator('[name='+f+']').bounding_box() for f in ['lesson_date','start_time','duration_minutes']]
                                if width==1280:
                                    self.assertAlmostEqual(fields[0]['y'],fields[1]['y'],delta=2)
                                    self.assertAlmostEqual(fields[1]['y'],fields[2]['y'],delta=2)
                                else:self.assertGreater(fields[1]['y'],fields[0]['y']+fields[0]['height'])
                                self.assertEqual(await page.locator('[name=start_time] option').count(),24)
                                await page.locator('[name=start_time]').select_option('20:00')
                                self.assertGreaterEqual(await page.locator('[name=start_time]').evaluate('e=>parseFloat(getComputedStyle(e).fontSize)'),17)
                                self.assertEqual(await page.locator('input[name=request_id]').count(),1)
                                self.assertEqual(await page.locator('input[name=csrfmiddlewaretoken]').count(),1)
                            if name=='conversation':
                                self.assertEqual(await page.locator('[name=message]').count(),1)
                                await page.locator('[name=message]').fill('아직 보내지 않은 디자인 확인용 요청')
                                await page.locator('#preparation-turns').evaluate('e=>e.scrollTop=e.scrollHeight')
                                self.assertEqual(await page.locator('[name=message]').input_value(),'아직 보내지 않은 디자인 확인용 요청')
                                if width==1280:
                                    send=await page.locator('.chat-composer button[type=submit]').bounding_box()
                                    self.assertLessEqual(send['y']+send['height'],900)
                                    self.assertEqual(await page.locator('#preparation-turns').get_attribute('tabindex'),'0')
                    self.assertEqual(posts,[]);self.assertEqual(errors,[])
                    generate.assert_not_called()
                finally:await browser.close()

    async def test_start_time_select_is_readable_and_preserves_half_hour_values(self):
        out=Path(settings.BASE_DIR)/'evidence/start-time-picker';out.mkdir(parents=True,exist_ok=True)
        expected=[{'value':'','text':'시작 시간을 선택하세요'}]+[
            {'value':f'{minute//60:02d}:{minute%60:02d}','text':f'{minute//60}:{minute%60:02d}'}
            for minute in range(9*60,20*60+1,30)]
        posts=[]
        with patch('deploy.native_runner.generate',side_effect=AssertionError('Picker inspection must never generate')) as generate:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True)
                try:
                    context=await browser.new_context()
                    await context.add_cookies([{'name':settings.SESSION_COOKIE_NAME,'value':self.cookie,'url':self.live_server_url}])
                    page=await context.new_page()
                    page.on('request',lambda r:posts.append(r.url) if r.method=='POST' else None)
                    await page.goto(self.live_server_url+'/prepare/new/')
                    picker=page.get_by_label('시작 시각:',exact=True)
                    self.assertEqual(await picker.evaluate('(el)=>el.tagName'),'SELECT')
                    self.assertEqual(await picker.locator('option').evaluate_all('(items)=>items.map(el=>({value:el.value,text:el.textContent}))'),expected)
                    self.assertEqual(await picker.input_value(),'')
                    for width in [390,1280]:
                        await page.set_viewport_size({'width':width,'height':900})
                        for value in ['09:00','09:30','18:30','19:00','19:30','20:00']:
                            await picker.select_option(value)
                            self.assertEqual(await picker.input_value(),value)
                        await picker.focus()
                        await picker.press('ArrowUp')
                        self.assertEqual(await picker.input_value(),'19:30')
                        metrics=await picker.evaluate('(el)=>({width:el.getBoundingClientRect().width,height:el.getBoundingClientRect().height,font:parseFloat(getComputedStyle(el).fontSize)})')
                        date_box=await page.locator('[name=lesson_date]').bounding_box()
                        self.assertAlmostEqual(metrics['width'],date_box['width'],delta=1)
                        self.assertGreaterEqual(metrics['height'],50)
                        self.assertGreaterEqual(metrics['font'],17)
                        self.assertTrue(await page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                        await page.screenshot(path=str(out/('start-time-'+str(width)+'.png')),full_page=True)
                    self.assertEqual(posts,[])
                    generate.assert_not_called()
                finally:await browser.close()

    async def test_list_creation_and_back_navigation_are_consistent(self):
        out=Path(settings.BASE_DIR)/'evidence/navigation-ux';out.mkdir(parents=True,exist_ok=True)
        posts=[]
        with patch('deploy.native_runner.generate',side_effect=AssertionError('Navigation must never generate')) as generate:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True)
                try:
                    context=await browser.new_context(viewport={'width':390,'height':844})
                    await context.add_cookies([{'name':settings.SESSION_COOKIE_NAME,'value':self.cookie,'url':self.live_server_url}])
                    page=await context.new_page()
                    page.on('request',lambda r:posts.append(r.url) if r.method=='POST' else None)
                    for name,list_path,new_path,label,field,back in [
                        ('lessons','/prepare/','/prepare/new/','다음 강의 준비','lesson_date','준비 대화 목록'),
                        ('worksheets','/worksheets/','/worksheets/new/','새 그림 실습지 만들기','title','실습지 목록')]:
                        await page.goto(self.live_server_url+list_path)
                        self.assertEqual(await page.locator('form').count(),0)
                        rows=page.locator('.resource-row');self.assertEqual(await rows.count(),1)
                        row_box=await rows.first.bounding_box()
                        self.assertGreaterEqual(row_box['height'],64)
                        arrow=rows.first.locator('[aria-hidden=true]')
                        self.assertEqual(await arrow.inner_text(),'>')
                        action=page.get_by_role('link',name=label,exact=True)
                        action_box=await action.bounding_box()
                        self.assertGreater(action_box['y'],row_box['y']+row_box['height'])
                        self.assertLessEqual(action_box['y']+action_box['height'],844)
                        for width in [390,1280]:
                            await page.set_viewport_size({'width':width,'height':844})
                            self.assertTrue(await page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                            await page.screenshot(path=str(out/(name+'-list-'+str(width)+'.png')),full_page=True)
                        href=await rows.first.get_attribute('href')
                        await arrow.click()
                        self.assertEqual(page.url,self.live_server_url+href)
                        await page.get_by_role('link',name=back,exact=True).click()
                        self.assertEqual(page.url,self.live_server_url+list_path)
                        await page.get_by_role('link',name=label,exact=True).click()
                        self.assertEqual(page.url,self.live_server_url+new_path)
                        self.assertEqual(await page.locator('[name='+field+']').count(),1)
                        for width in [390,1280]:
                            await page.set_viewport_size({'width':width,'height':844})
                            self.assertTrue(await page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                            await page.screenshot(path=str(out/(name+'-new-'+str(width)+'.png')),full_page=True)
                        await page.get_by_role('link',name=back,exact=True).click()
                        await page.locator('.resource-row').first.focus()
                        await page.locator('.resource-row').first.press('Enter')
                        self.assertEqual(page.url,self.live_server_url+href)
                    self.assertEqual(posts,[])
                    generate.assert_not_called()
                    self.assertEqual(await Preparation.objects.filter(user=self.user).acount(),1)
                    self.assertEqual(await Worksheet.objects.filter(owner=self.user).acount(),1)
                finally:await browser.close()

    async def test_landing_readable_single_line_heading_and_button_spacing(self):
        out=Path(settings.BASE_DIR)/'evidence/landing-cleanup';out.mkdir(parents=True,exist_ok=True)
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True)
            try:
                page=await browser.new_page()
                await page.goto(self.live_server_url+'/')
                heading=page.locator('h1')
                self.assertEqual(await heading.inner_text(),'경험의 다음 장을 준비하는 공간')
                self.assertEqual(await page.locator('.lead').inner_text(),'시니어들을 위한 강의 제작을 쉽고 편하게 준비하세요')
                self.assertEqual(await page.locator('.steps').count(),0)
                self.assertEqual(await page.get_by_role('link',name='이메일로 시작하기',exact=True).get_attribute('href'),'/accounts/signup/')
                for width in [320,390,673,1280]:
                    await page.set_viewport_size({'width':width,'height':900})
                    await page.evaluate('document.fonts.ready')
                    result=await page.evaluate('''() => {
                        const title=document.querySelector('h1'),range=document.createRange();range.selectNodeContents(title);
                        const button=document.querySelector('.landing-start'),below=button.nextElementSibling;
                        return {lines:range.getClientRects().length,
                            welcome:parseFloat(getComputedStyle(document.querySelector('.eyebrow')).fontSize),
                            gap:below.getBoundingClientRect().top-button.getBoundingClientRect().bottom,
                            overflow:document.documentElement.scrollWidth>innerWidth,
                            textFits:range.getBoundingClientRect().right<=title.getBoundingClientRect().right+1};
                    }''')
                    self.assertEqual(result['lines'],1)
                    self.assertGreaterEqual(result['welcome'],16)
                    self.assertGreaterEqual(result['gap'],24)
                    self.assertFalse(result['overflow'])
                    self.assertTrue(result['textFits'])
                    await page.screenshot(path=str(out/('landing-'+str(width)+'.png')),full_page=True)
            finally:await browser.close()

    async def test_account_buttons_and_global_readability_polish(self):
        out=Path(settings.BASE_DIR)/'evidence/ux-polish';out.mkdir(parents=True,exist_ok=True)
        posts=[]
        with patch('deploy.native_runner.generate',side_effect=AssertionError('Readability inspection must not generate')) as generate:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True)
                try:
                    context=await browser.new_context()
                    await context.add_cookies([{'name':settings.SESSION_COOKIE_NAME,'value':self.cookie,'url':self.live_server_url}])
                    page=await context.new_page()
                    page.on('request',lambda r:posts.append(r.url) if r.method=='POST' else None)
                    for width in [320,390,1280]:
                        await page.set_viewport_size({'width':width,'height':900})
                        await page.goto(self.live_server_url+'/home/')
                        key=page.get_by_role('link',name='내 API 키 설정',exact=True)
                        style=await key.evaluate('e=>{const s=getComputedStyle(e);return {border:parseFloat(s.borderTopWidth),radius:parseFloat(s.borderRadius),height:e.getBoundingClientRect().height}}')
                        self.assertGreaterEqual(style['border'],1)
                        self.assertGreaterEqual(style['radius'],8)
                        self.assertGreaterEqual(style['height'],50)
                        primary=await page.get_by_role('link',name='강의 준비 시작',exact=True).bounding_box()
                        secondary=await key.bounding_box()
                        self.assertAlmostEqual(primary['width'],secondary['width'],delta=1)
                        self.assertGreaterEqual(secondary['y']-(primary['y']+primary['height']),12)
                        self.assertTrue(await page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                        await page.screenshot(path=str(out/('account-'+str(width)+'.png')),full_page=True)
                    await key.click()
                    self.assertEqual(page.url,self.live_server_url+'/prepare/key/')
                    await page.goto(self.live_server_url+'/prepare/new/')
                    self.assertGreaterEqual(await page.locator('.eyebrow').evaluate('e=>parseFloat(getComputedStyle(e).fontSize)'),14)
                    self.assertTrue(await page.locator('.form-links a').evaluate_all('links=>links.every(e=>e.getBoundingClientRect().height>=44)'))
                    await page.goto(self.live_server_url+f'/prepare/{self.prep.pk}/')
                    self.assertTrue(await page.locator('.message-meta').evaluate_all('xs=>xs.every(e=>parseFloat(getComputedStyle(e).fontSize)>=14)'))
                    await page.goto(self.live_server_url+'/accounts/logout/')
                    self.assertEqual(await page.get_by_role('link',name='내 계정으로 돌아가기',exact=True).count(),1)
                    self.assertEqual(posts,[])
                    generate.assert_not_called()
                finally:await browser.close()

    async def test_back_to_list_controls_are_prominent(self):
        out=Path(settings.BASE_DIR)/'evidence/back-controls';out.mkdir(parents=True,exist_ok=True)
        sheet=await Worksheet.objects.aget(owner=self.user)
        posts=[]
        with patch('deploy.native_runner.generate',side_effect=AssertionError('Back navigation must not generate')) as generate:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True)
                try:
                    context=await browser.new_context()
                    await context.add_cookies([{'name':settings.SESSION_COOKIE_NAME,'value':self.cookie,'url':self.live_server_url}])
                    page=await context.new_page()
                    page.on('request',lambda r:posts.append(r.url) if r.method=='POST' else None)
                    for name,path,label,target in [
                        ('conversation',f'/prepare/{self.prep.pk}/','준비 대화 목록','/prepare/'),
                        ('worksheet',f'/worksheets/{sheet.pk}/edit/','실습지 목록','/worksheets/'),
                        ('preview',f'/worksheets/{sheet.pk}/preview/','실습지 목록','/worksheets/')]:
                        for width in [390,1280]:
                            await page.set_viewport_size({'width':width,'height':900})
                            await page.goto(self.live_server_url+path)
                            link=page.get_by_role('link',name=label,exact=True)
                            style=await link.evaluate('e=>{const s=getComputedStyle(e);return {font:parseFloat(s.fontSize),weight:parseFloat(s.fontWeight),border:parseFloat(s.borderTopWidth),color:s.color,height:e.getBoundingClientRect().height}}')
                            self.assertGreaterEqual(style['font'],17)
                            self.assertGreaterEqual(style['weight'],700)
                            self.assertGreaterEqual(style['border'],1)
                            self.assertGreaterEqual(style['height'],50)
                            self.assertEqual(style['color'],'rgb(36, 95, 228)')
                            self.assertEqual(await link.get_attribute('href'),target)
                            self.assertTrue(await page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                            await page.screenshot(path=str(out/(name+'-'+str(width)+'.png')),full_page=True)
                            await link.click()
                            self.assertEqual(page.url,self.live_server_url+target)
                    self.assertEqual(posts,[])
                    generate.assert_not_called()
                finally:await browser.close()

    async def test_reference_language_and_readable_responsive_controls(self):
        out=Path(settings.BASE_DIR)/'evidence/reference-redesign';out.mkdir(parents=True,exist_ok=True)
        posts=[];errors=[];metrics=[]
        with patch('deploy.native_runner.generate',side_effect=AssertionError('Design inspection must not generate')) as generate:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True)
                try:
                    context=await browser.new_context()
                    await context.add_cookies([{'name':settings.SESSION_COOKIE_NAME,'value':self.cookie,'url':self.live_server_url}])
                    page=await context.new_page()
                    page.on('request',lambda r:posts.append(r.url) if r.method=='POST' else None)
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    for name,path in [('worksheets','/worksheets/'),('lessons','/prepare/'),('conversation',f'/prepare/{self.prep.pk}/'),('account','/home/')]:
                        await page.goto(self.live_server_url+path)
                        await page.evaluate('document.fonts.ready')
                        for width in [390,1280]:
                            await page.set_viewport_size({'width':width,'height':900})
                            data=await page.evaluate('''() => {
                                const body=getComputedStyle(document.body),card=getComputedStyle(document.querySelector('.card'));
                                const button=document.querySelector('button:not(.secondary):not(:disabled),a.button');
                                const b=button?getComputedStyle(button):null;
                                return {background:body.backgroundColor,ink:body.color,font:body.fontFamily,
                                  cardRadius:card.borderRadius,cardShadow:card.boxShadow,
                                  buttonBackground:b?.backgroundColor,buttonInk:b?.color,
                                  overflow:document.documentElement.scrollWidth>innerWidth,
                                  inputSizes:[...document.querySelectorAll('input:not([type=hidden]):not([type=checkbox]),textarea')].map(x=>parseFloat(getComputedStyle(x).fontSize))};
                            }''')
                            await page.screenshot(path=str(out/(name+'-'+str(width)+'.png')),full_page=True)
                            self.assertEqual(data['background'],'rgb(255, 255, 255)')
                            self.assertEqual(data['ink'],'rgb(31, 32, 36)')
                            self.assertEqual(data['cardRadius'],'0px')
                            self.assertEqual(data['cardShadow'],'none')
                            self.assertEqual(data['buttonBackground'],'rgb(36, 95, 228)')
                            self.assertEqual(data['buttonInk'],'rgb(255, 255, 255)')
                            self.assertFalse(data['overflow'])
                            self.assertTrue(all(size>=16 for size in data['inputSizes']))
                            metrics.append({'screen':name,'width':width,**data})
                    cdp=await context.new_cdp_session(page)
                    await cdp.send('DOM.enable');await cdp.send('CSS.enable')
                    root=await cdp.send('DOM.getDocument')
                    node=await cdp.send('DOM.querySelector',{'nodeId':root['root']['nodeId'],'selector':'h1'})
                    fonts=await cdp.send('CSS.getPlatformFontsForNode',{'nodeId':node['nodeId']})
                    self.assertTrue(any(f['glyphCount']>0 for f in fonts['fonts']))
                    (out/'rendered-metrics.json').write_text(json.dumps({'screens':metrics,'actual_heading_fonts':fonts,'posts':len(posts)},ensure_ascii=False,indent=2))
                finally:
                    await browser.close()
            generate.assert_not_called()
        self.assertEqual(posts,[])
        self.assertEqual(errors,[])
