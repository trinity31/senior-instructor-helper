"""Shared browser journey using a fresh anonymous context; no inference."""
from pathlib import Path
from playwright.async_api import expect
from .worksheet_lecture_journey import exercise_lecture


async def exercise_sharing(page,browser,origin,output=None):
    private=page.url
    await expect(page.get_by_role('button',name='공유 링크 만들기',exact=True)).to_be_visible()
    await page.get_by_role('button',name='공유 링크 만들기',exact=True).click()
    link=await page.locator('#worksheet-share-url').input_value()
    assert link.startswith(origin+'/worksheets/shared/')
    await page.context.grant_permissions(['clipboard-read','clipboard-write'],origin=origin)
    await page.get_by_role('button',name='링크 복사',exact=True).click()
    await expect(page.locator('#worksheet-share-status')).to_have_text('공유 링크를 복사했습니다.')
    assert await page.evaluate('navigator.clipboard.readText()')==link
    await page.reload()
    await expect(page.locator('#worksheet-share-url')).to_have_value(link)
    anonymous=await browser.new_context(viewport={'width':1440,'height':900})
    try:
        public=await anonymous.new_page();posts=[];errors=[]
        public.on('request',lambda r:posts.append(r.url) if r.method=='POST' else None)
        public.on('pageerror',lambda e:errors.append(str(e)))
        response=await public.goto(link)
        assert response.status==200
        await expect(public.locator('.eyebrow')).to_have_count(0)
        await expect(public.locator('main .notice')).to_have_count(0)
        await expect(public.locator('[data-print]')).to_have_count(0)
        await expect(public.locator('.worksheet-document-title')).to_be_visible()
        await expect(page.locator('[data-print]')).to_be_visible()
        if output:
            (Path(output)/'shared').mkdir(parents=True,exist_ok=True)
            await public.screenshot(path=str(Path(output)/'shared/worksheet-shared-clean.png'))
        assert 'no-store' in response.headers['cache-control']
        assert response.headers['referrer-policy']=='no-referrer'
        assert 'noindex' in response.headers['x-robots-tag']
        await expect(public.locator('#worksheet-step-position')).to_have_text('1 / 2')
        await expect(public.locator('form')).to_have_count(0)
        await expect(public.get_by_role('link',name='편집으로 돌아가기')).to_have_count(0)
        await expect(public.get_by_role('button',name='공유 중지',exact=True)).to_have_count(0)
        await public.wait_for_function('Array.from(document.querySelectorAll(".preview-image img")).every(i=>i.complete&&i.naturalWidth>0)')
        image=await public.locator('.preview-image img').first.get_attribute('src')
        assert image.startswith('/worksheets/shared/')
        assert (await anonymous.request.get(origin+image)).status==200
        assert (await anonymous.request.get(private,max_redirects=0)).status==302
        await exercise_lecture(public,Path(output)/'shared' if output else None)
        assert not posts and not errors
        # Revoke in the owner's context, then re-read both anonymous targets.
        await page.get_by_role('button',name='공유 중지',exact=True).click()
        await expect(page.get_by_role('button',name='공유 링크 만들기',exact=True)).to_be_visible()
        assert (await anonymous.request.get(link)).status==404
        assert (await anonymous.request.get(origin+image)).status==404
        await public.reload();assert await public.locator('#worksheet-document').count()==0
        await page.get_by_role('button',name='공유 링크 만들기',exact=True).click()
        new=await page.locator('#worksheet-share-url').input_value()
        assert new!=link
        assert (await anonymous.request.get(new)).status==200
        assert (await anonymous.request.get(link)).status==404
        await page.get_by_role('button',name='공유 중지',exact=True).click()
        assert (await anonymous.request.get(new)).status==404
        return {'anonymous_shared_viewer_lecture_images':True,'real_clipboard_copy':True,
                'revoke_page_images_and_rotate':True,'shared_view_post_count':len(posts)}
    finally:
        await anonymous.close()
