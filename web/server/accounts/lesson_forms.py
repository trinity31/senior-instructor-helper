"""Explicit first-lesson inputs; Korean service timezone is server-owned."""
from datetime import datetime
import json
import uuid
from zoneinfo import ZoneInfo
from django import forms
from django.utils import timezone

KOREA = ZoneInfo('Asia/Seoul')


class InitialLessonForm(forms.Form):
    request_id = forms.UUIDField(widget=forms.HiddenInput)
    lesson_date = forms.DateField(label='강의 날짜', input_formats=['%Y-%m-%d'], widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))
    start_time = forms.TimeField(label='시작 시각', input_formats=['%H:%M'], widget=forms.TimeInput(format='%H:%M', attrs={'type': 'time'}))
    duration_minutes = forms.IntegerField(label='소요 시간(분)', min_value=1, max_value=1440,
                       widget=forms.NumberInput(attrs={'placeholder': '예: 60', 'inputmode': 'numeric'}))
    topic = forms.CharField(label='강의 주제', max_length=1000, widget=forms.Textarea(attrs={
            'rows': 3, 'class': 'chat-input', 'placeholder': '예: 유튜브 채널 만들고 영상 올리기'}))

    def __init__(self, *args, **kwargs):
        initial = {'request_id': uuid.uuid4(), 'lesson_date': timezone.localdate(timezone.now(), KOREA)}
        initial.update(kwargs.pop('initial', {}))
        super().__init__(*args, initial=initial, **kwargs)

    def lecture_context(self):
        values = self.cleaned_data
        starts_at = datetime.combine(values['lesson_date'], values['start_time'], tzinfo=KOREA)
        return {'starts_at': starts_at.isoformat(), 'timezone': 'Asia/Seoul',
                'duration_minutes': values['duration_minutes'], 'topic': values['topic']}


def initial_lesson_message(context):
    return ('다음 강의 한 건의 강사용 강의안 초안만 작성해 주세요.\n'
            '학습자용 자료는 그림 실습지로 대체하므로 별도의 학습자 실습지 본문은 생성하지 마세요. '
            '강사용 안내에 필요한 실제 화면 캡처 준비 사항만 간단히 포함해 주세요.\n'
            '아래는 날짜 선택기와 입력 폼에서 확정한 강의 조건입니다. '
            '연도와 시간대는 이미 확정됐으므로 다시 확인하지 마세요. '
            '기종 등 부가 정보가 없으면 확인 필요로 표시하고 초안을 먼저 작성해 주세요.\n'
            + json.dumps(context, ensure_ascii=False, indent=2))
