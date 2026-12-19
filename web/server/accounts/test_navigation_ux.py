"""Consistent list/create navigation; isolated fixtures, never provider inference."""
from unittest.mock import patch
from django.test import TestCase, Client, override_settings
from .models import User, Worksheet, Preparation


@override_settings(ACCOUNT_EMAIL_VERIFICATION='none',AUTH_MAIL_READY=False)
class NavigationUXTests(TestCase):
    def setUp(self):
        self.user=User.objects.create_user('ux-fixture@example.test','synthetic-password')
        self.other=User.objects.create_user('ux-other@example.test','synthetic-password')
        self.client.force_login(self.user)

    def test_worksheet_list_separates_creation_and_keeps_owner_rows(self):
        sheet=Worksheet.objects.create(owner=self.user,title='사진 촬영 실습')
        Worksheet.objects.create(owner=self.other,title='다른 회원 자료')
        with patch('deploy.native_runner.generate') as generate:
            listing=self.client.get('/worksheets/')
            self.assertContains(listing,'class="resource-row"')
            self.assertContains(listing,f'href="/worksheets/{sheet.pk}/edit/"')
            self.assertContains(listing,'class="resource-chevron" aria-hidden="true">&gt;</span>')
            self.assertContains(listing,'href="/worksheets/new/"',count=1)
            main = listing.content.decode().split('<main', 1)[1].split('</main>', 1)[0]
            self.assertNotIn('<form', main)
            self.assertNotContains(listing,'name="title"')
            self.assertNotContains(listing,'다른 회원 자료')
            new=self.client.get('/worksheets/new/')
            self.assertContains(new,'action="/worksheets/new/"')
            self.assertContains(new,'name="csrfmiddlewaretoken"')
            self.assertContains(new,'name="title"')
            self.assertContains(new,'class="back-link"')
            self.assertEqual(Worksheet.objects.filter(owner=self.user).count(),1)
            self.assertFalse(Preparation.objects.exists())
            self.assertRedirects(Client().get('/worksheets/new/'),'/accounts/login/?next=/worksheets/new/')
            self.assertEqual(self.client.put('/worksheets/new/').status_code,405)
            generate.assert_not_called()

    def test_new_worksheet_keeps_create_validation_csrf_and_existing_drafts(self):
        old=Worksheet.objects.create(owner=self.user,title='기존 초안')
        with patch('deploy.native_runner.generate') as generate:
            invalid=self.client.post('/worksheets/new/',{'title':'x'*81})
            self.assertContains(invalid,'제목은 80자 이하로 입력해 주세요.',status_code=400)
            self.assertContains(invalid,'name="title"',status_code=400)
            denied=Client(enforce_csrf_checks=True);denied.force_login(self.user)
            self.assertEqual(denied.post('/worksheets/new/',{'title':'거부할 요청'}).status_code,403)
            response=self.client.post('/worksheets/new/',{'title':'새 실습지'})
            sheet=Worksheet.objects.get(owner=self.user,title='새 실습지')
            self.assertRedirects(response,f'/worksheets/{sheet.pk}/edit/')
            self.assertEqual(Worksheet.objects.filter(owner=self.user).count(),2)
            old.refresh_from_db();self.assertEqual(old.title,'기존 초안')
            generate.assert_not_called()

    def test_top_back_links_are_consistent_on_owned_screens(self):
        prep=Preparation.objects.create(user=self.user,title='강의 대화')
        sheet=Worksheet.objects.create(owner=self.user,title='그림 실습지')
        for path in ['/prepare/new/','/prepare/key/',f'/prepare/{prep.pk}/',
                     '/worksheets/new/',f'/worksheets/{sheet.pk}/edit/',f'/worksheets/{sheet.pk}/preview/']:
            with self.subTest(path=path):
                self.assertContains(self.client.get(path),'class="back-link"')
