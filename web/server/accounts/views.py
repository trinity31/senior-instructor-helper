from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.conf import settings
from django.http import FileResponse, HttpResponseNotAllowed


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

def landing(request):
    return render(request, "landing.html")

@login_required
def home(request):
    return render(request, "home.html")
