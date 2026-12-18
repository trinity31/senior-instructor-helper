"""Additive rollout boundary: never silently convert existing conversations."""
import uuid
from django.db import IntegrityError, transaction
from django.test import TestCase
from .models import User, Preparation


class NativeSessionMetadataTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('native-metadata@example.test', 'synthetic-metadata-password')

    def test_existing_creation_path_defaults_to_legacy(self):
        row = Preparation.objects.create(user=self.user, title='기존 방식 대화')
        row.refresh_from_db()
        self.assertEqual(row.history_backend, 'legacy')
        self.assertIsNone(row.hermes_session_id)

    def test_native_mapping_is_explicit_and_server_assigned(self):
        session = uuid.uuid4()
        row = Preparation.objects.create(user=self.user, history_backend='hermes', hermes_session_id=session)
        row.refresh_from_db()
        self.assertEqual(row.history_backend, 'hermes')
        self.assertEqual(row.hermes_session_id, session)

    def test_native_mapping_cannot_be_shared_by_two_conversations(self):
        session = uuid.uuid4()
        Preparation.objects.create(user=self.user, history_backend='hermes', hermes_session_id=session)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Preparation.objects.create(user=self.user, history_backend='hermes', hermes_session_id=session)

    def test_backend_and_session_binding_cannot_be_incomplete(self):
        for backend, session in [('hermes', None), ('legacy', uuid.uuid4()), ('invalid', None)]:
            with self.subTest(backend=backend), self.assertRaises(IntegrityError), transaction.atomic():
                Preparation.objects.create(user=self.user, history_backend=backend, hermes_session_id=session)
