from django.conf import settings

def auth_status(request):
    return {"auth_mail_ready": settings.AUTH_MAIL_READY,
            "email_verification_required": settings.ACCOUNT_EMAIL_VERIFICATION != "none"}
