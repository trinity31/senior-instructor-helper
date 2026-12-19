from django.test import TestCase
from django.urls import reverse
from .models import Preparation, User, Worksheet


class KyoanDesignTests(TestCase):
    def test_brand_and_shared_tokens_on_core_screens(self):
        user = User.objects.create_user('kyoan@example.test')
        prep = Preparation.objects.create(user=user, title='사진 보내기')
        sheet = Worksheet.objects.create(owner=user, title='사진 실습지')
        guest = [('landing', []), ('account_login', []), ('account_signup', []), ('account_reset_password', [])]
        protected = [('home', []), ('member_preparations', []), ('member_preparation_new', []),
                     ('member_preparation', [prep.pk]), ('member_key', []), ('worksheets', []),
                     ('worksheet_new', []), ('worksheet_edit', [sheet.pk])]
        for signed_in, screens in ((False, guest), (True, protected)):
            if signed_in:
                self.client.force_login(user)
            for name, args in screens:
                with self.subTest(page=name):
                    page = self.client.get(reverse(name, args=args))
                    self.assertContains(page, '수업공방')
                    self.assertContains(page, '/static/design-tokens.css')
                    self.assertNotContains(page, 'ACCOUNT · 안전한 시작')
                    if not signed_in or name == 'member_key':
                        self.assertIn("script-src 'none'", page['Content-Security-Policy'])

    def test_landing_sample_matches_the_two_artifact_types(self):
        page = self.client.get(reverse('landing'))
        self.assertContains(page, '<mark class="hl">강의안과 그림 실습지</mark>', html=True)
        self.assertContains(page, '<dt>대상</dt><dd>스마트폰 입문 수강생</dd>', html=True)

    def test_shared_tokens_are_served_at_fixed_url(self):
        response = self.client.get('/static/design-tokens.css')
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/css', response['Content-Type'])
        self.assertIn(b'--redpen:', b''.join(response.streaming_content))
