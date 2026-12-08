"""Read-only public landing acceptance: no signup, login or inference POSTs."""
import asyncio,json
from pathlib import Path
from playwright.async_api import async_playwright,expect

URL='https://seniors.trinityai.cloud'
OUT=Path(__file__).resolve().parents[1]/'evidence/landing-cleanup'

async def main():
    OUT.mkdir(parents=True,exist_ok=True);results=[];posts=[];errors=[]
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(headless=True)
        try:
            page=await browser.new_page()
            page.on('request',lambda r:posts.append(r.url) if r.method=='POST' else None)
            page.on('pageerror',lambda e:errors.append(str(e)))
            response=await page.goto(URL+'/');assert response.status==200
            await expect(page.locator('h1')).to_have_text('경험의 다음 장을 준비하는 공간')
            await expect(page.locator('.lead')).to_have_text('시니어들을 위한 강의 제작을 쉽고 편하게 준비하세요')
            await expect(page.locator('.steps')).to_have_count(0)
            await expect(page.locator('.landing-start')).to_have_attribute('href','/accounts/signup/')
            await expect(page.locator('main').get_by_role('link',name='로그인',exact=True)).to_have_attribute('href','/accounts/login/')
            for width in [320,390,673,1280]:
                await page.set_viewport_size({'width':width,'height':900})
                await page.evaluate('document.fonts.ready')
                result=await page.evaluate('''() => {
                    const title=document.querySelector('h1'),r=document.createRange();r.selectNodeContents(title);
                    const button=document.querySelector('.landing-start');
                    return {width:innerWidth,lines:r.getClientRects().length,
                      welcomeFont:parseFloat(getComputedStyle(document.querySelector('.eyebrow')).fontSize),
                      headingFont:parseFloat(getComputedStyle(title).fontSize),
                      gap:button.nextElementSibling.getBoundingClientRect().top-button.getBoundingClientRect().bottom,
                      fits:r.getBoundingClientRect().right<=title.getBoundingClientRect().right+1,
                      overflow:document.documentElement.scrollWidth>innerWidth};
                }''')
                assert result['lines']==1 and result['welcomeFont']>=16 and result['gap']>=24 and result['fits'] and not result['overflow'],result
                results.append(result)
                await page.screenshot(path=str(OUT/('public-landing-'+str(width)+'.png')),full_page=True)
            await page.locator('.landing-start').click()
            await expect(page).to_have_url(URL+'/accounts/signup/')
            assert not posts and not errors,(posts,errors)
        finally:await browser.close()
    report={'public_read_only_check':True,'viewports':results,'posts':0,'console_errors':errors,'signup_navigation':True}
    (OUT/'public-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':asyncio.run(main())
