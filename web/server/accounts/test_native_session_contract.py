"""New-native / legacy coexistence and crash/publication contract, synthetic only."""
from contextlib import contextmanager
from threading import Lock
from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import uuid
from unittest.mock import patch
from django.test import TransactionTestCase, override_settings
from .models import User, Preparation, PreparationTurn, PreparationApproval
from .credentials import save_key, delete_key
from .preparation_service import run_turn, PreparationError
from . import native_sessions


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class MemoryHistory:
    def __init__(self):
        self.pairs = []
        self.fail_read = False
        self.lose_commit_reply = False
        self.lock = Lock()

    @contextmanager
    def execution_lock(self, *args):
        if not self.lock.acquire(blocking=False):
            raise OSError('synthetic execution busy')
        try:
            yield
        finally:
            self.lock.release()

    def active(self, *args):
        return self.lock.locked()

    def read(self, *args):
        if self.fail_read:
            raise OSError('synthetic unavailable')
        return {'pairs': deepcopy(self.pairs), 'history': [message for pair in self.pairs for message in [
            {'role':'user','content':pair['user_text']}, {'role':'assistant','content':pair['assistant_text']}]]}

    def commit(self, root, owner, prep, session, *, turn_id, input_hash, key_revision, user_text, assistant_text):
        existing = next((x for x in self.pairs if x['turn_id']==str(turn_id)), None)
        if existing:
            return deepcopy(existing)
        pair = {'turn_id':str(turn_id), 'input_hash':input_hash, 'key_revision':str(key_revision),
            'user_message_id':len(self.pairs)*2+1, 'assistant_message_id':len(self.pairs)*2+2,
            'response_hash':digest(assistant_text), 'user_text':user_text, 'assistant_text':assistant_text}
        self.pairs.append(pair)
        if self.lose_commit_reply:
            self.lose_commit_reply = False
            raise OSError('synthetic lost commit response')
        return deepcopy(pair)


@override_settings(ACCOUNT_EMAIL_VERIFICATION='none', AUTH_MAIL_READY=False)
class NativeConversationContractTests(TransactionTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='native-app-')
        root = Path(self.tmp.name)
        master = root/'master';master.write_bytes(b'K'*32);master.chmod(0o600)
        self.settings_override = override_settings(SENIOR_DATA_ROOT=root/'data', SENIOR_MASTER_KEY_PATH=master)
        self.settings_override.enable()
        self.addCleanup(self.tmp.cleanup);self.addCleanup(self.settings_override.disable)
        self.user = User.objects.create_user('native-app@example.test','synthetic-native-password')
        save_key(self.user, 'sk-'+'native-fixture-no-real-provider'*2)
        self.prep = Preparation.objects.create(user=self.user, history_backend='hermes', hermes_session_id=uuid.uuid4())
        self.bridge = MemoryHistory()
        self.history_patch = patch.object(native_sessions, '_history', return_value=self.bridge)
        self.history_patch.start();self.addCleanup(self.history_patch.stop)
        self.client.force_login(self.user)

    def send(self, text='첫 요청', request=None, answer='첫 답변'):
        with patch('deploy.native_runner.generate', return_value={'text':answer}) as generate:
            turn = run_turn(self.user, self.prep, text, request or uuid.uuid4())
        return turn, generate

    def test_storage_bridge_receives_only_canonical_uuid_strings(self):
        original_read,original_commit=self.bridge.read,self.bridge.commit
        def read(root,owner,prep,session):
            for value in [owner,prep,session]:self.assertIsInstance(value,str)
            return original_read(root,owner,prep,session)
        def commit(root,owner,prep,session,**values):
            for value in [owner,prep,session,values['turn_id'],values['key_revision']]:
                self.assertIsInstance(value,str)
            return original_commit(root,owner,prep,session,**values)
        self.bridge.read=read;self.bridge.commit=commit
        turn,_=self.send()
        self.assertEqual(PreparationTurn.objects.get(pk=turn.pk).status,'succeeded')

    def test_success_has_one_native_body_authority_and_no_turn_json_archive(self):
        with patch('web.server.accounts.preparation_service.archive_turn') as archive:
            turn, generate = self.send()
        row = PreparationTurn.objects.get(pk=turn.pk)
        self.assertEqual(row.status,'succeeded')
        self.assertEqual(row.native_phase,'committed')
        self.assertEqual((row.user_text,row.assistant_text),('',''))
        self.assertEqual(row.response_hash,digest('첫 답변'))
        self.assertEqual((row.native_user_message_id,row.native_assistant_message_id),(1,2))
        self.assertEqual(len(self.bridge.pairs),1)
        self.assertEqual(generate.call_count,1);archive.assert_not_called()

    def test_display_projection_cannot_be_saved_as_a_second_transcript(self):
        from django.core.exceptions import ValidationError
        turn,_=self.send()
        self.assertEqual(turn.assistant_text,'첫 답변')
        with self.assertRaises(ValidationError):turn.save()
        row=PreparationTurn.objects.get(pk=turn.pk)
        self.assertEqual((row.user_text,row.assistant_text),('',''))

    def test_next_turn_uses_native_history_not_empty_app_fields(self):
        self.send()
        turn, generate = self.send('다음 요청', answer='다음 답변')
        self.assertEqual(generate.call_args.args[1],[{'role':'user','content':'첫 요청'},
            {'role':'assistant','content':'첫 답변'},{'role':'user','content':'다음 요청'}])
        self.assertEqual(len(self.bridge.pairs),2)
        self.assertEqual(PreparationTurn.objects.get(pk=turn.pk).assistant_text,'')

    def test_legacy_conversation_remains_writable_and_app_backed(self):
        legacy = Preparation.objects.create(user=self.user)
        with patch('deploy.native_runner.generate',return_value={'text':'기존 방식 답변'}):
            turn=run_turn(self.user,legacy,'기존 방식 요청',uuid.uuid4())
        self.assertEqual(turn.status,'succeeded')
        self.assertEqual(PreparationTurn.objects.get(pk=turn.pk).assistant_text,'기존 방식 답변')
        self.assertEqual(self.bridge.pairs,[])

    def test_key_delete_during_inference_prevents_canonical_commit(self):
        def generate(*args,**kwargs):
            delete_key(self.user)
            return {'text':'삭제한 키의 응답'}
        with patch('deploy.native_runner.generate',side_effect=generate):
            turn=run_turn(self.user,self.prep,'요청',uuid.uuid4())
        self.assertEqual(PreparationTurn.objects.get(pk=turn.pk).status,'failed')
        self.assertEqual(self.bridge.pairs,[])

    def test_successful_same_request_replays_even_after_key_deleted(self):
        request=uuid.uuid4();turn,_=self.send(request=request)
        delete_key(self.user)
        repeated,generate=self.send(request=request)
        self.assertEqual(repeated.pk,turn.pk);self.assertEqual(repeated.status,'succeeded')
        generate.assert_not_called();self.assertEqual(len(self.bridge.pairs),1)

    def test_different_text_cannot_reuse_request_id(self):
        request=uuid.uuid4();self.send(request=request)
        with patch('deploy.native_runner.generate') as generate, self.assertRaises(PreparationError):
            run_turn(self.user,self.prep,'다른 요청',request)
        generate.assert_not_called()

    def test_lost_native_commit_reply_reconciles_without_new_inference(self):
        self.bridge.lose_commit_reply=True
        request=uuid.uuid4();turn,generate=self.send(request=request)
        self.assertEqual(generate.call_count,1)
        self.assertEqual(PreparationTurn.objects.get(pk=turn.pk).status,'succeeded')
        delete_key(self.user)
        repeated,again=self.send(request=request)
        self.assertEqual(repeated.pk,turn.pk);again.assert_not_called()
        self.assertEqual(len(self.bridge.pairs),1)

    def test_dispatched_unknown_outcome_never_rebills_on_replay(self):
        from deploy.native_runner import AgentUnavailable
        request=uuid.uuid4()
        with patch('deploy.native_runner.generate',side_effect=AgentUnavailable('합성 연결 중단')) as generate:
            turn=run_turn(self.user,self.prep,'결과 불명 요청',request)
            run_turn(self.user,self.prep,'결과 불명 요청',request)
        self.assertEqual(generate.call_count,1)
        row=PreparationTurn.objects.get(pk=turn.pk)
        self.assertEqual(row.status,'failed');self.assertEqual(row.native_phase,'uncertain')
        self.assertEqual(row.user_text,'결과 불명 요청')

    def test_read_only_poll_projects_receipt_without_repairing_ledger(self):
        turn,_=self.send()
        PreparationTurn.objects.filter(pk=turn.pk).update(status='running',native_phase='dispatched',
            native_user_message_id=None,native_assistant_message_id=None,response_hash='',user_text='첫 요청')
        before=list(PreparationTurn.objects.values())
        with patch('deploy.native_runner.generate') as generate:
            response=self.client.get(f'/prepare/{self.prep.pk}/status/')
        self.assertEqual(response.status_code,200);self.assertFalse(response.json()['running'])
        self.assertIn('첫 답변',response.json()['html']);generate.assert_not_called()
        self.assertEqual(list(PreparationTurn.objects.values()),before)

    def test_native_approval_preserves_app_source_identity_and_snapshot(self):
        from .approval_service import approval_token, approve_latest
        turn,_=self.send()
        raw=PreparationTurn.objects.get(pk=turn.pk)
        token=approval_token(self.prep,raw)
        with patch('deploy.native_runner.generate') as generate:
            approval=approve_latest(self.user,self.prep.pk,token)
        self.assertEqual(approval.source_turn_id,turn.pk)
        self.assertEqual(approval.snapshot['content'],'첫 답변')
        self.assertEqual(approval.snapshot['user_request'],'첫 요청')
        generate.assert_not_called()
        self.bridge.fail_read=True
        response=self.client.get(f'/prepare/{self.prep.pk}/approved/{approval.pk}/')
        self.assertEqual(response.status_code,200);self.assertContains(response,'첫 답변')
        self.assertEqual(PreparationApproval.objects.count(),1)

    def test_missing_committed_native_history_cannot_reset_context_and_bill_again(self):
        self.send();self.bridge.pairs=[]
        with patch('deploy.native_runner.generate',return_value={'text':'잘못된 새 답변'}) as generate:
            with self.assertRaises(PreparationError):
                run_turn(self.user,self.prep,'이력 소실 후 요청',uuid.uuid4())
        generate.assert_not_called()
        self.assertEqual(PreparationTurn.objects.filter(preparation=self.prep).count(),1)

    def test_unmapped_native_receipt_is_not_used_as_conversation_context(self):
        self.send();self.bridge.pairs[0]['turn_id']=str(uuid.uuid4())
        with patch('deploy.native_runner.generate',return_value={'text':'잘못된 새 답변'}) as generate:
            with self.assertRaises(PreparationError):
                run_turn(self.user,self.prep,'매핑 불일치 요청',uuid.uuid4())
        generate.assert_not_called()

    def test_storage_error_never_becomes_empty_success_or_dispatch(self):
        self.send();self.bridge.fail_read=True
        with patch('deploy.native_runner.generate') as generate:
            response=self.client.get(f'/prepare/{self.prep.pk}/')
        self.assertEqual(response.status_code,200)
        self.assertFalse(response.context['can_approve'] if 'can_approve' in response.context else response.context['approvable_turn_id'])
        self.assertContains(response,'대화 기록')
        generate.assert_not_called()

    def test_orphaned_dispatched_poll_shows_uncertainty_without_writing_or_rebilling(self):
        turn,_=self.send()
        self.bridge.pairs=[]
        PreparationTurn.objects.filter(pk=turn.pk).update(status='running',native_phase='dispatched',
            native_user_message_id=None,native_assistant_message_id=None,response_hash='',user_text='첫 요청')
        before=list(PreparationTurn.objects.values())
        with patch('deploy.native_runner.generate') as generate:
            response=self.client.get(f'/prepare/{self.prep.pk}/status/')
        self.assertEqual(response.status_code,200)
        self.assertFalse(response.json()['running'])
        self.assertIn('자동 재실행하지 않았습니다',response.json()['html'])
        self.assertEqual(list(PreparationTurn.objects.values()),before)
        generate.assert_not_called()

    def test_key_mutation_between_revision_check_and_commit_waits_for_publication(self):
        from threading import Thread, Event
        from django.db import connections
        attempted,done=Event(),Event();errors=[];threads=[]
        original=self.bridge.commit
        def mutate():
            try:
                attempted.set();delete_key(self.user)
            except Exception as exc:errors.append(type(exc).__name__)
            finally:connections.close_all();done.set()
        def commit(*args,**kwargs):
            worker=Thread(target=mutate);threads.append(worker);worker.start()
            self.assertTrue(attempted.wait(2))
            self.assertFalse(done.wait(.1),'Key mutation passed the publication barrier')
            return original(*args,**kwargs)
        self.bridge.commit=commit
        try:
            turn,_=self.send()
        finally:
            for worker in threads:worker.join(timeout=5)
        self.assertTrue(done.is_set());self.assertEqual(errors,[])
        self.assertEqual(PreparationTurn.objects.get(pk=turn.pk).status,'succeeded')
        self.assertEqual(len(self.bridge.pairs),1)
        from .models import MemberAPIKey
        self.assertFalse(MemberAPIKey.objects.filter(user=self.user).exists())

    def test_concurrent_same_request_cannot_dispatch_twice(self):
        from threading import Thread, Event
        from django.db import connections
        started,release=Event(),Event();results=[];errors=[];request=uuid.uuid4()
        def generate(*args,**kwargs):
            started.set()
            if not release.wait(5):raise RuntimeError('synthetic gate timeout')
            return {'text':'동시 요청 답변'}
        def first():
            try:results.append(run_turn(self.user,self.prep,'동시 요청',request))
            except Exception as exc:errors.append(type(exc).__name__)
            finally:connections.close_all()
        with patch('deploy.native_runner.generate',side_effect=generate) as provider:
            worker=Thread(target=first);worker.start()
            try:
                self.assertTrue(started.wait(3))
                repeated=run_turn(self.user,self.prep,'동시 요청',request)
                self.assertEqual(repeated.status,'running')
                self.assertEqual(provider.call_count,1)
            finally:release.set();worker.join(timeout=8)
        self.assertFalse(worker.is_alive());self.assertEqual(errors,[])
        self.assertEqual(results[0].pk,repeated.pk)
        self.assertEqual(len(self.bridge.pairs),1)

    def test_creation_selects_backend_only_once_and_ignores_client_selectors(self):
        request=uuid.uuid4()
        payload={'request_id':str(request),'lesson_date':'2026-12-16','start_time':'20:00',
            'duration_minutes':'60','topic':'새 방식 강의','history_backend':'legacy','hermes_session_id':str(uuid.uuid4())}
        with patch('web.server.accounts.preparation_service.run_turn'):
            with override_settings(SENIOR_NATIVE_SESSIONS=True):
                response=self.client.post('/prepare/new/',payload)
            self.assertEqual(response.status_code,302)
            row=Preparation.objects.get(user=self.user,creation_request_id=request)
            self.assertEqual(row.history_backend,'hermes');session=row.hermes_session_id
            self.assertNotEqual(str(session),payload['hermes_session_id'])
            with override_settings(SENIOR_NATIVE_SESSIONS=False):
                self.assertEqual(self.client.post('/prepare/new/',payload).status_code,302)
            row.refresh_from_db();self.assertEqual(row.hermes_session_id,session)
            legacy_request=uuid.uuid4();payload['request_id']=str(legacy_request)
            payload['history_backend']='hermes'
            with override_settings(SENIOR_NATIVE_SESSIONS=False):
                self.assertEqual(self.client.post('/prepare/new/',payload).status_code,302)
            old=Preparation.objects.get(creation_request_id=legacy_request)
            self.assertEqual(old.history_backend,'legacy');self.assertIsNone(old.hermes_session_id)
            with override_settings(SENIOR_NATIVE_SESSIONS=True):
                self.assertEqual(self.client.post('/prepare/new/',payload).status_code,302)
            old.refresh_from_db();self.assertEqual(old.history_backend,'legacy')

    def test_foreign_owner_cannot_read_poll_or_send(self):
        other=User.objects.create_user('native-other@example.test','synthetic-other-password')
        self.client.force_login(other)
        for url in [f'/prepare/{self.prep.pk}/',f'/prepare/{self.prep.pk}/status/']:
            self.assertEqual(self.client.get(url).status_code,404)
        with patch('deploy.native_runner.generate') as generate:
            response=self.client.post(f'/prepare/{self.prep.pk}/send/',{'message':'외부 요청','request_id':uuid.uuid4()})
        self.assertEqual(response.status_code,404);generate.assert_not_called()
