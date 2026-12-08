# Public HTTPS deployment

## Entry

https://seniors.trinityai.cloud — no SSH forwarding required.

DNS currently resolves to 179.197.249.192. Caddy terminates managed HTTPS and
proxies only this exact hostname to 127.0.0.1:8784. The backend is not bound to
an external interface. Existing shared proxy routes were preserved byte-for-byte
under canonical JSON hashing; their previous HTTP statuses were rechecked.

## Owned services

- senior-instructor-auth.service: Django ASGI via project .venv / Uvicorn.
- senior-instructor-route.service: idempotent single-route reconciler.
- senior-instructor-route.timer: restores the owned route within approximately
  30 seconds after a shared Caddy configuration restart/reload. No shared proxy
  restart was performed for this deployment.

User units are under /home/hermes/.config/systemd/user/; user linger is enabled.
The root-owned Caddyfile was not replaced. The reconciler uses Caddy's local
admin API, the unique ID senior-instructor-public-v1, ETag / If-Match, exact
readback, and an unrelated-route hash comparison. It does not save or print
shared proxy credentials. The app and timer are enabled; the oneshot route
service normally shows inactive/dead with Result=success after completion.

## Backend settings

Private configuration: /home/hermes/projects/senior-instructor/.env (mode 0600).
Nonsecret deployed values:

```
SENIOR_ENV=production
SENIOR_SITE_URL=https://seniors.trinityai.cloud
SENIOR_ALLOWED_HOSTS=seniors.trinityai.cloud
SENIOR_EMAIL_VERIFICATION=none
```

The shared HTTPS proxy overwrites X-Forwarded-Proto=https on the owned route.
Django trusts that header only because the backend remains loopback-only.
Production uses Secure, HttpOnly, host-only cookies and the approved HTTPS
CSRF origin. HTTP redirects to HTTPS; the old HTTP SSH preview is no longer
an independent working authentication origin.

The user explicitly approved signup/login without confirmation mail. Signup
now creates the real UUID account and logs it in immediately; subsequent
password login/logout work without SMTP. EmailAddress.verified remains false:
a login is not evidence of email ownership. Password hashing, uniqueness,
CSRF, secure cookies, and login rate limits remain enabled.

Password reset remains blocked until RESEND_API_KEY and SENIOR_FROM_EMAIL
are configured in the private file and the owned auth service is restarted.
Changing the verification mode back to mandatory is a separate operator
choice; existing unverified accounts would then need email confirmation.
Do not put credentials in chat, client variables or source control.
No actual mail delivery was attempted.

```
systemctl --user restart senior-instructor-auth.service
systemctl --user status senior-instructor-auth.service
systemctl --user status senior-instructor-route.timer
```

## Verified

- Trusted Let's Encrypt certificate for the exact domain; HTTPS login HTTP 200.
- HTTP -> HTTPS 308; no forwarded-scheme redirect loop.
- Real public Chromium: landing/login/signup/reset screens, desktop/mobile,
  stylesheet equality, secure CSRF cookie, empty same-origin form accepted for
  validation, foreign-origin form denied, and no page errors.
- Private .env, DB, admin and unimplemented agent paths return 404.
- All 27 auth/bootstrap/proxy/password-only/browser tests passed with disposable data.
- All 47 pre-existing offline skill/storage tests passed.
- Real public password-only journey: signup -> automatic login -> logout ->
  private-page denial -> wrong-password rejection -> correct-password login.
  Verified the same account UUID, stored password hash, host-only secure session
  cookie, unverified email status, and mobile layout with a long fixture email.
- The exact synthetic public account and its observed sessions were removed;
  no real email was sent. Evidence: evidence/password-only-public/report.json.
  Rerun only when synthetic production fixture creation/cleanup is authorized:
  deploy/verify_password_signup.py, using the established Playwright QA environment.
- Browser LiveServer fixtures use an empty scratch media root and a dedicated
  media prefix, never the project directory. Public private-path denial was
  separately rechecked on the real ASGI service.

Public evidence: evidence/public-https/report.json and login screenshots.
Browser verification: deploy/verify_public.py (requires the established
Playwright QA library/font environment); route logic:
deploy/reconcile_public_route.py. The subsequent member-BYOK native agent chat
milestone is now deployed; see AGENT-WEB.md for its exact scope and evidence.
Structured lecture storage-tool integration, PDF and permanent approval remain deferred.

