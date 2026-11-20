import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from PIL import Image
from web.auth import Accounts,AuthError
from web import editorial,linkedin_publish as li

class LinkedInMedia(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Accounts(Path(self.tmp.name)/'db.sqlite3')
        self.store.register('Admin','admin@example.test','long-testing-password',admin=True)
        self.store.register('Other','other@example.test','long-testing-password')
        self.user={'id':1,'role':'admin','language':'en'}
        self.id=editorial.workspace(self.store,self.user,'POST','draft',{'title':'Post','text':'Test','stage':'writing'},'','model',{})['id']
        stream=BytesIO();Image.new('RGB',(100,80),'red').save(stream,'JPEG');self.jpg=stream.getvalue()

    def upload(self,asset='image1',raw=None,mime='image/jpeg',owner=1):
        raw=self.jpg if raw is None else raw
        return li.media(self.store,owner,self.id+'/'+asset,'PUT',{'CONTENT_TYPE':mime,'CONTENT_LENGTH':str(len(raw)),'HTTP_X_FILE_NAME':'photo.jpg','wsgi.input':BytesIO(raw)})

    def items(self):
        with self.store.connect() as db:return li.attachments_for(db,self.id)

    def test_upload_preview_delete_and_ownership(self):
        self.upload();self.upload('image2')
        self.assertEqual(len(self.items()),2)
        data=editorial.workspace(self.store,self.user,'GET','data',{},'', 'model',{})
        self.assertEqual(len(data['drafts'][0]['attachments']),2)
        self.assertNotIn('content',data['drafts'][0]['attachments'][0])
        self.assertTrue(data['drafts'][0]['attachments'][0]['preview'].endswith('?thumbnail=1'))
        self.upload() # Network retry is idempotent.
        self.assertEqual(len(self.items()),2)
        content,mime,headers=li.media(self.store,1,self.id+'/image1','GET',{'QUERY_STRING':'thumbnail=1'})
        self.assertEqual(mime,'image/jpeg')
        self.assertIn(('Cache-Control','private, no-store'),headers)
        with Image.open(BytesIO(content)) as image:self.assertLessEqual(max(image.size),360)
        for method in ('GET','DELETE'):
            with self.assertRaises(AuthError):li.media(self.store,2,self.id+'/image1',method,{})
        with self.assertRaises(AuthError):self.upload('other',owner=2)
        li.media(self.store,1,self.id+'/image1','DELETE',{})
        self.assertEqual([item['id'] for item in self.items()],['image2'])
        li.media(self.store,1,self.id+'/image1','DELETE',{})
        self.assertEqual(len(self.items()),1)

    def test_limit_mixing_and_invalid_images(self):
        with self.assertRaises(AuthError):self.upload(raw=b'not-an-image')
        for i in range(20):self.upload('image'+str(i))
        with self.assertRaises(AuthError):self.upload('image21')
        with self.assertRaises(AuthError):self.upload('document',b'%PDF-1.7','application/pdf')
        self.assertEqual(len(self.items()),20)
        li.media(self.store,1,self.id,'DELETE',{})
        self.upload('document',b'%PDF-1.7','application/pdf')
        with self.assertRaises(AuthError):self.upload()

    def test_legacy_attachment_is_preserved_and_individually_removable(self):
        with self.store.connect() as db:db.execute('INSERT INTO editorial_media VALUES (?,?,?,?)',(self.id,'legacy.jpg','image/jpeg',self.jpg))
        self.upload()
        self.assertEqual([item['id'] for item in self.items()],['legacy','image1'])
        self.assertTrue(li.media(self.store,1,self.id,'GET',{})[0])
        li.media(self.store,1,self.id+'/legacy','DELETE',{})
        self.assertEqual([item['id'] for item in self.items()],['image1'])
        with self.store.connect() as db:li.initialize(db)
        self.assertEqual(len(self.items()),1)

    def test_removal_pauses_schedule_and_published_media_are_immutable(self):
        self.upload()
        with self.store.connect() as db:
            draft=json.loads(db.execute('SELECT data FROM editorial WHERE id=?',(self.id,)).fetchone()[0])
            draft.update(stage='scheduled',scheduled_at=1,publish_as='owner')
            db.execute('UPDATE editorial SET data=? WHERE id=?',(json.dumps(draft),self.id))
        li.media(self.store,1,self.id+'/image1','DELETE',{})
        with self.store.connect() as db:
            draft=json.loads(db.execute('SELECT data FROM editorial WHERE id=?',(self.id,)).fetchone()[0])
            self.assertEqual(draft['stage'],'writing');self.assertNotIn('scheduled_at',draft)
            draft['publish_status']='published';db.execute('UPDATE editorial SET data=? WHERE id=?',(json.dumps(draft),self.id))
        with self.assertRaises(AuthError):self.upload()
        with self.assertRaises(AuthError):li.media(self.store,1,self.id,'DELETE',{})

    def test_images_are_oriented_compact_and_within_linkedin_limits(self):
        stream=BytesIO();image=Image.new('RGBA',(5000,100),'red');image.save(stream,'PNG')
        full,thumb=li.prepare_image(stream.getvalue())
        self.assertLessEqual(len(full),5_000_000)
        with Image.open(BytesIO(full)) as result:
            self.assertEqual(result.format,'JPEG');self.assertEqual(result.mode,'RGB')
            self.assertLessEqual(max(result.size),4096)
            self.assertLess(result.width*result.height,36152320)
        with Image.open(BytesIO(thumb)) as result:self.assertLessEqual(max(result.size),360)
        stream=BytesIO();image=Image.new('RGB',(100,60),'red');exif=Image.Exif();exif[274]=6;image.save(stream,'JPEG',exif=exif)
        with Image.open(BytesIO(li.prepare_image(stream.getvalue())[0])) as result:self.assertEqual(result.size,(60,100))

    def test_camera_mpo_is_converted_to_primary_jpeg(self):
        raw=BytesIO()
        Image.new('RGB',(100,60),'red').save(raw,'MPO',save_all=True,append_images=[Image.new('RGB',(100,60),'blue')])
        full,_=li.prepare_image(raw.getvalue())
        with Image.open(BytesIO(full)) as image:
            self.assertEqual(image.format,'JPEG')
            self.assertGreater(image.getpixel((0,0))[0],200)

    def test_multiimage_post_payload_and_failed_upload_does_not_post(self):
        attachments=[{'name':'a.jpg','mime':'image/jpeg','content':self.jpg},{'name':'b.jpg','mime':'image/jpeg','content':self.jpg}]
        payloads=[];counter=0
        def call(url,**kwargs):
            nonlocal counter
            if 'initializeUpload' in url:
                counter+=1
                return json.dumps({'value':{'image':'urn:li:image:'+str(counter),'uploadUrl':'https://www.linkedin.com/upload/'+str(counter)}}).encode(),{}
            if '/rest/posts' in url:payloads.append(kwargs['data']);return b'',{'x-restli-id':'urn:li:share:1'}
            return b'',{}
        with patch('web.linkedin_publish.call',side_effect=call),patch('web.linkedin_publish.prepare_image'):
            li.publish({}, {'sub':'owner','token':'test'}, {'text':'Hello'}, attachments,lambda:None)
        self.assertEqual(payloads[0]['content']['multiImage']['images'],[{'id':'urn:li:image:1'},{'id':'urn:li:image:2'}])
        payloads.clear();counter=0
        def fail(url,**kwargs):
            if kwargs.get('method')=='PUT':raise OSError('Upload failed')
            return call(url,**kwargs)
        with patch('web.linkedin_publish.call',side_effect=fail):
            with self.assertRaises(OSError):li.publish({}, {'sub':'owner','token':'test'}, {'text':'Hello'},attachments,lambda:None)
        self.assertEqual(payloads,[])
