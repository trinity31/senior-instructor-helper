"""Private synthetic deletion crash probe. Used only by the test runner.

Arguments are a disposable test DB, disposable archive root, synthetic owner and
preparation. Never a live DB or member identity. No credentials/provider imports.
"""
import os
from pathlib import Path
import sys
import django

def main():
    from django.conf import settings
    database, root, owner, prep = sys.argv[1:]
    # Test settings are initialized without loading customer config; replace only
    # the generated default DB before the first connection is opened.
    settings.DATABASES['default']['NAME'] = database
    settings.SENIOR_DATA_ROOT = Path(root)
    django.setup()
    from deploy import preparation_purge
    from web.server.accounts.deletion_service import delete_preparation
    from web.server.accounts.models import User
    original = preparation_purge._remove
    def crash(parent, name, budget, depth=0):
        original(parent,name,budget,depth)
        if depth == 0:
            os._exit(71)  # Intentional abrupt death after an actual scoped removal.
    preparation_purge._remove = crash
    delete_preparation(User.objects.get(pk=owner),prep)
    raise RuntimeError('Crash point was not reached')

if __name__ == '__main__': main()
