"""Chat presentation: render Markdown without changing saved source or executing HTML."""
import uuid
from html.parser import HTMLParser
from django.test import TestCase
from .models import User, Preparation, PreparationTurn

SAMPLE = '''## 학습 목표

**유튜브 채널**을 만들고 영상을 올립니다.

- 스마트폰 준비
- 영상 업로드

1. 앱 열기
2. 채널 만들기

| 활동 | 시간 |
| --- | --- |
| 실습 | 30분 |

```text
설정 > 채널 만들기
```

[참고 자료](https://example.test/guide)
'''


class FragmentParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.tags = []
    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class ChatRenderingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('chat-ui@example.test', 'synthetic-password')
        self.client.force_login(self.user)
        self.prep = Preparation.objects.create(user=self.user)
        self.turn = PreparationTurn.objects.create(preparation=self.prep, request_id=uuid.uuid4(),
                    user_text='**요청:** 유튜브 강의\n\n- 실습 중심', assistant_text=SAMPLE, status='succeeded')
        self.url = f'/prepare/{self.prep.pk}/'

    def test_markdown_and_chat_bubbles_render_in_initial_and_polled_output(self):
        page = self.client.get(self.url)
        self.assertContains(page, 'chat-message--user')
        self.assertContains(page, 'chat-message--assistant')
        self.assertContains(page, '/static/chat.css')
        fragment = self.client.get(self.url + 'status/').json()['html']
        for expected in ('<h2>학습 목표</h2>', '<strong>유튜브 채널</strong>', '<ul>', '<ol>',
                         '<table>', '<pre><code>', '<strong>요청:</strong>'):
            self.assertIn(expected, fragment)
            self.assertContains(page, expected)
        self.assertIn('href="https://example.test/guide"', fragment)
        self.assertIn('class="markdown-table"', fragment)
        self.turn.refresh_from_db()
        self.assertEqual(self.turn.assistant_text, SAMPLE)
        self.assertEqual(self.client.get('/static/chat.css').status_code, 200)

    def test_untrusted_html_links_and_images_cannot_execute_or_track(self):
        self.turn.assistant_text = '''<script>alert(1)</script>
<iframe src="https://tracking.invalid"></iframe>
<img src="https://tracking.invalid/pixel" onerror="alert(1)">
[bad](javascript:alert(1))
[encoded](&#106;avascript:alert(1))
![외부 이미지 설명](https://tracking.invalid/pixel)
[good](https://example.test/guide)
'''
        self.turn.save(update_fields=['assistant_text'])
        fragment = self.client.get(self.url + 'status/').json()['html']
        parser = FragmentParser(); parser.feed(fragment)
        self.assertFalse(any(tag in ('script', 'iframe', 'img', 'svg', 'style') for tag, attrs in parser.tags))
        self.assertFalse(any(name.lower().startswith('on') for tag, attrs in parser.tags for name in attrs))
        for tag, attrs in parser.tags:
            if 'href' in attrs:
                # Application-authored editor navigation is not a model link.
                if attrs.get('class') == 'manual-edit-link':
                    self.assertEqual(attrs['href'], self.url+'edit/')
                else:
                    self.assertTrue(attrs['href'].startswith('https://'))
        self.assertIn('외부 이미지 설명', fragment)
        self.assertIn('&lt;script&gt;', fragment)

    def test_learner_steps_are_separate_from_teacher_notes(self):
        self.turn.assistant_text = ('## 강의안\n강사용 안내\n\n## 학습자 실습지\n오늘 할 일: 앱을 열어요.\n\n'
            '### 1. 유튜브 앱을 찾아보세요\n빨간 아이콘을 찾으세요.\n\n'
            '### 2. 유튜브 앱을 한 번 누르세요\n화면이 열리면 성공입니다.\n\n'
            '## 강사용 화면 준비\n실제 화면 캡처 필요')
        self.turn.save(update_fields=['assistant_text'])
        fragment = self.client.get(self.url+'status/').json()['html']
        self.assertIn('class="learner-worksheet"', fragment)
        self.assertEqual(fragment.count('class="learner-step"'), 2)
        self.assertLess(fragment.rfind('</section>'), fragment.index('<h2>강사용 화면 준비</h2>'))
        self.turn.refresh_from_db()
        self.assertIn('## 학습자 실습지', self.turn.assistant_text)
