"""Independent offline rendering check; not the upstream measure.mjs checker."""
import asyncio
import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from playwright.async_api import async_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
BOARD=ROOT/'taste/mobile-prototyping-kit'
OUT=ROOT/'evidence/reference-redesign'

class BoardParser(HTMLParser):
    def __init__(self):
        super().__init__();self.pieces=[];self.images=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='template':self.pieces.append(a)
        if tag=='img':self.images.append(a.get('src'))

async def main():
    parser=BoardParser();html=(BOARD/'index.html').read_text();parser.feed(html)
    pieces=parser.pieces;ids=[p['id'] for p in pieces]
    assert 6<=len(pieces)<=14 and len(set(ids))==len(ids)
    assert set(['source','palette','fonts','type','signature','application']).issubset(ids)
    assert all(p.get('data-name') for p in pieces)
    assert all(200<=int(p['data-w'])<=720 for p in pieces)
    assert parser.images==['source.png']
    assert 'source.*' in (BOARD/'.gitignore').read_text()
    assert len(set(re.findall(r'--taste-[\w-]+(?=:)',html)))>=4
    assert len(re.findall(r'^\d\. ',html,re.M))==6
    assert hashlib.sha256((BOARD/'canvas.js').read_bytes()).digest()==hashlib.sha256((OUT/'upstream-canvas.js').read_bytes()).digest()
    errors=[];requests=[]
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(headless=True)
        try:
            page=await browser.new_page(viewport={'width':1280,'height':900})
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('request',lambda r:requests.append(r.url))
            uri=(BOARD/'index.html').as_uri()
            await page.goto(uri)
            await expect(page.locator('.tc-preview')).to_have_count(len(pieces))
            await page.screenshot(path=str(OUT/'taste-canvas.png'),full_page=True)
            for piece in pieces:
                await page.goto(uri+'?solo='+piece['id'])
                await expect(page.locator('.tc-preview')).to_have_count(1)
                await page.evaluate('document.fonts.ready')
                state=await page.locator('.tc-preview').evaluate('''async host => {
                    const root=host.shadowRoot;
                    await Promise.all([...root.querySelectorAll('img')].map(x=>x.decode()));
                    return {text:root.textContent.length,width:host.getBoundingClientRect().width,
                      overflow:host.scrollWidth>host.clientWidth,images:[...root.querySelectorAll('img')].every(x=>x.naturalWidth>0)};
                }''')
                assert state['text']>0 and state['images'] and not state['overflow'],(piece['id'],state)
                assert abs(state['width']-int(piece['data-w']))<1
                await page.screenshot(path=str(OUT/('taste-'+piece['id']+'.png')),full_page=True)
                if piece['id']=='buttons':
                    button=page.get_by_role('button',name='강의안 초안 만들기',exact=True)
                    await button.hover()
                    await expect(button).to_have_css('background-color','rgb(23, 79, 199)')
                    await button.focus()
                    await expect(button).to_have_css('outline-width','3px')
                    await expect(page.get_by_role('button',name='준비 중',exact=True)).to_be_disabled()
            assert not errors,errors
            assert all(url.startswith(('file:','data:')) for url in requests),requests
        finally:await browser.close()
    report={'pieces':len(pieces),'all_piece_widths_and_images_verified':True,'focus_hover_disabled_verified':True,
            'network_requests':0,'console_errors':errors,'upstream_canvas_runtime_unmodified':True,'upstream_measure_check_run':False}
    (OUT/'canvas-verification.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))

if __name__=='__main__':asyncio.run(main())
