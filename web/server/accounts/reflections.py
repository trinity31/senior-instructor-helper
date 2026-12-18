import uuid
from datetime import datetime
from django import forms
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .credentials import owner_write_barrier
from .lesson_forms import KOREA
from .models import Preparation, Worksheet, Reflection, ReflectionGeneration


from .worksheet_service import snapshot, view_steps


class NoteForm(forms.Form):
    lesson = forms.CharField(label='수업 전반', required=False, max_length=10000,
        widget=forms.Textarea(attrs={'rows':5,'placeholder':'수업에서 기억에 남는 일을 자유롭게 적어 보세요.'}))

    def __init__(self, data, note, steps):
        super().__init__(data, initial={'lesson':note.lesson if note else ''})
        for step in steps:
            name = 'pic_' + step['id']
            self.fields[name] = forms.CharField(required=False, max_length=2000,
                label=f"{step['number']}단계 복기", initial=step['memo'],
                widget=forms.Textarea(attrs={'rows':3,'placeholder':'이 그림에서 어려웠던 점이나 바꿀 내용을 적어 보세요.'}))
            step['field'] = self[name]

    def clean(self):
        values = super().clean()
        if not self.errors and not any(values.values()):
            raise forms.ValidationError('수업 전반이나 그림 한 곳에 내용을 적어 주세요.')
        return values


@never_cache
@login_required
@require_http_methods(['GET','POST'])
@transaction.atomic
def reflections(request, prep_id=None, sheet_id=None):
    post = request.method == 'POST'
    if post:
        owner_write_barrier(request.user.pk)
    sheet = prep = None
    if sheet_id:
        sheet = get_object_or_404(Worksheet, pk=sheet_id, owner=request.user, preparation__deleted_at__isnull=True)
        prep_id = sheet.preparation_id
    if prep_id:
        prep = get_object_or_404(Preparation, pk=prep_id, user=request.user, deleted_at__isnull=True)
        sheet = Worksheet.objects.filter(preparation=prep,owner=request.user).first()
    parent = prep or sheet
    notes = parent.reflection_set.all()
    context = prep.lecture_context if prep else {}
    day = timezone.localdate(timezone.now(), KOREA)
    if context.get('starts_at'):
        day = datetime.fromisoformat(context['starts_at']).astimezone(KOREA).date()
    values = request.POST if post else request.GET
    key = values.get('note')
    action = values.get('action','new')
    if action not in ('new','edit','delete') or (action == 'new') != (key is None):
        raise Http404
    note = None
    if key is not None:
        try:
            pk = forms.UUIDField().clean(key)
        except forms.ValidationError:
            raise Http404
        note = get_object_or_404(notes,pk=pk)
    elif not post:
        note = notes.first()
        if note:
            action = 'view'
    saved = note.picture_notes if note else {}
    data = snapshot(sheet) if sheet else {'steps':[]}
    current = {item['id']:item for item in data['steps']}
    if sheet:
        for step_id, entry in saved.items():
            if step_id not in current and entry['sheet'] == str(sheet.pk):
                data['steps'].append(entry['step'])
    steps = view_steps(data)
    for step in steps:
        step['memo'] = saved.get(step['id'],{}).get('text','')
        step['removed'] = step['id'] not in current
    form = NoteForm(request.POST if post else None,note,steps)
    rev = str(sheet.revision) if sheet else ''
    create_token = None
    if not note:
        scope = {'preparation': prep} if prep else {'worksheet': sheet}
        generation = ReflectionGeneration.objects.filter(**scope).values_list('generation', flat=True).first()
        create_token = f'{parent._meta.model_name}:{parent.pk}:{generation or 0}'
        conflict = post and (values.getlist('create_token') != [create_token] or notes.exists())
    else:
        conflict = post and values.get('revision') != str(note.revision)
    if post and action != 'delete':
        conflict = conflict or (bool(steps or values.get('sheet_revision')) and values.get('sheet_revision') != rev)
        if note and any(k not in values for k in form.fields):
            conflict = True
        if any(k.startswith('pic_') and k not in form.fields for k in values):
            conflict = True
    if post and not conflict:
        if action == 'delete':
            note.delete()
            return redirect(request.path)
        if form.is_valid():
            row = note or Reflection(preparation=prep, worksheet=None if prep else sheet, day=day,
                location=context.get('location',''), class_name=context.get('class_name',''))
            if note:
                row.revision += 1
            row.lesson = form.cleaned_data['lesson']
            row.picture_notes = {item['id']:dict(text=text,step=item,sheet=str(sheet.pk))
                for item in data['steps'] if (text := form.cleaned_data['pic_'+item['id']])}
            row.save()
            if not note:
                # Consume the form in the same transaction, independently of the deletable note.
                ReflectionGeneration.objects.update_or_create(**scope, defaults={'generation': uuid.uuid4()})
            return redirect(request.path)
    return render(request,'preparation/reflections.html',{
        'back':reverse('worksheet_edit',args=[sheet_id]) if sheet_id else reverse('member_preparation',args=[prep_id]),
        'topic':context.get('topic') or parent.title, 'sheet':sheet, 'steps':steps,'rev':rev,
        'create_token':create_token,
        'form':form,'note':note,'action':action,'conflict':conflict,
        'day':note.day if note else day, 'lesson_context':context,
    },status=409 if conflict else 200)
