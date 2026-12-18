import os
from pathlib import Path
import tempfile
import uuid
from unittest.mock import patch
from django.test import TransactionTestCase, override_settings
from .models import User, Preparation


class InitialLessonFormTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user('lesson-form@example.test', 'synthetic-password')
        self.client.force_login(self.user)
        self.tmp = tempfile.TemporaryDirectory(dir=tempfile.gettempdir())
        self.addCleanup(self.tmp.cleanup)
        master = Path(self.tmp.name) / 'master'
        master.write_bytes(os.urandom(32)); master.chmod(0o600)
        self.policy = override_settings(SENIOR_MASTER_KEY_PATH=str(master), SENIOR_DATA_ROOT=Path(self.tmp.name) / 'data')
        self.policy.enable(); self.addCleanup(self.policy.disable)

    def payload(self, **changes):
        return {'request_id': str(uuid.uuid4()), 'lesson_date': '2026-12-09',
                'start_time': '11:00', 'duration_minutes': '60',
                'topic': '유튜브 채널 만들고 영상 올리기', **changes}

    @override_settings(AUTH_MAIL_READY=False, ACCOUNT_EMAIL_VERIFICATION='none')
    def test_new_page_cleanup_keeps_form_gate_and_list_navigation(self):
        from .credentials import save_key
        prep=Preparation.objects.create(user=self.user,title='보존할 강의 준비 대화')
        with patch('deploy.native_runner.generate') as provider:
            for registered in [False,True]:
                if registered:save_key(self.user,'sk-'+'synthetic-lesson-page-cleanup'*2)
                listing=self.client.get('/prepare/')
                self.assertContains(listing,'보존할 강의 준비 대화')
                self.assertContains(listing,'href="/prepare/new/"')
                self.assertNotContains(listing,'name="lesson_date"')
                page=self.client.get('/prepare/new/')
                for removed in ['나의 새로운 시작','현재는 이메일 확인 없이',
                                '시간대: 한국 표준시','선택한 날짜의 연도와 시간대는',
                                '요청·응답은 Cloudflare AI Gateway에 기록됩니다.',
                                '안전한 계정부터, 한 걸음씩 시작합니다.']:
                    self.assertNotContains(page,removed)
                for retained in ['NEXT LESSON','다음 강의 준비',
                                 '날짜와 시간, 주제를 선택하면 바로 강의안 초안을 만듭니다.',
                                 '본인의 OpenAI API 사용료가 발생합니다.','강의안 초안 만들기']:
                    self.assertContains(page,retained)
                self.assertNotContains(page,prep.title)
                self.assertEqual(set(page.context['form'].fields),{'request_id','lesson_date','start_time','duration_minutes','location','class_name','topic'})
                self.assertContains(page,'action="/prepare/new/"')
                self.assertContains(page,'method="post"')
                self.assertContains(page,'name="csrfmiddlewaretoken"')
                if not registered:
                    self.assertContains(page,'본인의 OpenAI API 키를 등록')
                    self.assertContains(page,'disabled')
                else:self.assertNotContains(page,'시작 전')
            provider.assert_not_called()
        self.assertEqual(Preparation.objects.filter(user=self.user).count(),1)
        self.assertFalse(prep.turns.exists())

    def test_saved_conversation_rows_and_separate_new_lesson_link(self):
        from django.test import Client
        from .models import PreparationTurn
        prep=Preparation.objects.create(user=self.user,title='먼저 볼 준비 대화')
        other=User.objects.create_user('other-list@example.test','synthetic-password')
        Preparation.objects.create(user=other,title='다른 사람 비공개 대화')
        with patch('deploy.native_runner.generate') as provider:
            page=self.client.get('/prepare/')
            body=page.content.decode()
            self.assertContains(page,'<ul class="preparation-list"')
            self.assertContains(page,f'href="/prepare/{prep.pk}/"')
            self.assertContains(page,'class="preparation-chevron" aria-hidden="true">&gt;</span>',html=False)
            self.assertNotContains(page,'다른 사람 비공개 대화')
            self.assertNotContains(page,'<form')
            self.assertNotContains(page,'name="lesson_date"')
            self.assertContains(page,'id="new-lesson-link"')
            self.assertContains(page,'href="/prepare/new/"',count=1)
            self.assertLess(body.index(prep.title),body.index('id="new-lesson-link"'))
            self.assertNotContains(page,'안전한 계정부터, 한 걸음씩 시작합니다.')
            new=self.client.get('/prepare/new/')
            self.assertEqual(new.status_code,200)
            self.assertEqual(Preparation.objects.filter(user=self.user).count(),1)
            self.assertFalse(PreparationTurn.objects.exists())
            self.assertRedirects(Client().get('/prepare/new/'),'/accounts/login/?next=/prepare/new/')
            self.assertEqual(self.client.put('/prepare/new/').status_code,405)
            prep.delete()
            empty=self.client.get('/prepare/')
            self.assertContains(empty,'아직 준비 대화가 없습니다.')
            self.assertContains(empty,'href="/prepare/new/"',count=1)
            self.assertNotContains(empty,'<form')
            provider.assert_not_called()

    @override_settings(AUTH_MAIL_READY=False, ACCOUNT_EMAIL_VERIFICATION='none')
    def test_detail_cleanup_keeps_actual_schedule_and_conversation_controls(self):
        from .credentials import save_key
        from .models import PreparationTurn
        context={'starts_at':'2026-12-16T11:00:00+09:00','timezone':'Asia/Seoul','duration_minutes':50,'topic':'합성 화면 검증'}
        prep=Preparation.objects.create(user=self.user,title=context['topic'],lecture_context=context)
        turn=PreparationTurn.objects.create(preparation=prep,request_id=uuid.uuid4(),user_text='보존할 합성 요청',assistant_text='## 강의안\n보존할 합성 답변',status='succeeded')
        with patch('deploy.native_runner.generate') as provider:
            for registered in [False,True]:
                if registered:save_key(self.user,'sk-'+'synthetic-detail-cleanup'*2)
                page=self.client.get(f'/prepare/{prep.pk}/')
                for removed in ['나의 새로운 시작','현재는 이메일 확인 없이',
                                '기본 시간대는 한국 표준시입니다.','시간 검증·PDF는 아직 제공하지 않습니다.',
                                '안전한 계정부터, 한 걸음씩 시작합니다.']:
                    self.assertNotContains(page,removed)
                for retained in ['LESSON DRAFT','합성 화면 검증','처음 선택한 강의 조건',
                                 '2026년 12월 16일 11:00','한국 표준시','50분',
                                 '이 강의의 그림 실습지 만들기','준비 대화 목록','내 API 키',
                                 '보존할 합성 요청','보존할 합성 답변','preparation-turns']:
                    self.assertContains(page,retained)
                if registered:
                    self.assertContains(page,'name="message"')
                    self.assertContains(page,'<p class="muted">본인의 OpenAI API 사용료가 발생합니다.</p>',html=True)
                    self.assertNotContains(page,'API 키·비밀번호·학생 개인정보는 대화에 넣지 마세요.')
                    self.assertNotContains(page,'응답까지 잠시 걸릴 수 있으며 자동 재시도하지 않습니다.')
                    self.assertNotContains(page,'요청과 응답 내용은 운영자의 Cloudflare AI Gateway에 기록됩니다.')
                else:self.assertNotContains(page,'name="message"')
            provider.assert_not_called()
        prep.refresh_from_db();turn.refresh_from_db()
        self.assertEqual(prep.lecture_context,context)
        self.assertEqual(turn.assistant_text,'## 강의안\n보존할 합성 답변')

    def test_location_class(self):
        from .credentials import save_key
        save_key(self.user, 'sk-' + 'x'*48)
        page = self.client.get('/prepare/new/')
        for key in ('location','class_name'):
            self.assertContains(page, f'name="{key}"')
        with patch('deploy.native_runner.generate',return_value={'text':'강의안'}) as ai:
            response = self.client.post('/prepare/new/',self.payload(location=' 천안복지관 ',class_name='월요 초급반'))
            self.assertEqual(response.status_code,302)
            detail = self.client.get(response.url)
            prep = Preparation.objects.get(user=self.user)
            for key,value in [('location','천안복지관'),('class_name','월요 초급반')]:
                self.assertEqual(prep.lecture_context[key],value)
                self.assertContains(detail,value)
                self.assertIn(value,ai.call_args.args[1][-1]['content'])
            self.assertEqual(ai.call_count,1)

    def test_missing_conditions_does_not_create_conversation(self):
        response = self.client.post('/prepare/new/', {})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Preparation.objects.filter(user=self.user).exists())
        self.assertContains(response, '강의 날짜')
        self.assertContains(response, '강의 주제')

    def test_complete_form_dispatches_explicit_year_kst_and_replays_once(self):
        from .credentials import save_key
        from django.db import connection
        save_key(self.user, 'sk-synthetic-calendar-member-1234567890')
        payload = self.payload(timezone='UTC')
        seen = []
        def provider(key, history, **kwargs):
            self.assertFalse(connection.in_atomic_block)
            seen.append(history)
            return {'text': '강사용 강의안과 학습자 실습지 초안'}
        with patch('deploy.native_runner.generate', side_effect=provider) as generate:
            response = self.client.post('/prepare/new/', payload)
            self.assertEqual(response.status_code, 302)
            self.assertEqual(self.client.post('/prepare/', payload).status_code, 302)
            self.assertEqual(generate.call_count, 1)
        prep = Preparation.objects.get(user=self.user)
        self.assertEqual(prep.lecture_context['starts_at'], '2026-12-09T11:00:00+09:00')
        self.assertEqual(prep.lecture_context['timezone'], 'Asia/Seoul')
        self.assertEqual(prep.lecture_context['duration_minutes'], 60)
        self.assertEqual(prep.title, payload['topic'])
        self.assertIn('2026-12-09T11:00:00+09:00', seen[0][-1]['content'])
        self.assertIn('Asia/Seoul', seen[0][-1]['content'])
        self.assertIn('강사용 강의안 초안만 작성해 주세요.', seen[0][-1]['content'])
        self.assertIn('학습자용 자료는 그림 실습지로 대체', seen[0][-1]['content'])
        self.assertNotIn('강사용 강의안과 학습자 실습지 초안을 작성', seen[0][-1]['content'])
        self.assertIn('다시 확인하지 마세요', seen[0][-1]['content'])
        self.assertTrue(prep.turns.get().archived)
        page = self.client.get(response['Location'])
        self.assertContains(page, '2026년 12월 09일 11:00')
        self.assertContains(page, '한국 표준시')

    def test_invalid_date_or_duration_cannot_dispatch(self):
        for changes in [{'lesson_date': '12/9'}, {'lesson_date': '2026-02-30'}, {'duration_minutes': '0'}, {'topic': ''}]:
            with self.subTest(changes=changes), patch('deploy.native_runner.generate') as generate:
                response = self.client.post('/prepare/new/', self.payload(**changes))
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context['form'].errors)
                generate.assert_not_called()
        self.assertFalse(Preparation.objects.filter(user=self.user).exists())

    def test_missing_key_keeps_form_without_creating_or_billing(self):
        payload = self.payload()
        with patch('deploy.native_runner.generate') as generate:
            response = self.client.post('/prepare/new/', payload)
            self.assertEqual(response.status_code, 200)
            generate.assert_not_called()
        self.assertContains(response, payload['topic'])
        self.assertFalse(Preparation.objects.filter(user=self.user).exists())

    def test_start_time_picker_has_half_hour_options_from_nine_to_twenty(self):
        from datetime import time
        from django import forms
        from .lesson_forms import InitialLessonForm
        field = InitialLessonForm().fields['start_time']
        self.assertIsInstance(field.widget, forms.Select)
        expected = [('', '시작 시간을 선택하세요')] + [
            (f'{minute//60:02d}:{minute%60:02d}', f'{minute//60}:{minute%60:02d}')
            for minute in range(9*60, 20*60+1, 30)
        ]
        self.assertEqual(list(field.choices), expected)
        self.assertIsNone(InitialLessonForm().initial.get('start_time'))
        for value, label in expected[1:]:
            with self.subTest(value=value):
                form = InitialLessonForm(self.payload(start_time=value))
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data['start_time'], time.fromisoformat(value))
                self.assertEqual(form.lecture_context()['starts_at'], f'2026-12-09T{value}:00+09:00')
        page = self.client.get('/prepare/new/')
        self.assertContains(page, '<select name="start_time"')
        self.assertNotContains(page, 'type="time"')
        self.assertContains(page, '>9:00</option>')
        self.assertContains(page, '>20:00</option>')

    def test_start_time_outside_picker_cannot_create_or_dispatch(self):
        for value in ['', '08:30', '20:30', '09:15', '20:00:01', 'not-a-time']:
            with self.subTest(value=value), patch('deploy.native_runner.generate') as generate:
                page = self.client.post('/prepare/new/', self.payload(start_time=value))
                self.assertEqual(page.status_code, 200)
                self.assertIn('start_time', page.context['form'].errors)
                generate.assert_not_called()
        self.assertFalse(Preparation.objects.filter(user=self.user).exists())

    def test_picker_retains_selected_time_when_another_field_is_invalid(self):
        with patch('deploy.native_runner.generate') as generate:
            page = self.client.post('/prepare/new/', self.payload(start_time='09:30', topic=''))
            self.assertEqual(page.status_code, 200)
            self.assertIn('value="09:30" selected', str(page.context['form']['start_time']))
            generate.assert_not_called()

    def test_picker_uses_korean_current_date_including_year_rollover(self):
        from datetime import datetime, timezone
        from .lesson_forms import InitialLessonForm
        with patch('django.utils.timezone.now', return_value=datetime(2026, 12, 31, 20, tzinfo=timezone.utc)):
            form = InitialLessonForm()
        self.assertEqual(form.initial['lesson_date'].isoformat(), '2027-01-01')
        self.assertNotIn('timezone', form.fields)
        self.assertEqual(form.fields['lesson_date'].widget.input_type, 'date')
        self.assertEqual(form.fields['start_time'].widget.input_type, 'select')
