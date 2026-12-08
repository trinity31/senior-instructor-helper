"""Approved production feature QA: only fresh synthetic identities/images, no AI calls.
Exercises the HTTPS browser and deletes exactly its accounts, sessions and folders.
"""
import asyncio,hashlib,json,os,secrets,shutil,sys,tempfile,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','web.server.authsite.settings')
import django
django.setup()
from django.conf import settings
from django.contrib.sessions.models import Session
from django.db import connections
from web.server.accounts.models import User,Worksheet,WorksheetImage,WorksheetApproval,WorksheetTextRequest
from web.server.accounts.worksheet_browser_journey import exercise_worksheet
from web.server.accounts.worksheet_lecture_journey import exercise_lecture
from web.server.accounts.worksheet_sharing_journey import exercise_sharing
from PIL import Image,ImageDraw
from playwright.async_api import async_playwright,expect

URL='https://seniors.trinityai.cloud';OUT=ROOT/'evidence/worksheet-public'
DATA_ROOT=Path(getattr(settings,'SENIOR_DATA_ROOT',ROOT/'data'))

async def check_thirty_steps(page,images):
    await page.goto(URL+'/worksheets/')
    await page.get_by_role('link',name='새 그림 실습지 만들기',exact=True).click()
    await page.locator('[name=title]').fill('30단계 한도 합성 검증')
    await page.get_by_role('button',name='그림 실습지 만들기',exact=True).click()
    await expect(page.locator('#worksheet-editor')).to_have_attribute('data-ready','true')
    await expect(page.locator('.upload-box')).to_contain_text('최대 30단계')
    raw=images[1].read_bytes()
    await page.locator('#screenshots').set_input_files([
        {'name':f'test-screen-{n}.png','mimeType':'image/png','buffer':raw} for n in range(30,0,-1)])
    await expect(page.locator('#worksheet-status')).to_contain_text('30장 업로드 완료',timeout=60000)
    await expect(page.locator('.edit-step')).to_have_count(30)
    await expect(page.locator('.step-caption').last).to_be_enabled()
    await page.locator('.edit-step').evaluate_all('''cards=>cards.forEach((card,index)=>{
        for(const [selector,value] of [['.step-heading',`${index+1}번째 동작`],['.step-caption','한 번 누르세요.']]){
            const input=card.querySelector(selector);input.value=value;input.dispatchEvent(new Event('input',{bubbles:true}));
        }
    })''')
    await page.locator('.step-caption').last.fill('')
    await page.locator('#save-worksheet').click()
    await expect(page.locator('#worksheet-status')).to_contain_text('저장했습니다')
    await page.reload()
    await expect(page.locator('.edit-step')).to_have_count(30)
    await expect(page.locator('.step-heading').last).to_have_value('30번째 동작')
    await page.locator('#screenshots').set_input_files([{'name':'test-screen-31.png','mimeType':'image/png','buffer':raw}])
    await expect(page.locator('#worksheet-status')).to_contain_text('최대 30단계')
    await expect(page.locator('.edit-step')).to_have_count(30)
    await page.locator('#preview-worksheet').click()
    await expect(page.locator('.worksheet-page-step')).to_have_count(30)
    await expect(page.locator('.supporting-caption')).to_have_count(29)
    await page.get_by_role('button',name='실습지 최종 승인',exact=True).click()
    await expect(page.locator('.approval-summary')).to_contain_text('확정본 v1')
    await expect(page.locator('.worksheet-page-step')).to_have_count(30)
    await expect(page.locator('.worksheet-page-step:visible')).to_have_count(1)
    await expect(page.locator('#worksheet-step-position')).to_have_text('1 / 30')
    await page.locator('#worksheet-step-next').click()
    await expect(page.locator('#worksheet-step-position')).to_have_text('2 / 30')
    await page.locator('#worksheet-step-jump').select_option('30')
    await expect(page.locator('.worksheet-page-step:visible h2')).to_have_text('30. 30번째 동작')
    await page.locator('#worksheet-view-all').click()
    await expect(page.locator('.worksheet-page-step:visible')).to_have_count(30)
    await page.locator('#worksheet-view-all').click()
    await expect(page.locator('.worksheet-page-step:visible')).to_have_count(1)
    await page.emulate_media(media='print')
    await expect(page.locator('.worksheet-page-step:visible')).to_have_count(30)
    await expect(page.locator('#worksheet-viewer-controls')).to_be_hidden()
    await page.emulate_media(media='screen')
    await expect(page.locator('.worksheet-page-step:visible')).to_have_count(1)
    await page.locator('#worksheet-step-prev').click()
    await expect(page.locator('#worksheet-step-position')).to_have_text('29 / 30')
    await page.screenshot(path=str(OUT/'worksheet-carousel-mobile.png'),full_page=True)

async def browser_journey(accounts,password,images,sessions):
    contexts=[]
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(headless=True)
        try:
            for account in accounts:
                context=await browser.new_context(viewport={'width':1280,'height':900});contexts.append(context)
                page=await context.new_page();await page.goto(URL+'/accounts/login/')
                await page.locator('[name=login]').fill(account.email)
                await page.locator('[name=password]').fill(password)
                await page.get_by_role('button',name='로그인',exact=True).click()
                await expect(page).to_have_url(URL+'/home/')
            page=contexts[0].pages[0];errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            result=await exercise_worksheet(page,URL,list(reversed(images)),OUT,test_ai=False)
            await exercise_lecture(page,OUT)
            result.update(await exercise_sharing(page,browser,URL,OUT))
            await check_thirty_steps(page,images)
            for name,path in [('list','/worksheets/'),('edit',result['edit_url']),
                              ('preview','/worksheets/'+str(result['worksheet_id'])+'/preview/'),('approved',result['approved_url'])]:
                target=path if path.startswith(URL+'/') else URL+path
                await page.goto(target)
                assert page.url==target
                if name!='list':
                    back=page.get_by_role('link',name='실습지 목록',exact=True)
                    await expect(back).to_have_css('font-size','17px')
                    await expect(back).to_have_css('font-weight','700')
                    await expect(back).to_have_css('border-top-width','1px')
                    assert (await back.bounding_box())['height']>=50
                for text in ['나의 새로운 시작','현재는 이메일 확인 없이','안전한 계정부터, 한 걸음씩 시작합니다.']:
                    await expect(page.get_by_text(text,exact=False)).to_have_count(0)
                await expect(page.locator('.brand span,.footnote')).to_have_count(0)
                for width,label in [(1280,'desktop'),(390,'mobile')]:
                    await page.set_viewport_size({'width':width,'height':900 if width==1280 else 844})
                    assert await page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                    await page.screenshot(path=str(OUT/('worksheet-clean-'+name+'-'+label+'.png')),full_page=True)
            result['common_chrome_removed_on_list_edit_preview_approved']=True
            image=await contexts[0].request.get(result['image_url'])
            assert image.status==200 and 'no-store' in image.headers['cache-control']
            for field in ['edit_url','approved_url','image_url']:
                assert (await contexts[1].request.get(result[field])).status==404
            anonymous=await browser.new_context();contexts.append(anonymous)
            assert (await anonymous.request.get(result['image_url'],max_redirects=0)).status==302
            assert not errors
            return result
        finally:
            for context in contexts:
                for cookie in await context.cookies():
                    if cookie['name']==settings.SESSION_COOKIE_NAME:sessions.add(cookie['value'])
            await browser.close()


def main():
    OUT.mkdir(parents=True,exist_ok=True);created=[];sessions=set();uids=[]
    report={'scope':'only_synthetic_accounts_images_no_inference','origin':URL}
    try:
        password=secrets.token_urlsafe(30)
        for _ in range(2):
            user=User.objects.create_user('worksheet-qa-'+uuid.uuid4().hex+'@example.test',password)
            created.append(user);uids.append(user.pk)
        with tempfile.TemporaryDirectory(dir=tempfile.gettempdir()) as tmp:
            paths=[]
            for n in range(2):
                size=(800,1600) if n==0 else (400,800)
                image=Image.frombytes('RGB',size,os.urandom(size[0]*size[1]*3)) if n==0 else Image.new('RGB',size,'#e7dfbb')
                draw=ImageDraw.Draw(image);draw.rectangle((0,0,size[0],90),fill='white')
                draw.text((20,20),'TEST IMAGE / NOT AN APP SCREEN',fill='black')
                name=['synthetic-screen-2.png','synthetic-screen-10.png'][n]
                path=Path(tmp)/name;image.save(path);paths.append(path)
            assert 1024*1024<paths[0].stat().st_size<8*1024*1024
            report['large_upload_bytes']=paths[0].stat().st_size
            connections.close_all()
            result=asyncio.run(browser_journey(created,password,paths,sessions))
            sheet=Worksheet.objects.get(pk=result['worksheet_id'],owner_id=uids[0])
            final=sheet.approvals.get();assert final.archived and final.version==1
            source_hashes={hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
            assert {p.original_hash for p in sheet.images.all()}==source_hashes
            # Select 10 then 2; natural upload order is 2 then 10. The journey then
            # explicitly moves the second step up. Check persisted image identity,
            # not Chromium's optional/size-limited multipart post-data observation.
            assert [s['original_hash'] for s in final.snapshot['steps']]==[
                hashlib.sha256(p.read_bytes()).hexdigest() for p in reversed(paths)]
            assert not WorksheetTextRequest.objects.filter(worksheet__owner_id__in=uids).exists()
            folder=DATA_ROOT/'users'/str(uids[0])/'worksheets'/str(sheet.pk)
            stored=json.loads((folder/'approved'/(str(final.pk)+'.json')).read_bytes())
            assert stored['snapshot']==final.snapshot and stored['content_hash']==final.content_hash
            for step in final.snapshot['steps']:
                assert hashlib.sha256((folder/'assets'/(step['asset_id']+'.png')).read_bytes()).hexdigest()==step['display_hash']
                assert hashlib.sha256((folder/'assets'/(step['asset_id']+'.original')).read_bytes()).hexdigest()==step['original_hash']
            report.update({key:result[key] for key in ['anonymous_shared_viewer_lecture_images','real_clipboard_copy','revoke_page_images_and_rotate','shared_view_post_count','common_chrome_removed_on_list_edit_preview_approved']})
            report.update(browser_upload_over_1MiB=True,click_resize_reorder_save_reload=True,
                manual_native_fullscreen_lecture_zoom_font_and_fallback=True,
                horizontal_step_viewer_and_full_print=True,
                large_action_small_optional_support_screen_and_print=True,
                thirty_steps_uploaded_saved_reloaded_and_approved=True,thirty_first_rejected=True,
                filename_numeric_order_verified=True,
                owner_only_private_images=True,immutable_approval_images_markers_text=True,
                folder_copy_exact_readback=True,customer_key_used=False,ai_calls=0)
    finally:
        Session.objects.filter(session_key__in=sessions).delete()
        for uid in uids:
            folder=DATA_ROOT/'users'/str(uid)
            if folder.is_symlink():raise RuntimeError('Unexpected fixture directory symlink')
            if folder.exists():shutil.rmtree(folder)
        User.objects.filter(pk__in=uids).delete()
        assert not User.objects.filter(pk__in=uids).exists()
        assert not Worksheet.objects.filter(owner_id__in=uids).exists()
        assert not WorksheetImage.objects.filter(owner_id__in=uids).exists()
        assert not Session.objects.filter(session_key__in=sessions).exists()
        report['synthetic_accounts_sessions_images_folders_removed']=True
        connections.close_all()
    (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
