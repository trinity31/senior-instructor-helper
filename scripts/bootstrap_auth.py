"""Initialize the SSH-only auth preview without printing credentials.

Does not create users, send mail, or change proxy/Hermes settings.
"""
from pathlib import Path
import os
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    if ROOT != Path.cwd():
        raise SystemExit("Run from the project root")
    env = ROOT / ".env"
    if not env.exists():
        settings = (
            "SENIOR_ENV=local\n"
            f"SENIOR_SECRET_KEY={secrets.token_urlsafe(64)}\n"
            "SENIOR_SITE_URL=http://127.0.0.1:8784\n"
            "SENIOR_ALLOWED_HOSTS=127.0.0.1,localhost\n"
            "RESEND_API_KEY=\n"
            "SENIOR_FROM_EMAIL=\n"
        )
        fd = os.open(env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(settings)
        print("Private .env created (credential values not printed)")
    else:
        print("Existing .env preserved")
    (ROOT / "data/db").mkdir(mode=0o700, parents=True, exist_ok=True)
    manage = [sys.executable, "-B", str(ROOT / "web/manage.py")]
    subprocess.run([*manage, "check"], check=True)
    subprocess.run([*manage, "migrate", "--noinput"], check=True)
    subprocess.run([*manage, "createcachetable"], check=True)
    print("Auth schema/cache initialized; no member accounts created")


if __name__ == "__main__":
    main()
