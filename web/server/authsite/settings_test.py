import os
import atexit
import tempfile
from pathlib import Path
os.environ["SENIOR_SECRET_KEY"] = "synthetic-test-secret-not-used-by-the-service"
os.environ["SENIOR_ENV"] = "local"
os.environ["SENIOR_SITE_URL"] = "http://127.0.0.1:8784"
os.environ["SENIOR_EMAIL_VERIFICATION"] = "mandatory"
from .settings import *
TEST_DIR = tempfile.TemporaryDirectory(prefix="senior-auth-", dir=tempfile.gettempdir())
atexit.register(TEST_DIR.cleanup)
# LiveServerTestCase wraps WSGI in a media file server. Never let its default
# empty media URL/root expose the project working directory in browser tests.
MEDIA_URL = "/__fixture_media__/"
MEDIA_ROOT = str(Path(TEST_DIR.name) / "media")
Path(MEDIA_ROOT).mkdir()
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "ATOMIC_REQUESTS": True, "NAME": str(Path(TEST_DIR.name) / "unused.sqlite3"), "TEST": {"NAME": str(Path(TEST_DIR.name) / "test.sqlite3")}}}
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
DEFAULT_FROM_EMAIL = "auth@example.test"
AUTH_MAIL_READY = True
SENIOR_NATIVE_SESSIONS = False  # Native rollout is explicit in the dedicated tests.

# Candidate UI uses disposable templates/assets, never the live service files.
if os.environ.get('SENIOR_UI_CANDIDATE'):
    import copy
    BASE_DIR = Path(os.environ['SENIOR_UI_CANDIDATE']).resolve()
    TEMPLATES = copy.deepcopy(TEMPLATES)
    TEMPLATES[0]['DIRS'] = [BASE_DIR / 'web/templates']
