from django import forms
from django.conf import settings
from allauth.account.forms import SignupForm as AllauthSignupForm, ResetPasswordForm as AllauthResetPasswordForm

MAIL_NOTICE = "메일 발송을 사용할 수 없습니다. 잠시 후 다시 시도해 주세요."

class MailReadyMixin:
    mail_required = True

    def clean(self):
        cleaned = super().clean()
        if self.mail_required and not settings.AUTH_MAIL_READY:
            raise forms.ValidationError(MAIL_NOTICE)
        return cleaned

class SignupForm(MailReadyMixin, AllauthSignupForm):
    @property
    def mail_required(self):
        return settings.ACCOUNT_EMAIL_VERIFICATION != "none"

class ResetPasswordForm(MailReadyMixin, AllauthResetPasswordForm):
    pass
