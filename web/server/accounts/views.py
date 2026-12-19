from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.conf import settings
from django.db.models import Exists, OuterRef, Q
from django.http import FileResponse, HttpResponseBadRequest, HttpResponseNotAllowed
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST


def auth_css(request):
    # One fixed public asset; never route arbitrary paths into the project.
    return FileResponse((settings.BASE_DIR / 'web/static/auth.css').open('rb'), content_type='text/css')


def preparation_js(request):
    if request.method not in ('GET', 'HEAD'):
        return HttpResponseNotAllowed(['GET', 'HEAD'])
    # Exact reviewed public asset; not a generic static/source file route.
    return FileResponse((settings.BASE_DIR / 'web/static/preparation.js').open('rb'), content_type='text/javascript')


def chat_css(request):
    if request.method not in ('GET', 'HEAD'):
        return HttpResponseNotAllowed(['GET', 'HEAD'])
    return FileResponse((settings.BASE_DIR / 'web/static/chat.css').open('rb'), content_type='text/css')

def design_tokens_css(request):
    if request.method not in ('GET', 'HEAD'):
        return HttpResponseNotAllowed(['GET', 'HEAD'])
    return FileResponse((settings.BASE_DIR / 'web/static/design-tokens.css').open('rb'), content_type='text/css')


def product_css(request):
    if request.method not in ('GET', 'HEAD'):
        return HttpResponseNotAllowed(['GET', 'HEAD'])
    return FileResponse((settings.BASE_DIR / 'web/static/product.css').open('rb'), content_type='text/css')

@require_POST
@login_required
def display_theme(request):
    theme = request.POST.get('theme')
    if theme not in ('light', 'dark', 'system'):
        return HttpResponseBadRequest('지원하지 않는 화면 테마입니다.')
    target = request.POST.get('next', '')
    if (not target.startswith('/') or target.startswith('//') or '\\' in target or
            not url_has_allowed_host_and_scheme(target, allowed_hosts=set(), require_https=request.is_secure())):
        target = None
    response = redirect(target or 'home')
    if theme == 'system':
        response.delete_cookie('gongbang_theme', path='/', samesite='Lax')
    else:
        response.set_cookie('gongbang_theme', theme, max_age=365 * 24 * 60 * 60,
                            path='/', secure=request.is_secure(), httponly=True, samesite='Lax')
    return response


def landing(request):
    return render(request, "landing.html")

@login_required
def home(request):
    from .models import Preparation, PreparationApproval, Worksheet
    lessons = list(Preparation.objects.filter(user=request.user, deleted_at=None, purged_at=None)
                   .annotate(has_approval=Exists(PreparationApproval.objects.filter(
                       preparation_id=OuterRef('pk'), owner=request.user)))
                   .order_by('-updated_at', '-pk')[:4])
    worksheets = Worksheet.objects.filter(owner=request.user).filter(
        Q(preparation__isnull=True) | Q(preparation__user=request.user,
          preparation__deleted_at__isnull=True, preparation__purged_at__isnull=True)
    ).order_by('-updated_at', '-pk')[:3]
    from datetime import datetime
    from .lesson_forms import KOREA
    for lesson in lessons:
        value=lesson.lecture_context.get('starts_at')
        if isinstance(value,str):
            try:
                start=datetime.fromisoformat(value)
                if start.tzinfo is not None:
                    lesson.home_date=start.astimezone(KOREA).strftime('%m.%d')
                    lesson.home_time=start.astimezone(KOREA).strftime('%H:%M')
            except ValueError:
                pass
    return render(request, 'home.html', {'recent_lessons':lessons, 'recent_worksheets':worksheets})
