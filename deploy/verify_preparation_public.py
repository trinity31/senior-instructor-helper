"""Published HTTPS UI/ownership check. Synthetic accounts/keys; NO inference.
Never reads or decrypts a human credential; fixture objects are deleted exactly.
"""
import json
import os
from pathlib import Path
import secrets
import sys
import uuid
import shutil
from concurrent.futures import ThreadPoolExecutor
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'web.server.authsite.settings')
import django
django.setup()
from django.contrib.sessions.models import Session
from web.server.accounts.models import User, MemberAPIKey, Preparation, PreparationTurn, PreparationApproval
from django.conf import settings
from django.db import connections
from playwright.sync_api import sync_playwright, expect

URL = 'https://seniors.trinityai.cloud'
OUT = ROOT / 'evidence/preparation-public'
RICH_FIXTURE = '''## 합성 검증 완료: 공개 화면에 답변 자동 표시

### 학습 목표
**유튜브 채널**을 만들고 첫 영상을 올려봅니다.

- 스마트폰과 계정 준비
- 영상 업로드 순서 익히기

| 활동 | 시간 | 준비물 |
| --- | --- | --- |
| 영상 올리기 실습 | 30분 | 스마트폰 |

## 학습자 실습지
오늘 할 일: 유튜브 앱을 열어봅니다.

### 1. 유튜브 앱을 찾아보세요
빨간 바탕에 흰 삼각형이 있는 모양을 찾으세요.

### 2. 유튜브 앱을 한 번 누르세요
유튜브 화면이 열리면 성공입니다.

화면이 다르면 손을 들고 강사에게 보여주세요.

## 강사용 화면 준비
실제 스마트폰의 홈 화면과 앱 실행 직후 화면 캡처를 준비해 주세요.

```text
유튜브 앱 > 만들기 > 동영상 업로드
```
'''


def create_pending_fixture(email):
    # Synthetic state only, never a provider request. ORM stays off Playwright's loop.
    try:
        user = User.objects.get(email=email)
        prep = Preparation.objects.create(user=user, title='공개 화면 자동 표시 합성 테스트')
        turn = PreparationTurn.objects.create(preparation=prep, request_id=uuid.uuid4(),
                    user_text='합성 상태 조회 테스트 · 실제 AI 요청 아님', status='running')
        return prep.pk, turn.pk
    finally:
        connections.close_all()


def finish_fixture(turn_id):
    try:
        assert PreparationTurn.objects.filter(pk=turn_id, status='running').update(
            status='succeeded', assistant_text=RICH_FIXTURE) == 1
    finally:
        connections.close_all()


def verify_approval_and_add_draft(preparation_id):
    try:
        prep = Preparation.objects.get(pk=preparation_id)
        approval = prep.approvals.get()
        assert approval.version == 1 and approval.archived
        assert approval.owner_id == prep.user_id
        assert approval.snapshot['content'] == RICH_FIXTURE
        root = Path(getattr(settings, 'SENIOR_DATA_ROOT', settings.BASE_DIR/'data'))
        archive = root/'users'/str(prep.user_id)/'approvals'/str(prep.pk)/(str(approval.pk)+'.json')
        data = json.loads(archive.read_bytes())
        assert data['snapshot'] == approval.snapshot and data['content_hash'] == approval.content_hash
        PreparationTurn.objects.create(preparation=prep, request_id=uuid.uuid4(),
            user_text='합성 수정 요청', assistant_text='## 승인 이후의 합성 새 초안', status='succeeded')
        approval.refresh_from_db()
        assert approval.snapshot['content'] == RICH_FIXTURE
        assert json.loads(archive.read_bytes()) == data
        return approval.pk
    finally:
        connections.close_all()


def main():
    nonce = uuid.uuid4().hex
    email = 'qa-prepare-' + nonce + '@example.test'
    other_email = 'qa-foreign-' + nonce + '@example.test'
    password = 'synthetic-' + secrets.token_hex(12)
    token = 'sk-synthetic-published-ui-only-' + secrets.token_hex(12)
    session_keys = set()
    other = User.objects.create_user(other_email, password)
    foreign = Preparation.objects.create(user=other, title='private-foreign-fixture')
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        with ThreadPoolExecutor(max_workers=1) as fixtures, sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(viewport={'width': 390, 'height': 844})
            page = context.new_page()
            page.goto(URL + '/accounts/signup/')
            page.locator('[name=email]').fill(email)
            page.locator('[name=password1]').fill(password)
            page.locator('[name=password2]').fill(password)
            page.get_by_role('button', name='계정 만들기').click()
            expect(page.get_by_role('heading', name='로그인되었습니다')).to_be_visible()
            for cookie in context.cookies():
                if cookie['name'] == 'senior_instructor_sessionid': session_keys.add(cookie['value'])
            page.get_by_role('link', name='내 API 키 설정').click()
            page.locator('[name=api_key]').fill(token)
            page.get_by_role('button', name='암호화 저장').click()
            expect(page.locator('strong')).to_contain_text('등록됨')
            assert token not in page.content()
            assert page.locator('[name=api_key]').input_value() == ''
            page.screenshot(path=str(OUT / 'key-settings-mobile.png'), full_page=True)
            page.get_by_role('link', name='강의 준비로 이동').click()
            expect(page.locator('[name=lesson_date]')).to_be_visible()
            assert page.locator('[name=lesson_date]').get_attribute('type') == 'date'
            page.locator('[name=lesson_date]').fill('2026-12-09')
            page.locator('[name=start_time]').select_option('11:00')
            page.locator('[name=duration_minutes]').fill('60')
            page.locator('[name=topic]').fill('유튜브 채널 만들고 영상 올리기')
            assert page.locator('[name=timezone]').count() == 0
            expect(page.locator('.card')).to_contain_text('한국 표준시')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            # The initial form now starts paid inference: NEVER submit this live fixture.
            page.screenshot(path=str(OUT / 'new-preparation-mobile.png'), full_page=True)
            own_id, turn_id = fixtures.submit(create_pending_fixture, email).result(timeout=10)
            page.goto(URL + f'/prepare/{own_id}/')
            expect(page.locator('#preparation-turns')).to_contain_text('자동으로 표시')
            page.locator('[name=message]').fill('아직 전송하지 않은 합성 수정 초안')
            origin = page.evaluate('performance.timeOrigin')
            fixtures.submit(finish_fixture, turn_id).result(timeout=10)
            expect(page.locator('#preparation-turns')).to_contain_text('공개 화면에 답변 자동 표시', timeout=15000)
            expect(page.locator('#response-status')).to_contain_text('완료된 답변')
            expect(page.locator('#response-check')).to_be_hidden()
            expect(page.locator('.chat-message--user')).to_be_visible()
            expect(page.locator('.chat-message--assistant strong')).to_contain_text('유튜브 채널')
            expect(page.locator('.markdown-content table')).to_have_count(1)
            expect(page.locator('.markdown-content pre code')).to_have_count(1)
            expect(page.locator('.learner-step')).to_have_count(2)
            assert page.locator('.learner-step p').first.evaluate('el => getComputedStyle(el).fontSize') == '24px'
            assert page.locator('.learner-step p').first.evaluate('el => getComputedStyle(el).wordBreak') == 'keep-all'
            page.locator('.learner-worksheet').screenshot(path=str(OUT/'learner-worksheet-mobile.png'))
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert page.locator('[name=message]').input_value() == '아직 전송하지 않은 합성 수정 초안'
            assert page.evaluate('performance.timeOrigin') == origin
            page.screenshot(path=str(OUT / 'automatic-response-mobile.png'), full_page=True)
            page.locator('#preparation-turns').screenshot(path=str(OUT / 'chat-markdown-mobile.png'))
            page.set_viewport_size({'width': 1280, 'height': 900})
            page.locator('#preparation-turns').screenshot(path=str(OUT / 'chat-markdown-desktop.png'))
            page.set_viewport_size({'width': 390, 'height': 844})
            page.locator('[name=message]').fill('')
            page.get_by_role('button', name='최종 승인', exact=True).click()
            expect(page.locator('.approval-summary')).to_contain_text('수업에 사용할 강의안을 저장했어요')
            page.locator('.approval-history summary').click()
            expect(page.locator('.approval-history').get_by_text('확정본 v1', exact=True)).to_be_visible()
            approval_url = page.url
            page.screenshot(path=str(OUT/'approved-v1-mobile.png'), full_page=True)
            fixtures.submit(verify_approval_and_add_draft, own_id).result(timeout=10)
            page.goto(URL+f'/prepare/{own_id}/')
            expect(page.locator('.approval-summary')).to_contain_text('새 초안')
            old = context.request.get(approval_url)
            assert old.status == 200 and '유튜브 채널' in old.text()
            assert '승인 이후의 합성 새 초안' not in old.text()
            assert context.request.post(URL+f'/prepare/{foreign.pk}/approve/', data={'approval_token':'invalid'}).status in (403, 404)
            assert context.request.get(URL + f'/prepare/{foreign.pk}/status/').status == 404
            assert context.request.get(URL + f'/prepare/{foreign.pk}/').status == 404
            for private in ['/.env', '/data/private/agent-master.key', '/data/runtime/manifest.json']:
                assert context.request.get(URL + private).status == 404
            page.goto(URL + '/prepare/key/')
            page.get_by_role('button', name='등록 키 삭제').click()
            expect(page.locator('strong')).to_contain_text('미등록')
            page.goto(URL + '/home/')
            page.get_by_role('button', name='안전하게 로그아웃').click()
            context.close(); browser.close()
        user = User.objects.get(email=email)
        assert not MemberAPIKey.objects.filter(user=user).exists()
        assert Preparation.objects.filter(user=user).count() == 1
        assert PreparationApproval.objects.filter(owner=user).count() == 1
    finally:
        root = Path(getattr(settings, 'SENIOR_DATA_ROOT', settings.BASE_DIR/'data'))
        fixture_uids = list(User.objects.filter(email__in=[email, other_email], is_staff=False, is_superuser=False).values_list('pk', flat=True))
        for uid in fixture_uids:
            folder = root/'users'/str(uid)
            if folder.exists():
                assert not folder.is_symlink()
                shutil.rmtree(folder)
                assert not folder.exists()
        User.objects.filter(email__in=[email, other_email], is_staff=False, is_superuser=False).delete()
        assert not PreparationApproval.objects.filter(owner_id__in=fixture_uids).exists()
        Session.objects.filter(session_key__in=session_keys).delete()
        assert not User.objects.filter(email__in=[email, other_email]).exists()
    report = {'published_url': URL, 'real_public_browser': True, 'key_save_clear_delete': True,
              'initial_date_time_topic_form': True, 'foreign_conversation_denied': True,
              'synthetic_completion_auto_display_on_public_page': True,
              'unsent_draft_preserved_without_reload': True, 'foreign_status_denied': True,
              'chat_bubbles_and_markdown_headings_lists_tables_code': True,
              'large_type_one_action_learner_steps': True,
              'explicit_human_approval_snapshot_and_folder_readback': True,
              'later_draft_does_not_change_final': True,
              'synthetic_approvals_and_folder_copies_cleaned': True,
              'private_key_runtime_env_paths_denied': True, 'mobile_overflow': False,
              'actual_provider_calls': 0, 'synthetic_users_keys_conversations_sessions_cleaned': True}
    (OUT / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
