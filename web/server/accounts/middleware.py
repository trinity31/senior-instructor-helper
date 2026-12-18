from django.shortcuts import render
from django.utils.deprecation import MiddlewareMixin
from .adapter import MailUnavailable

class PrivacyHeadersMiddleware(MiddlewareMixin):
    def process_response(self, request, response):
        response['Cache-Control'] = 'no-store, private'
        response['Pragma'] = 'no-cache'
        response['X-Frame-Options'] = 'DENY'
        page = getattr(getattr(request, 'resolver_match', None), 'url_name', None)
        if request.path.startswith('/worksheets/shared/'):
            response['Referrer-Policy'] = 'no-referrer'
            response['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
        scripts = "'self'" if page in ('member_preparations', 'member_preparation_new', 'member_manual_edit', 'worksheet_shared', 'member_preparation', 'member_send', 'member_approve', 'worksheet_edit', 'worksheet_preview', 'worksheet_approved', 'worksheet_approve') else "'none'"
        response['Content-Security-Policy'] = (
            f"default-src 'self'; script-src {scripts}; connect-src 'self'; style-src 'self'; "
            "img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        )
        return response


class MailFailureMiddleware(MiddlewareMixin):
    def process_exception(self, request, exception):
        if isinstance(exception, MailUnavailable):
            return render(request, "account/mail_unavailable.html", status=503)
