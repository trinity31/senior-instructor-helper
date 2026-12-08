"""Screenshot worksheet contracts. Synthetic test images, never real app captures."""
import io, json, tempfile
from pathlib import Path
from django.test import TransactionTestCase, override_settings, Client
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from .models import User


def test_png():
    out=io.BytesIO(); Image.new('RGB',(400,800),'#d5e4ed').save(out,format='PNG'); return out.getvalue()


class WorksheetTests(TransactionTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=tempfile.gettempdir()); self.addCleanup(self.tmp.cleanup)
        self.policy=override_settings(SENIOR_DATA_ROOT=Path(self.tmp.name)); self.policy.enable(); self.addCleanup(self.policy.disable)
        self.user=User.objects.create_user('worksheet-owner@example.test','synthetic-password')
        self.other=User.objects.create_user('worksheet-other@example.test','synthetic-password')
        self.client.force_login(self.user)

    def create(self):
        response=self.client.post('/worksheets/',{'title':'유튜브 앱 열기'})
        self.assertEqual(response.status_code,302)
        return response['Location'].removesuffix('edit/')

    def test_thirty_uploads_are_allowed_but_thirty_first_leaves_draft_unchanged(self):
        from .models import Worksheet
        base=self.create()
        for revision in range(1,31):
            response=self.upload(base,revision)
            self.assertEqual(response.status_code,200,f'Upload {revision} was rejected')
        data=response.json();self.assertEqual(len(data['steps']),30)
        rejected=self.upload(base,data['revision'])
        self.assertEqual(rejected.status_code,400)
        self.assertIn('30단계',rejected.json()['error'])
        sheet=Worksheet.objects.get(owner=self.user)
        self.assertEqual(sheet.revision,data['revision']);self.assertEqual(len(sheet.steps),30)

    def test_thirty_steps_can_be_saved_previewed_and_approved(self):
        from .models import Worksheet,WorksheetApproval
        base=self.create()
        for revision in range(1,31):
            response=self.upload(base,revision);self.assertEqual(response.status_code,200)
        data=response.json()
        for n,step in enumerate(data['steps'],1):step.update(heading=f'{n}번째 동작',caption='한 번 누르세요.')
        payload={'title':'30단계 실습지','revision':data['revision'],'steps':data['steps']}
        saved=self.client.post(base+'save/',data=json.dumps(payload),content_type='application/json')
        self.assertEqual(saved.status_code,200)
        self.assertEqual(len(saved.json()['steps']),30)
        preview=self.client.get(base+'preview/');self.assertContains(preview,'30번째 동작')
        approved=self.client.post(base+'approve/',{'approval_token':preview.context['approval_token']})
        self.assertEqual(approved.status_code,302)
        final=WorksheetApproval.objects.get();self.assertEqual(len(final.snapshot['steps']),30);self.assertTrue(final.archived)
        payload.update(revision=saved.json()['revision'],steps=[*data['steps'],data['steps'][0]])
        self.assertEqual(self.client.post(base+'save/',data=json.dumps(payload),content_type='application/json').status_code,400)
        sheet=Worksheet.objects.get(owner=self.user);self.assertEqual(sheet.revision,saved.json()['revision']);self.assertEqual(len(sheet.steps),30)
        self.assertContains(self.client.get(approved['Location']),'30번째 동작')
        editor=self.client.get(base+'edit/');self.assertContains(editor,'최대 30단계');self.assertNotContains(editor,'최대 20단계')

    def test_thirty_full_length_korean_steps_fit_request_body_limit(self):
        base=self.create()
        for revision in range(1,31):
            response=self.upload(base,revision);self.assertEqual(response.status_code,200)
        data=response.json()
        for step in data['steps']:
            step.update(heading='누'*120,caption='가'*300,marker={'x':.25,'y':.4,'r':.06})
        payload={'title':'제'*80,'revision':data['revision'],'steps':data['steps']}
        # Exercise escaped Unicode as well as the browser's smaller UTF-8 JSON form.
        response=self.client.post(base+'save/',data=json.dumps(payload),content_type='application/json')
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(response.json()['steps']),30)
        self.assertEqual(response.json()['steps'][-1]['caption'],'가'*300)

    def test_action_and_optional_supporting_text_are_separate_and_frozen(self):
        from .models import WorksheetApproval
        base=self.create();data=self.upload(base).json();step=data['steps'][0]
        step.update(heading='유튜브 앱을 한 번 누르세요.',caption='빨간 바탕에 흰 삼각형이 있는 아이콘입니다.')
        payload={'revision':data['revision'],'title':'한 동작 실습지','steps':[step]}
        self.assertEqual(self.client.post(base+'save/',data=json.dumps(payload),content_type='application/json').status_code,200)
        editor=self.client.get(base+'edit/')
        self.assertContains(editor,'큰 글씨 행동');self.assertContains(editor,'부연 설명 · 작은 글씨 · 선택')
        preview=self.client.get(base+'preview/')
        self.assertContains(preview,'supporting-caption')
        approved=self.client.post(base+'approve/',{'approval_token':preview.context['approval_token']})
        self.assertEqual(approved.status_code,302)
        final=WorksheetApproval.objects.get();before=final.content_hash
        self.assertEqual(final.snapshot['steps'][0]['heading'],step['heading'])
        self.assertEqual(final.snapshot['steps'][0]['caption'],step['caption'])
        step['caption']='';payload.update(revision=3)
        self.assertEqual(self.client.post(base+'save/',data=json.dumps(payload),content_type='application/json').status_code,200)
        preview=self.client.get(base+'preview/')
        self.assertTrue(preview.context['approval_token'],'An action alone should be approvable')
        self.assertNotContains(preview,'설명을 입력해 주세요')
        self.assertNotContains(preview,'class="large-caption supporting-caption"')
        final.refresh_from_db();self.assertEqual(final.content_hash,before)
        self.assertContains(self.client.get(approved['Location']),'빨간 바탕에 흰 삼각형이 있는 아이콘입니다.')

    def test_create_upload_edit_preview_approve_and_keep_images_frozen(self):
        base=self.create()
        image=test_png()
        response=self.client.post(base+'upload/',{'revision':'1','image':SimpleUploadedFile('test.png',image,content_type='image/png')})
        self.assertEqual(response.status_code,200)
        data=response.json(); step=data['steps'][0]
        step.update(heading='유튜브 앱을 찾아보세요',caption='앱을 한 번 누르세요.',marker={'x':.25,'y':.4,'r':.06})
        saved=self.client.post(base+'save/',data=json.dumps({'revision':data['revision'],'title':'유튜브 앱 열기','steps':[step]}),content_type='application/json')
        self.assertEqual(saved.status_code,200)
        preview=self.client.get(base+'preview/')
        self.assertContains(preview,'앱을 한 번 누르세요.')
        self.assertContains(preview,'<circle')
        self.assertEqual(self.client.get(step['image_url']).status_code,200)
        token=preview.context['approval_token']
        approved=self.client.post(base+'approve/',{'approval_token':token})
        self.assertEqual(approved.status_code,302)
        self.assertContains(self.client.get(approved['Location']),'확정본 v1')
        from .models import Worksheet, WorksheetApproval
        row=WorksheetApproval.objects.get(worksheet__owner=self.user)
        self.assertTrue(row.archived)
        self.assertEqual(row.snapshot['steps'][0]['marker'],{'x':.25,'y':.4,'r':.06})
        snap=json.dumps(row.snapshot,sort_keys=True)
        step['caption']='나중에 바꾼 설명'
        self.assertEqual(self.client.post(base+'save/',data=json.dumps({'revision':saved.json()['revision'],'title':'새 초안','steps':[step]}),content_type='application/json').status_code,200)
        row.refresh_from_db(); self.assertEqual(json.dumps(row.snapshot,sort_keys=True),snap)
        self.assertNotContains(self.client.get(approved['Location']),'나중에 바꾼 설명')

    def upload(self,base,revision=1):
        return self.client.post(base+'upload/',{'revision':str(revision),'image':SimpleUploadedFile('test.png',test_png())})

    def test_ownership_login_csrf_and_private_images(self):
        base=self.create(); data=self.upload(base).json(); url=data['steps'][0]['image_url']
        self.client.force_login(self.other)
        for path in [base+'edit/',base+'preview/',url]: self.assertEqual(self.client.get(path).status_code,404)
        self.assertEqual(self.client.post(base+'save/',data='{}',content_type='application/json').status_code,404)
        self.assertEqual(self.upload(base).status_code,404)
        self.client.logout(); self.assertEqual(self.client.get(url).status_code,302)
        checked=Client(enforce_csrf_checks=True);checked.force_login(self.user)
        self.assertEqual(checked.post(base+'save/',data='{}',content_type='application/json').status_code,403)

    def test_invalid_images_and_limits_leave_no_assets(self):
        from .models import WorksheetImage
        base=self.create()
        for raw in [b'<svg onload="alert(1)"></svg>',b'not an image']:
            r=self.client.post(base+'upload/',{'revision':'1','image':SimpleUploadedFile('bad.png',raw)})
            self.assertEqual(r.status_code,400)
        large=b'x'*(8*1024*1024+1)
        self.assertEqual(self.client.post(base+'upload/',{'revision':'1','image':SimpleUploadedFile('large.png',large)}).status_code,413)
        self.assertFalse(WorksheetImage.objects.exists())
        from unittest.mock import patch
        with patch('web.server.accounts.worksheet_service.MAX_ACCOUNT',1):
            self.assertEqual(self.upload(base).status_code,413)
        self.assertFalse(WorksheetImage.objects.exists())

    def test_marker_validation_and_stale_updates_fail_closed(self):
        base=self.create();data=self.upload(base).json();step=data['steps'][0]
        for value in [{'x':-1,'y':.2,'r':.06},{'x':.5,'y':.5,'r':3},{'x':float('nan'),'y':.2,'r':.06}, {'x':True,'y':.2,'r':.06}]:
            step['marker']=value
            self.assertEqual(self.client.post(base+'save/',data=json.dumps({'revision':2,'title':'제목','steps':[step]}),content_type='application/json').status_code,400)
        step.update(marker=None,heading='앱 열기',caption='한 번 누르세요.')
        payload={'revision':2,'title':'제목','steps':[step]}
        self.assertEqual(self.client.post(base+'save/',data=json.dumps(payload),content_type='application/json').status_code,200)
        token=self.client.get(base+'preview/').context['approval_token']
        self.assertEqual(self.client.post(base+'save/',data=json.dumps(payload),content_type='application/json').status_code,409)
        payload['revision']=3;self.client.post(base+'save/',data=json.dumps(payload),content_type='application/json')
        self.assertEqual(self.client.post(base+'approve/',{'approval_token':token}).status_code,409)

    def test_originals_immutable_and_display_reencoded_without_metadata(self):
        from .models import WorksheetImage
        from django.core.exceptions import ValidationError
        base=self.create();out=io.BytesIO();source=Image.new('RGB',(100,200),'white')
        exif=source.getexif();exif[270]='synthetic-private-metadata';source.save(out,format='JPEG',exif=exif)
        raw=out.getvalue()
        response=self.client.post(base+'upload/',{'revision':'1','image':SimpleUploadedFile('photo.jpg',raw)})
        picture=WorksheetImage.objects.get();self.assertEqual(bytes(picture.original_bytes),raw)
        shown=self.client.get(response.json()['steps'][0]['image_url'])
        self.assertEqual(shown['Content-Type'],'image/png')
        self.assertNotIn(b'synthetic-private-metadata',shown.content)
        self.assertIn('no-store',shown['Cache-Control'])
        picture.original_bytes=b'changed'
        with self.assertRaises(ValidationError): picture.save()

    def test_reorder_delete_and_html_text_stay_safe(self):
        base=self.create();self.upload(base);data=self.upload(base,2).json()
        steps=list(reversed(data['steps']))
        steps[0].update(heading='<script>bad</script>',caption='<img onerror=bad>')
        payload={'revision':3,'title':'실습지','steps':steps}
        self.assertEqual(self.client.post(base+'save/',data=json.dumps(payload),content_type='application/json').status_code,200)
        page=self.client.get(base+'preview/');self.assertContains(page,'&lt;script&gt;bad&lt;/script&gt;')
        self.assertNotContains(page,'<script>bad</script>')
        payload.update(revision=4,steps=steps[:1])
        self.assertEqual(len(self.client.post(base+'save/',data=json.dumps(payload),content_type='application/json').json()['steps']),1)

    def test_approval_copy_failure_is_explicit_and_replay_idempotent(self):
        from unittest.mock import patch
        from .models import WorksheetApproval
        base=self.create();data=self.upload(base).json();step=data['steps'][0]
        step.update(heading='앱 열기',caption='한 번 누르세요.')
        self.client.post(base+'save/',data=json.dumps({'revision':2,'title':'실습지','steps':[step]}),content_type='application/json')
        token=self.client.get(base+'preview/').context['approval_token']
        with patch('web.server.accounts.worksheet_service._publish',side_effect=OSError('synthetic disk error')):
            first=self.client.post(base+'approve/',{'approval_token':token})
        self.assertContains(self.client.get(first['Location']),'폴더 복사본 저장에 실패')
        second=self.client.post(base+'approve/',{'approval_token':token})
        self.assertEqual(first['Location'],second['Location']);self.assertEqual(WorksheetApproval.objects.count(),1)
        self.assertTrue(WorksheetApproval.objects.get().archived)

    def test_optional_ai_rewrites_only_text_once_and_requires_member_key(self):
        import os, uuid
        from unittest.mock import patch
        from .credentials import save_key
        base=self.create();payload={'request_id':str(uuid.uuid4()),'text':'앱에 접근하여 진입합니다.'}
        self.assertEqual(self.client.post(base+'rewrite/',data=json.dumps(payload),content_type='application/json').status_code,400)
        master=Path(self.tmp.name)/'master';master.write_bytes(os.urandom(32));master.chmod(0o600)
        with override_settings(SENIOR_MASTER_KEY_PATH=str(master)):
            save_key(self.user,'sk-'+'synthetic-worksheet-helper'*2)
            with patch('deploy.native_runner.generate',return_value={'text':'앱을 한 번 누르세요.'}) as generate:
                first=self.client.post(base+'rewrite/',data=json.dumps(payload),content_type='application/json')
                self.assertEqual(first.status_code,200)
                self.assertEqual(first.json()['suggestion'],'앱을 한 번 누르세요.')
                self.assertEqual(self.client.post(base+'rewrite/',data=json.dumps(payload),content_type='application/json').status_code,200)
                self.assertEqual(generate.call_count,1)
                self.assertEqual(generate.call_args.kwargs['_purpose'],'worksheet-caption')

    def test_optional_ai_provider_io_is_unlocked_and_key_removal_fences_result(self):
        import os,uuid
        from unittest.mock import patch
        from concurrent.futures import ThreadPoolExecutor
        from django.db import connections
        from .credentials import save_key
        from .models import MemberAPIKey,WorksheetTextRequest
        base=self.create();master=Path(self.tmp.name)/'master';master.write_bytes(os.urandom(32));master.chmod(0o600)
        payload={'request_id':str(uuid.uuid4()),'text':'앱에 접근합니다.'}
        def revoke():
            try:MemberAPIKey.objects.filter(user_id=self.user.pk).delete()
            finally:connections.close_all()
        def provider(*args,**kwargs):
            with ThreadPoolExecutor(max_workers=1) as pool:pool.submit(revoke).result(timeout=3)
            return {'text':'앱을 한 번 누르세요.'}
        with override_settings(SENIOR_MASTER_KEY_PATH=str(master)):
            save_key(self.user,'sk-'+'synthetic-revocation-test'*2)
            with patch('deploy.native_runner.generate',side_effect=provider) as generate:
                response=self.client.post(base+'rewrite/',data=json.dumps(payload),content_type='application/json')
                self.assertEqual(response.status_code,502)
                self.assertNotIn('suggestion',response.json())
                row=WorksheetTextRequest.objects.get();self.assertEqual(row.status,'failed');self.assertEqual(row.suggestion,'')
                save_key(self.user,'sk-'+'synthetic-replacement-test'*2)
                self.assertEqual(self.client.post(base+'rewrite/',data=json.dumps(payload),content_type='application/json').status_code,409)
                self.assertEqual(generate.call_count,1)

