from urllib.parse import urlsplit, urlunsplit
from smtplib import SMTPException
from django.conf import settings
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from allauth.account.adapter import DefaultAccountAdapter

class MailUnavailable(Exception):
    """Intentionally contains no SMTP details, credentials or token URLs."""

class AccountAdapter(DefaultAccountAdapter):
    def trusted_url(self, url):
        parsed = urlsplit(url)
        return settings.SITE_URL + urlunsplit(("", "", parsed.path, parsed.query, parsed.fragment))

    def get_email_confirmation_url(self, request, emailconfirmation):
        return settings.SITE_URL + reverse("account_confirm_email", args=[emailconfirmation.key])

    def get_reset_password_from_key_url(self, key):
        return self.trusted_url(super().get_reset_password_from_key_url(key))

    def is_safe_url(self, url):
        return url_has_allowed_host_and_scheme(url, allowed_hosts={urlsplit(settings.SITE_URL).netloc}, require_https=settings.PRODUCTION)

    def send_mail(self, template_prefix, email, context):
        if not settings.AUTH_MAIL_READY:
            raise MailUnavailable()
        context = dict(context)
        for key, value in context.items():
            if key.endswith("_url") and isinstance(value, str):
                context[key] = self.trusted_url(value)
        try:
            super().send_mail(template_prefix, email, context)
        except (SMTPException, OSError):
            raise MailUnavailable() from None
