"""Read-only public browser QA, except empty invalid/CSRF-rejected auth forms.
Creates no accounts and sends no email. TLS verification remains enabled.
"""
import hashlib
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'evidence/public-https'
URL = 'https://seniors.trinityai.cloud'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={'width': 1280, 'height': 900})
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        responses = {}
        for path, heading in [('/', '경험의 다음 장을'), ('/accounts/login/', '다시 만나 반갑습니다'),
                              ('/accounts/signup/', '이메일로 회원가입'), ('/accounts/password/reset/', '비밀번호 재설정')]:
            response = page.goto(URL + path, wait_until='networkidle')
            assert response.status == 200, path
            assert heading in page.locator('h1').inner_text(), path
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), path
            responses[path] = response.status
        page.goto(URL + '/accounts/login/', wait_until='networkidle')
        page.screenshot(path=str(OUT / 'login-desktop.png'), full_page=True)
        page.set_viewport_size({'width': 390, 'height': 844})
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        page.screenshot(path=str(OUT / 'login-mobile.png'), full_page=True)
        input_font_size = float(page.locator('input[name=login]').evaluate('(el) => getComputedStyle(el).fontSize').removesuffix('px'))
        assert input_font_size >= 16, input_font_size
        cookies = {c['name']: c for c in context.cookies()}
        csrf = cookies['senior_instructor_csrftoken']
        assert csrf['secure'] and csrf['httpOnly'] and csrf['sameSite'] == 'Lax'
        assert csrf['domain'] == 'seniors.trinityai.cloud'
        for path in ['/.env', '/data/db/auth.sqlite3', '/api/agent/', '/admin/']:
            response = context.request.get(URL + path)
            assert response.status == 404, path
            responses[path] = response.status
        css = context.request.get(URL + '/static/auth.css')
        assert css.status == 200
        assert hashlib.sha256(css.body()).digest() == hashlib.sha256((ROOT / 'web/static/auth.css').read_bytes()).digest()
        # Empty form cannot validate/create an account; only exercises public proxy CSRF.
        headers = {'Origin': URL, 'Referer': URL + '/accounts/signup/', 'X-CSRFToken': csrf['value']}
        valid_origin = context.request.post(URL + '/accounts/signup/', form={}, headers=headers)
        assert valid_origin.status == 200, valid_origin.status
        invalid_origin = context.request.post(URL + '/accounts/signup/', form={},
                                              headers={**headers, 'Origin': 'https://untrusted.example'})
        assert invalid_origin.status == 403
        spoof = context.request.get(URL + '/accounts/login/', headers={'X-Forwarded-Proto': 'http'}, max_redirects=0)
        assert spoof.status == 200
        redirect = context.request.get('http://seniors.trinityai.cloud/accounts/login/', max_redirects=0)
        assert redirect.status in {301, 308}
        assert redirect.headers['location'] == URL + '/accounts/login/'
        assert errors == [], errors
        report = {'url': URL, 'real_public_browser': True, 'responses': responses,
                  'secure_host_only_csrf_cookie': True, 'same_origin_invalid_form': valid_origin.status,
                  'foreign_origin_denied': invalid_origin.status, 'proxy_header_spoof_overwritten': True,
                  'http_to_https': redirect.status, 'desktop_and_mobile_overflow': False,
                  'public_css_matches_local': True, 'page_errors': errors,
                  'actual_email_delivery_tested': False, 'accounts_created': False}
        (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False, indent=2))
        context.close()
        browser.close()


if __name__ == '__main__':
    main()
