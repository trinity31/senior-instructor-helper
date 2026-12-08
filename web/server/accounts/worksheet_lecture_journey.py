"""Read-only lecture-mode checks against a page with marked first step."""
from pathlib import Path
from playwright.async_api import expect

async def exercise_lecture(page,output=None):
    posts=[]
    def observe(request):
        if request.method=='POST':posts.append(request.url)
    page.on('request',observe)
    await page.set_viewport_size({'width':1440,'height':900})
    await page.locator('#worksheet-step-jump').select_option('1')
    await page.get_by_role('button',name='강의 시작',exact=True).click()
    await expect(page.locator('body')).to_have_class('worksheet-presenting')
    await expect(page.locator('header')).to_be_hidden()
    await page.wait_for_function('() => Boolean(document.fullscreenElement)',timeout=5000)
    await expect(page.locator('.approval-summary')).to_be_hidden()
    await expect(page.locator('#worksheet-viewer-controls')).to_be_visible()
    await expect(page.locator('.worksheet-page-step:visible')).to_have_count(1)
    heading=page.locator('.worksheet-page-step:visible h2')
    initial=await heading.evaluate('el=>parseFloat(getComputedStyle(el).fontSize)')
    assert initial==88,{'expected_action_px':88,'actual_action_px':initial}
    support=page.locator('.worksheet-page-step:visible .supporting-caption')
    if await support.count():
        assert await support.evaluate('el=>parseFloat(getComputedStyle(el).fontSize)')==56
    centered=await page.locator('.worksheet-page-step:visible .worksheet-step-text').evaluate('''el=>{
        const panel=el.getBoundingClientRect(),first=el.querySelector('h2').getBoundingClientRect();
        const last=(el.querySelector('.supporting-caption')||el.querySelector('h2')).getBoundingClientRect();
        return {delta:Math.abs((first.top+last.bottom)/2-(panel.top+panel.bottom)/2),fits:el.scrollHeight<=el.clientHeight+1};
    }''')
    assert centered['fits'] and centered['delta']<14,centered
    if output:
        Path(output).mkdir(parents=True,exist_ok=True)
        await page.screenshot(path=str(Path(output)/'worksheet-lecture-centered-desktop.png'))
    await page.locator('#worksheet-font-scale').evaluate("el=>{el.value='140';el.dispatchEvent(new Event('input',{bubbles:true}));}")
    assert await heading.evaluate('el=>parseFloat(getComputedStyle(el).fontSize)')>initial
    await page.locator('#worksheet-font-scale').evaluate("el=>{el.value='100';el.dispatchEvent(new Event('input',{bubbles:true}));}")
    await page.locator('#worksheet-target-zoom').click()
    await expect(page.locator('.worksheet-zoom:visible')).to_have_count(1)
    crop=await page.locator('.worksheet-zoom:visible svg').evaluate('el=>({x:el.viewBox.baseVal.x,y:el.viewBox.baseVal.y,w:el.viewBox.baseVal.width,h:el.viewBox.baseVal.height})')
    original=await page.locator('.worksheet-page-step:visible .preview-image svg').evaluate('el=>({w:el.viewBox.baseVal.width,h:el.viewBox.baseVal.height,cx:Number(el.querySelector("circle").getAttribute("cx")),cy:Number(el.querySelector("circle").getAttribute("cy"))})')
    assert crop['w']<original['w'] and crop['h']<original['h']
    assert crop['x']<=original['cx']<=crop['x']+crop['w']
    assert crop['y']<=original['cy']<=crop['y']+crop['h']
    image=await page.locator('.worksheet-page-step:visible .preview-image img').bounding_box()
    overlay=await page.locator('.worksheet-page-step:visible .preview-image svg').bounding_box()
    assert abs(image['width']-overlay['width'])<1 and abs(image['height']-overlay['height'])<1
    assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    if output:
        Path(output).mkdir(parents=True,exist_ok=True)
        await page.screenshot(path=str(Path(output)/'worksheet-lecture-desktop.png'))
    await page.keyboard.press('ArrowRight')
    await expect(page.locator('#worksheet-step-position')).to_contain_text('2 /')
    if not await page.locator('.worksheet-page-step:visible .preview-image svg').count():
        await expect(page.locator('#worksheet-target-zoom')).to_be_disabled()
        await expect(page.locator('.worksheet-zoom:visible')).to_have_count(0)
    await page.emulate_media(media='print')
    assert await page.locator('.worksheet-page-step:visible').count()==await page.locator('.worksheet-page-step').count()
    await expect(page.locator('.worksheet-zoom:visible')).to_have_count(0)
    await page.emulate_media(media='screen')
    await page.keyboard.press('Escape')
    await expect(page.locator('body')).not_to_have_class('worksheet-presenting')
    await expect(page.locator('header')).to_be_visible()
    await expect(page.locator('#worksheet-step-position')).to_contain_text('2 /')
    await page.wait_for_function('() => !document.fullscreenElement')
    # Explicit unsupported/rejected native fullscreen still has a usable lecture layout.
    await page.evaluate("() => {document.documentElement.requestFullscreen=()=>Promise.reject(new Error('synthetic rejection'));}")
    await page.get_by_role('button',name='강의 시작',exact=True).click()
    await expect(page.locator('body')).to_have_class('worksheet-presenting')
    await expect(page.locator('#worksheet-lecture-notice')).to_contain_text('브라우저 전체화면')
    await page.set_viewport_size({'width':390,'height':844})
    await page.evaluate('() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
    image=await page.locator('.worksheet-page-step:visible .preview-image').bounding_box()
    text=await page.locator('.worksheet-page-step:visible .worksheet-step-text').bounding_box()
    bar=await page.locator('#worksheet-viewer-controls').bounding_box()
    assert image['y']+image['height']<=text['y']+1
    assert text['y']+text['height']<=bar['y']+1,{'image':image,'text':text,'controls':bar}
    assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    panel=page.locator('.worksheet-page-step:visible .worksheet-step-text')
    overflow=await panel.evaluate('''el=>({overflow:el.scrollHeight>el.clientHeight+1,
        titleTop:el.querySelector('h2').getBoundingClientRect().top,panelTop:el.getBoundingClientRect().top})''')
    if overflow['overflow']:assert overflow['titleTop']>=overflow['panelTop']-1,overflow
    if output:await page.screenshot(path=str(Path(output)/'worksheet-lecture-mobile.png'))
    await page.keyboard.press('Escape')
    await expect(page.locator('body')).not_to_have_class('worksheet-presenting')
    assert posts==[],'Lecture controls must never POST, approve or call inference'
    page.remove_listener('request',observe)
