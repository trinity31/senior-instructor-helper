"""Public password-only signup/login smoke test with exact fixture cleanup.

Creates one uniquely named synthetic account on the approved service, never
sends email, and deletes only that account and its observed sessions afterward.
"""
import json
import os
from pathlib import Path
import secrets
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'web.server.authsite.settings')
import django
django.setup()
from django.conf import settings
from django.db import connections
from django.contrib.sessions.models import Session
from allauth.account.models import EmailAddress
from web.server.accounts.models import User
from playwright.sync_api import sync_playwright, expect

URL = 'https://seniors.trinityai.cloud'
OUT = ROOT / 'evidence/password-only-public'


def observed_account(session_key):
    # Sync Playwright owns a running event loop; read server metadata on a separate thread.
    def read():
        try:return Session.objects.get(session_key=session_key).get_decoded()['_auth_user_id']
        finally:connections.close_all()
    with ThreadPoolExecutor(max_workers=1) as pool:return pool.submit(read).result(timeout=10)


def check_common_chrome(page):
    if page.locator('body.workspace-shell').count():
        expect(page.locator('header nav a')).to_have_count(4)
        assert page.locator('header nav a').all_text_contents()==['강의 준비','그림 실습지','내 계정','로그아웃']
        header=page.locator('body > header')
        if page.viewport_size['width']>=960:
            expect(header).to_have_css('position','fixed')
            assert header.bounding_box()['width']==224
            assert page.locator('main').bounding_box()['x']>=224
        else:expect(header).to_have_css('position','static')
    for text in ['나의 새로운 시작','현재는 이메일 확인 없이','안전한 계정부터, 한 걸음씩 시작합니다.']:
        expect(page.get_by_text(text,exact=False)).to_have_count(0)
    expect(page.locator('.brand span,.footnote')).to_have_count(0)


def check_clean_home(page,email):
    check_common_chrome(page)
    for selector in ['.brand span','.eyebrow','.lead','.identity','.notice','.footnote']:
        expect(page.locator(selector)).to_have_count(0)
    expect(page.get_by_role('heading',name='로그인되었습니다',exact=True)).to_be_visible()
    expect(page.get_by_text(email,exact=True)).to_be_visible()
    expect(page.get_by_role('link',name='강의 준비 시작',exact=True)).to_have_attribute('href','/prepare/')
    expect(page.get_by_role('link',name='내 API 키 설정',exact=True)).to_have_attribute('href','/prepare/key/')
    key=page.get_by_role('link',name='내 API 키 설정',exact=True)
    expect(key).to_have_css('border-top-width','1px')
    expect(key).to_have_css('border-radius','8px')
    assert key.bounding_box()['height']>=50
    expect(page.get_by_role('button',name='안전하게 로그아웃',exact=True)).to_be_visible()


def check_clean_key_page(page):
    check_common_chrome(page)
    for selector in ['.brand span','.eyebrow','.footnote']:
        expect(page.locator(selector)).to_have_count(0)
    expect(page.get_by_role('heading',name='내 API 키 설정',exact=True)).to_be_visible()
    expect(page.locator('.card .notice')).to_have_count(1)
    expect(page.locator('.card .notice')).to_have_text('키는 서버에 암호화 저장하며 다른 회원과 공유하지 않습니다.')
    expect(page.locator('.lead')).to_contain_text('API 사용료는 본인의 OpenAI 계정에 청구됩니다.')
    expect(page.locator('.lead')).to_contain_text('ChatGPT 구독과는 별도입니다.')
    expect(page.locator('[name=api_key]')).to_have_attribute('type','password')
    assert page.locator('[name=api_key]').input_value()==''
    help=page.locator('#api-key-help')
    expect(help.locator('summary')).to_have_text('OpenAI API 키 발급 방법')
    help.locator('summary').click()
    expect(help.locator('li')).to_have_count(3)
    for selector,url in [('#openai-api-keys-link','https://platform.openai.com/api-keys'),('#openai-billing-link','https://platform.openai.com/account/billing')]:
        expect(page.locator(selector)).to_be_visible()
        expect(page.locator(selector)).to_have_attribute('href',url)
        expect(page.locator(selector)).to_have_attribute('target','_blank')
        expect(page.locator(selector)).to_have_attribute('rel','noopener noreferrer')
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    if page.viewport_size['width']<700:page.screenshot(path=str(OUT/'api-key-help-mobile.png'),full_page=True)
    help.locator('summary').click()


def check_clean_lesson_page(page,registered):
    check_common_chrome(page)
    if page.url==URL+'/prepare/':
        expect(page.get_by_role('heading',name='보존된 준비 대화',exact=True)).to_be_visible()
        expect(page.locator('form')).to_have_count(0)
        action=page.get_by_role('link',name='다음 강의 준비',exact=True)
        expect(action).to_have_attribute('href','/prepare/new/')
        for row in page.locator('.resource-row').all():
            expect(row.locator('.preparation-chevron')).to_have_text('>')
        box=action.bounding_box();assert box and box['height']>=44
        label='mobile' if page.viewport_size['width']<700 else 'desktop'
        page.screenshot(path=str(OUT/('lesson-list-clean-'+label+'.png')),full_page=True)
        row=page.locator('.resource-row').first
        if row.count():
            href=row.get_attribute('href')
            row.locator('.preparation-chevron').click()
            expect(page).to_have_url(URL+href)
            page.get_by_role('link',name='준비 대화 목록',exact=True).click()
            expect(page).to_have_url(URL+'/prepare/')
        page.get_by_role('link',name='다음 강의 준비',exact=True).click()
    expect(page).to_have_url(URL+'/prepare/new/')
    expect(page.get_by_role('heading',name='다음 강의 준비',exact=True)).to_be_visible()
    expect(page.locator('.footnote')).to_have_count(0)
    expect(page.locator('.eyebrow')).to_have_text('NEXT LESSON')
    expect(page.locator('.back-link')).to_have_attribute('href','/prepare/')
    expect(page.get_by_text('Cloudflare AI Gateway',exact=False)).to_have_count(0)
    expect(page.locator('form > p.muted')).to_have_text('버튼을 누르면 선택한 조건을 AI에 전송하며 본인의 OpenAI API 사용료가 발생합니다.')
    for name in ['lesson_date','start_time','duration_minutes','topic']:
        expect(page.locator('[name='+name+']')).to_be_visible()
    picker=page.locator('select[name=start_time]')
    expect(picker).to_have_count(1)
    expected=[{'value':'','text':'시작 시간을 선택하세요'}]+[
        {'value':f'{minute//60:02d}:{minute%60:02d}','text':f'{minute//60}:{minute%60:02d}'}
        for minute in range(9*60,20*60+1,30)]
    assert picker.locator('option').evaluate_all('(items)=>items.map(el=>({value:el.value,text:el.textContent}))')==expected
    for value in ['09:00','09:30','18:30','19:00','19:30','20:00']:
        picker.select_option(value)
        expect(picker).to_have_value(value)
    picker.focus();picker.press('ArrowUp');expect(picker).to_have_value('19:30')
    picker.select_option('09:30')
    metrics=picker.evaluate('(el)=>({width:el.getBoundingClientRect().width,height:el.getBoundingClientRect().height,font:parseFloat(getComputedStyle(el).fontSize)})')
    assert abs(metrics['width']-page.locator('[name=lesson_date]').bounding_box()['width'])<=1
    assert metrics['height']>=50 and metrics['font']>=17
    expect(page.locator('form')).to_have_attribute('method','post')
    expect(page.locator('form')).to_have_attribute('action','/prepare/new/')
    button=page.get_by_role('button',name='강의안 초안 만들기',exact=True)
    if registered:expect(button).to_be_enabled()
    else:expect(button).to_be_disabled()
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')


def seed_synthetic_detail(account_id,email):
    def create():
        from web.server.accounts.models import Preparation,PreparationTurn
        try:
            user=User.objects.get(pk=account_id,email=email,is_staff=False,is_superuser=False)
            prep=Preparation.objects.create(user=user,title='합성 강의 화면 검증',lecture_context={
                'starts_at':'2026-12-16T11:00:00+09:00','timezone':'Asia/Seoul','duration_minutes':50,'topic':'합성 강의 화면 검증'})
            PreparationTurn.objects.create(preparation=prep,request_id=uuid.uuid4(),user_text='화면 확인용 합성 요청',
                assistant_text='## 강의안\n합성 테스트 자료입니다.',status='succeeded')
            return '/prepare/'+str(prep.pk)+'/'
        finally:connections.close_all()
    with ThreadPoolExecutor(max_workers=1) as pool:return pool.submit(create).result(timeout=10)


def check_clean_detail(page,path):
    posts=[]
    def observe(request):
        if request.method=='POST':posts.append(request.url)
    page.on('request',observe)
    try:
        page.goto(URL+path)
        check_common_chrome(page)
        for selector in ['.brand span','.footnote','.card > p.notice']:
            expect(page.locator(selector)).to_have_count(0)
        expect(page.locator('.eyebrow')).to_have_text('LESSON DRAFT')
        expect(page.get_by_role('region',name='처음 선택한 강의 조건')).to_contain_text('2026년 12월 16일 11:00')
        expect(page.get_by_role('region',name='처음 선택한 강의 조건')).to_contain_text('50분')
        expect(page.get_by_role('button',name='이 강의의 그림 실습지 만들기',exact=True)).to_be_visible()
        expect(page.locator('#preparation-turns')).to_contain_text('합성 테스트 자료입니다.')
        expect(page.locator('[name=message]')).to_be_visible()
        expect(page.locator('.chat-composer > p.muted')).to_have_text('본인의 OpenAI API 사용료가 발생합니다.')
        expect(page.get_by_role('button',name='에이전트에게 보내기',exact=True)).to_be_visible()
        back=page.get_by_role('link',name='준비 대화 목록',exact=True)
        expect(back).to_have_css('font-size','17px')
        expect(back).to_have_css('font-weight','700')
        expect(back).to_have_css('border-top-width','1px')
        assert back.bounding_box()['height']>=50
        for width,name in [(1280,'desktop'),(390,'mobile')]:
            page.set_viewport_size({'width':width,'height':900 if width==1280 else 844})
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            page.screenshot(path=str(OUT/('lesson-detail-clean-'+name+'.png')),full_page=True)
        assert not posts,'Detail inspection must not submit generation or approval'
    finally:page.remove_listener('request',observe)


def main():
    assert settings.ACCOUNT_EMAIL_VERIFICATION == 'none'
    assert not settings.AUTH_MAIL_READY, 'Do not run mail-free fixture with live email configured'
    email = 'qa-' + uuid.uuid4().hex + '@example.test'
    password = 'synthetic-' + secrets.token_hex(16)
    session_keys = set()
    report = {}
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(viewport={'width': 1280, 'height': 900})
            page = context.new_page()
            page.goto(URL + '/accounts/signup/')
            check_common_chrome(page)
            expect(page.locator('.lead')).to_contain_text('가입 후 바로 로그인됩니다')
            page.locator('[name=email]').fill(email)
            page.locator('[name=password1]').fill(password)
            page.locator('[name=password2]').fill(password)
            page.get_by_role('button', name='계정 만들기').click()
            expect(page.get_by_role('heading', name='로그인되었습니다')).to_be_visible()
            cookies = {c['name']: c for c in context.cookies()}
            cookie = cookies['senior_instructor_sessionid']
            assert cookie['secure'] and cookie['httpOnly'] and cookie['sameSite'] == 'Lax'
            assert cookie['domain'] == 'seniors.trinityai.cloud'
            session_keys.add(cookie['value'])
            account_id=observed_account(cookie['value']);uuid.UUID(account_id)
            check_clean_home(page,email)
            page.screenshot(path=str(OUT / 'signed-in-desktop.png'), full_page=True)
            page.set_viewport_size({'width': 390, 'height': 844})
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            page.screenshot(path=str(OUT / 'signed-in-mobile.png'), full_page=True)
            page.get_by_role('button', name='안전하게 로그아웃').click()
            page.goto(URL + '/home/')
            expect(page.get_by_role('heading', name='다시 만나 반갑습니다')).to_be_visible()
            check_common_chrome(page)
            page.locator('[name=login]').fill(email)
            page.locator('[name=password]').fill('deliberately-wrong-fixture-password')
            page.get_by_role('button', name='로그인', exact=True).click()
            expect(page.get_by_role('heading', name='다시 만나 반갑습니다')).to_be_visible()
            check_common_chrome(page)
            page.locator('[name=password]').fill(password)
            page.get_by_role('button', name='로그인', exact=True).click()
            expect(page.get_by_role('heading', name='로그인되었습니다')).to_be_visible()
            for cookie in context.cookies():
                if cookie['name'] == 'senior_instructor_sessionid':
                    session_keys.add(cookie['value'])
                    assert observed_account(cookie['value'])==account_id
            check_clean_home(page,email)
            # Retained links open their existing read-only pages, never paid generation.
            page.get_by_role('link',name='내 API 키 설정',exact=True).click()
            expect(page).to_have_url(URL+'/prepare/key/')
            check_clean_key_page(page)
            fixture_key='sk-'+'synthetic-key-settings-ui-fixture'*2
            page.locator('[name=api_key]').fill(fixture_key)
            page.get_by_role('button',name='암호화 저장',exact=True).click()
            expect(page.locator('.card > p > strong')).to_have_text('키 상태: 등록됨')
            check_clean_key_page(page)
            assert fixture_key not in page.content()
            expect(page.get_by_role('button',name='등록 키 삭제',exact=True)).to_be_visible()
            page.screenshot(path=str(OUT/'key-settings-mobile.png'),full_page=True)
            page.set_viewport_size({'width':1280,'height':900})
            page.screenshot(path=str(OUT/'key-settings-desktop.png'),full_page=True)
            fixture_path=seed_synthetic_detail(account_id,email)
            page.get_by_role('link',name='강의 준비로 이동',exact=True).click()
            check_clean_lesson_page(page,True)
            page.screenshot(path=str(OUT/'lesson-form-clean-desktop.png'),full_page=True)
            page.set_viewport_size({'width':390,'height':844})
            check_clean_lesson_page(page,True)
            page.screenshot(path=str(OUT/'lesson-form-clean-mobile.png'),full_page=True)
            page.goto(URL+'/prepare/key/')
            check_clean_detail(page,fixture_path)
            page.goto(URL+'/prepare/key/')
            page.get_by_role('button',name='등록 키 삭제',exact=True).click()
            expect(page.locator('.card > p > strong')).to_have_text('키 상태: 미등록')
            check_clean_key_page(page)
            page.goto(URL+'/home/')
            page.get_by_role('link',name='강의 준비 시작',exact=True).click()
            expect(page).to_have_url(URL+'/prepare/')
            check_clean_lesson_page(page,False)
            page.goto(URL+'/home/')
            page.get_by_role('button', name='안전하게 로그아웃').click()
            context.close()
            browser.close()
        user = User.objects.get(pk=account_id, email=email, is_staff=False, is_superuser=False)
        assert user.check_password(password) and user.password != password
        assert not EmailAddress.objects.get(user=user).verified
        report = {'url': URL, 'real_public_browser': True, 'signup_auto_login': True,
                  'logout_private_page_denied': True, 'wrong_password_rejected': True,
                  'correct_password_same_account_login': True, 'secure_host_only_session_cookie': True,
                  'stored_password_hashed': True, 'email_ownership_verified': False,
                  'actual_email_sent': False, 'mobile_overflow': False}
        report['annotated_home_content_removed_only']=True
        report['retained_email_actions_and_server_session_identity']=True
        report['key_settings_partial_copy_cleanup_and_synthetic_save_delete']=True
        report['lesson_form_scoped_cleanup_and_key_gate_no_generation']=True
        report['detail_cleanup_retains_schedule_and_composer_no_generation']=True
        report['common_chrome_absent_across_signup_login_home_key_and_lesson_navigation']=True
    finally:
        # Never delete a human account: email is a new random fixture address.
        User.objects.filter(email=email, is_staff=False, is_superuser=False).delete()
        Session.objects.filter(session_key__in=session_keys).delete()
        assert not User.objects.filter(email=email).exists()
    report['synthetic_account_and_sessions_cleaned'] = True
    (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
