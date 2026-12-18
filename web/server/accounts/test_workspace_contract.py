"""UI-only contract: compare retained text, links and POST fields with the frozen UI."""
import copy
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import uuid
from django.conf import settings
from django.test import TestCase, override_settings
from .models import User, MemberAPIKey, Preparation, PreparationTurn, Worksheet


class PageContract(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.text = Counter()
        self.links = Counter()
        self.forms = []
        self.form = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a' and attrs.get('href') != '#main':
            self.links[attrs.get('href')] += 1
        if tag == 'form':
            self.form = {'method': attrs.get('method', 'get'), 'action': attrs.get('action', ''), 'fields': Counter()}
            self.forms.append(self.form)
        if self.form is not None and tag in {'input', 'select', 'textarea'}:
            keys = ['name', 'type', 'required', 'disabled', 'min', 'max', 'maxlength', 'accept', 'multiple']
            self.form['fields'][(tag, tuple((k, attrs[k]) for k in keys if k in attrs))] += 1

    def handle_endtag(self, tag):
        if tag == 'form':
            self.form = None

    def handle_data(self, data):
        text = ' '.join(data.split())
        # Compare behavior and copy independently of the approved product rename.
        if text == '수업공방' or text.endswith(' · 수업공방'):
            text = text.removesuffix('수업공방') + '시니어 강사'
        if text and text != '본문으로 건너뛰기':
            self.text[text] += 1


@override_settings(ACCOUNT_EMAIL_VERIFICATION='none', AUTH_MAIL_READY=False)
class WorkspaceContractTests(TestCase):
    def test_current_candidate_preserves_baseline_text_links_and_post_fields(self):
        root = Path(__file__).resolve().parents[3]
        baseline = root/'tests/fixtures/workspace_baseline'
        # Frozen public templates retain the old UI contract without private release artifacts.
        templates = copy.deepcopy(settings.TEMPLATES)
        templates[0]['DIRS'] = [baseline/'web/templates', root/'web/templates']
        user = User.objects.create_user('ui-contract@example.test', 'synthetic-ui-contract')
        MemberAPIKey.objects.create(user=user, encrypted_key=b'ui-only-no-provider')
        prep = Preparation.objects.create(user=user, title='합성 디자인 계약 검증')
        PreparationTurn.objects.create(preparation=prep, request_id=uuid.uuid4(), status='succeeded',
                                       user_text='합성 요청', assistant_text='## 합성 강의안\n본문 보존')
        sheet = Worksheet.objects.create(owner=user, title='합성 그림 실습지')
        self.client.force_login(user)
        for path in ['/prepare/', '/prepare/new/', f'/prepare/{prep.pk}/', '/worksheets/',
                     f'/worksheets/{sheet.pk}/edit/', '/prepare/key/', '/home/']:
            with self.subTest(path=path):
                with override_settings(TEMPLATES=templates):
                    before = self.client.get(path)
                after = self.client.get(path)
                self.assertEqual(before.status_code, 200)
                self.assertEqual(after.status_code, 200)
                old, new = PageContract(before.content.decode()), PageContract(after.content.decode())
                if path == f'/prepare/{prep.pk}/':
                    # Authorized deletion adds exactly one link, not a form or
                    # any change to the frozen conversation/content contract.
                    old.text['삭제'] += 1
                    old.links[f'/prepare/{prep.pk}/delete/'] += 1
                self.assertEqual(new.text, old.text)
                self.assertEqual(new.links, old.links)
                self.assertEqual(new.forms, old.forms)
