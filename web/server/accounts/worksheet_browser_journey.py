"""Shared real-browser journey. Inputs must be explicitly synthetic QA images."""
from pathlib import Path
from playwright.async_api import expect


async def exercise_worksheet(page,origin,images,output,test_ai=False):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    await page.goto(origin+'/worksheets/')
    await page.get_by_role('link',name='새 그림 실습지 만들기',exact=True).click()
    await page.locator('[name=title]').fill('그림 실습지 합성 검증')
    await page.get_by_role('button',name='그림 실습지 만들기',exact=True).click()
    edit_url=page.url
    await expect(page.locator('#worksheet-editor')).to_have_attribute('data-ready','true')
    await page.locator('#screenshots').set_input_files([str(p) for p in images])
    try:
        await expect(page.locator('.edit-step')).to_have_count(2,timeout=15000)
    except AssertionError:
        print('Worksheet upload status:',await page.locator('#worksheet-status').inner_text())
        raise
    await expect(page.locator('#worksheet-status')).to_contain_text('2장 업로드 완료',timeout=30000)
    first=page.locator('.edit-step').nth(0);second=page.locator('.edit-step').nth(1)
    await expect(first.locator('.marker-layer')).to_be_hidden()
    box=await first.locator('img').bounding_box()
    await first.locator('img').click(position={'x':box['width']*.25,'y':box['height']*.4})
    await expect(first.locator('.marker-layer')).to_be_visible()
    await first.locator('.marker-size').evaluate("el=>{el.value='10';el.dispatchEvent(new Event('input',{bubbles:true}));}")
    await first.locator('.step-heading').fill('유튜브 앱을 찾아보세요')
    disclosure=first.locator('.help-disclosure')
    await expect(disclosure.locator('p')).to_be_hidden()
    await disclosure.locator('summary').click()
    await expect(disclosure.locator('p')).to_be_visible()
    await expect(disclosure.locator('p')).to_contain_text('페이지를 새로 열면')
    await disclosure.locator('summary').click()
    await expect(disclosure.locator('p')).to_be_hidden()
    await first.locator('.step-caption').fill('빨간 바탕에 흰 삼각형이 있는 아이콘입니다.')
    await second.locator('.image-stage').focus();await second.locator('.image-stage').press('Enter')
    await expect(second.locator('.marker-layer')).to_be_visible()
    await second.locator('.clear-marker').click();await expect(second.locator('.marker-layer')).to_be_hidden()
    box=await second.locator('img').bounding_box()
    await second.locator('img').click(position={'x':box['width']*.7,'y':box['height']*.6})
    await second.locator('.step-heading').fill('유튜브 앱을 한 번 누르세요')
    supporting_text='앱을 한 번 누르세요.' if test_ai else '유튜브 화면이 열리면 성공입니다.'
    await second.locator('.step-caption').fill(supporting_text)
    await second.locator('.move-up').click()
    await expect(page.locator('.step-heading').first).to_have_value('유튜브 앱을 한 번 누르세요')
    if test_ai:
        card=page.locator('.edit-step').first
        await card.locator('.step-caption').fill('앱에 접근하여 진입합니다.')
        await card.locator('.ai-rewrite').click()
        await expect(card.locator('.ai-result')).to_be_visible(timeout=15000)
        await expect(card.locator('.step-caption')).to_have_value('앱에 접근하여 진입합니다.')
        await card.locator('.ai-apply').click()
        await expect(card.locator('.step-caption')).to_have_value('앱을 한 번 누르세요.')
    await page.get_by_role('button',name='저장',exact=True).click()
    await expect(page.locator('#worksheet-status')).to_contain_text('저장했습니다')
    await page.reload()
    await expect(page.locator('.step-heading').first).to_have_value('유튜브 앱을 한 번 누르세요')
    data=await page.locator('#worksheet-data').text_content()
    import json
    saved=json.loads(data)
    assert abs(saved['steps'][0]['marker']['x']-.7)<.01
    assert abs(saved['steps'][0]['marker']['y']-.6)<.01
    assert abs(saved['steps'][1]['marker']['r']-.1)<.001
    image_url=origin+saved['steps'][0]['image_url']
    for width,suffix in [(1280,'desktop'),(390,'mobile')]:
        await page.set_viewport_size({'width':width,'height':900})
        assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        await page.locator('.edit-step').first.screenshot(path=str(output/f'worksheet-editor-{suffix}.png'))
    await page.get_by_role('button',name='미리보기·최종 승인',exact=True).click()
    await expect(page.locator('.worksheet-page-step')).to_have_count(2)
    assert await page.locator('.supporting-caption').first.evaluate('el=>getComputedStyle(el).fontSize')=='20px'
    for media in ['screen','print']:
        await page.emulate_media(media=media)
        sizes=await page.locator('.worksheet-page-step').first.evaluate('''el=>({
            action:parseFloat(getComputedStyle(el.querySelector('h2')).fontSize),
            detail:parseFloat(getComputedStyle(el.querySelector('.supporting-caption')).fontSize)
        })''')
        assert sizes['action']>sizes['detail']>=18
    await page.emulate_media(media='screen')
    assert await page.locator('.marker-layer circle').count()==4
    await page.locator('.worksheet-page-step').first.screenshot(path=str(output/'worksheet-preview-mobile.png'))
    await page.get_by_role('button',name='실습지 최종 승인',exact=True).click()
    await expect(page.locator('.approval-summary')).to_contain_text('확정본 v1')
    approved_url=page.url
    await page.get_by_role('link',name='편집으로 돌아가기',exact=True).click()
    await page.locator('.step-caption').first.fill('승인 후 수정한 설명')
    await page.locator('.clear-marker').first.click()
    await page.get_by_role('button',name='저장',exact=True).click()
    await expect(page.locator('#worksheet-status')).to_contain_text('저장했습니다')
    await page.goto(approved_url)
    await expect(page.locator('.large-caption').first).to_have_text(supporting_text)
    assert await page.locator('.marker-layer circle').count()==4
    assert '승인 후 수정한 설명' not in await page.locator('.worksheet-document').inner_text()
    return {'edit_url':edit_url,'approved_url':approved_url,'image_url':image_url,'worksheet_id':saved['worksheet_id']}
