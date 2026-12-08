"""Revocable, opt-in links to one immutable approval. Synthetic fixtures only."""
import json
from django.test import TransactionTestCase, Client
from . import test_worksheets as fixtures
from .models import WorksheetApproval


class WorksheetSharingTests(TransactionTestCase):
    setUp = fixtures.WorksheetTests.setUp
    create = fixtures.WorksheetTests.create
    upload = fixtures.WorksheetTests.upload

    def make_final(self):
        base=self.create();data=self.upload(base).json()
        data['steps'][0].update(heading='유튜브 앱을 한 번 누르세요.',caption='빨간 아이콘입니다.',marker={'x':.25,'y':.4,'r':.06})
        self.assertEqual(self.client.post(base+'save/',data=json.dumps(data),content_type='application/json').status_code,200)
        preview=self.client.get(base+'preview/')
        response=self.client.post(base+'approve/',{'approval_token':preview.context['approval_token']})
        self.assertEqual(response.status_code,302)
        return base,response['Location'],WorksheetApproval.objects.get(worksheet__owner=self.user)

    def test_owner_explicitly_shares_one_frozen_approval_with_anonymous_images(self):
        base,private,final=self.make_final()
        self.assertEqual(Client().get(private).status_code,302)
        manage=private+'sharing/'
        response=self.client.post(manage,{'action':'create'})
        self.assertEqual(response.status_code,302)
        from .models import WorksheetShare
        share=WorksheetShare.objects.get(approval=final)
        self.assertRegex(share.token,r'^[0-9a-f]{64}$')
        public='/worksheets/shared/'+share.token+'/'
        anonymous=Client();page=anonymous.get(public)
        self.assertEqual(page.status_code,200)
        self.assertContains(page,'유튜브 앱을 한 번 누르세요.')
        self.assertContains(page,'강의 시작')
        self.assertNotContains(page,'편집으로 돌아가기')
        self.assertNotContains(page,'실습지 최종 승인')
        self.assertNotContains(page,self.user.email)
        self.assertNotContains(page,str(self.user.pk))
        self.assertNotContains(page,'/accounts/')
        self.assertNotContains(page,'name="csrfmiddlewaretoken"')
        self.assertIn("script-src 'self'",page['Content-Security-Policy'])
        self.assertIn('no-store',page['Cache-Control'])
        self.assertEqual(page['Referrer-Policy'],'no-referrer')
        self.assertIn('noindex',page['X-Robots-Tag'])
        image=public+'images/'+final.snapshot['steps'][0]['asset_id']+'/'
        self.assertContains(page,image)
        self.assertEqual(anonymous.get(image).status_code,200)
        self.assertEqual(anonymous.post(public).status_code,405)
        self.assertEqual(anonymous.post(image).status_code,405)
        self.client.post(manage,{'action':'create'})
        share.refresh_from_db();self.assertEqual(public,'/worksheets/shared/'+share.token+'/')
        # Later changes and newly uploaded images are NOT part of the shared snapshot.
        data=self.upload(base,final.source_revision).json()
        extra=data['steps'][-1]['asset_id']
        # Upload a distinct image in the next test; a duplicate here may share the same asset.
        data['steps'][0]['heading']='나중에 바꾼 비공개 문장'
        self.client.post(base+'save/',data=json.dumps(data),content_type='application/json')
        self.assertNotContains(anonymous.get(public),'나중에 바꾼 비공개 문장')
        final.refresh_from_db();self.assertEqual(share.approval.content_hash,final.content_hash)

    def test_shared_page_omits_admin_intro_and_print_button_only(self):
        from .models import WorksheetShare
        base,private,final=self.make_final()
        self.client.post(private+'sharing/',{'action':'create'})
        share=WorksheetShare.objects.get(approval=final)
        page=Client().get('/worksheets/shared/'+share.token+'/')
        self.assertNotContains(page,'APPROVED WORKSHEET')
        self.assertNotContains(page,'공유받은 확정본')
        self.assertNotContains(page,'data-print')
        self.assertContains(page,'worksheet-document-title')
        self.assertContains(page,'worksheet-viewer-controls')
        self.assertContains(page,'유튜브 앱을 한 번 누르세요.')
        owner=self.client.get(private)
        self.assertContains(owner,'APPROVED WORKSHEET')
        self.assertContains(owner,'data-print')
        self.assertContains(owner,'링크 복사')
        preview=self.client.get(base+'preview/')
        self.assertContains(preview,'WORKSHEET PREVIEW')
        self.assertContains(preview,'data-print')

    def test_stop_revokes_page_and_images_and_reenable_never_revives_old_link(self):
        from .models import WorksheetShare
        base,private,final=self.make_final();manage=private+'sharing/'
        self.client.post(manage,{'action':'create'})
        share=WorksheetShare.objects.get(approval=final);old='/worksheets/shared/'+share.token+'/'
        image=old+'images/'+final.snapshot['steps'][0]['asset_id']+'/'
        self.assertEqual(Client().get(image).status_code,200)
        self.assertEqual(self.client.post(manage,{'action':'stop'}).status_code,302)
        self.assertEqual(Client().get(old).status_code,404)
        self.assertEqual(Client().get(image).status_code,404)
        self.client.post(manage,{'action':'stop'})
        self.client.post(manage,{'action':'create'})
        share.refresh_from_db();new='/worksheets/shared/'+share.token+'/'
        self.assertNotEqual(old,new)
        self.assertEqual(Client().get(new).status_code,200)
        self.assertEqual(Client().get(old).status_code,404)
        self.assertEqual(Client().get(image).status_code,404)
        self.assertEqual(WorksheetShare.objects.count(),1)

    def test_share_controls_are_owner_post_csrf_only_and_never_enable_implicitly(self):
        from .models import WorksheetShare
        base,private,final=self.make_final();manage=private+'sharing/'
        self.assertFalse(WorksheetShare.objects.exists())
        self.assertContains(self.client.get(private),'공유 링크 만들기')
        self.assertFalse(WorksheetShare.objects.exists())
        self.assertEqual(self.client.get(manage).status_code,405)
        self.assertEqual(self.client.post(manage,{'action':'wrong'}).status_code,400)
        checked=Client(enforce_csrf_checks=True);checked.force_login(self.user)
        self.assertEqual(checked.post(manage,{'action':'create'}).status_code,403)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(manage,{'action':'create'}).status_code,404)
        self.assertEqual(self.client.post(manage,{'action':'stop'}).status_code,404)
        self.assertFalse(WorksheetShare.objects.exists())
        self.assertEqual(Client().post(manage,{'action':'create'}).status_code,302)

    def test_public_assets_are_restricted_to_approved_snapshot_and_fail_closed(self):
        import io,uuid
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .models import WorksheetShare,WorksheetImage
        base,private,final=self.make_final();self.client.post(private+'sharing/',{'action':'create'})
        share=WorksheetShare.objects.get(approval=final);public='/worksheets/shared/'+share.token+'/'
        out=io.BytesIO();Image.new('RGB',(40,80),'red').save(out,format='PNG')
        later=self.client.post(base+'upload/',{'revision':str(final.source_revision),'image':SimpleUploadedFile('later.png',out.getvalue())}).json()
        extra=later['steps'][-1]['asset_id'];anon=Client()
        self.assertEqual(anon.get(public+'images/'+extra+'/').status_code,404)
        self.assertEqual(anon.get(public+'images/'+str(uuid.uuid4())+'/').status_code,404)
        for invalid in ['0'*64,share.token.upper(),share.token[:-1],share.token+'a']:
            self.assertEqual(anon.get('/worksheets/shared/'+invalid+'/').status_code,404)
        self.assertEqual(anon.get(base+'edit/?token='+share.token).status_code,302)
        self.assertEqual(anon.get(base+'preview/?token='+share.token).status_code,302)
        self.assertEqual(anon.get(later['steps'][0]['image_url']+'?token='+share.token).status_code,302)
        asset=final.snapshot['steps'][0]['asset_id']
        image=public+'images/'+asset+'/'
        self.assertIn('no-store',anon.get(image)['Cache-Control'])
        WorksheetImage.objects.filter(pk=asset).update(display_bytes=b'corrupt')
        self.assertEqual(anon.get(image).status_code,503)
        WorksheetApproval.objects.filter(pk=final.pk).update(content_hash='0'*64)
        self.assertEqual(anon.get(public).status_code,503)
        self.assertEqual(anon.get(image).status_code,503)

