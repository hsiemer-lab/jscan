from io import BytesIO
from PIL import Image
from tests import test_court_invitations as fixtures
from web import courts
from web.auth import AuthError
from web.optimize_court_images import optimize

class CourtAssets(fixtures.Invitations):
    def test_multi_picture_camera_jpeg(self):
        raw = BytesIO()
        Image.new('RGB', (1600, 1200), 'red').save(
            raw, 'MPO', save_all=True,
            append_images=[Image.new('RGB', (1600, 1200), 'blue')])
        with Image.open(BytesIO(raw.getvalue())) as source:
            self.assertEqual(source.format, 'MPO')
        for profile in (False, True):
            content, mime = courts.compress_image(raw.getvalue(), profile=profile)
            self.assertEqual(mime, 'image/webp')
            with Image.open(BytesIO(content)) as result:
                self.assertEqual(result.format, 'WEBP')
                self.assertEqual(result.size, (1024, 768) if profile else (1600, 1200))
                red, green, blue = result.convert('RGB').getpixel((0, 0))
                self.assertGreater(red, 200)
                self.assertLess(blue, 30)

    def test_lossless_library_and_profile_compression(self):
        image=Image.new('RGBA',(1200,1000),(20,50,100,100))
        raw=BytesIO();image.save(raw,'PNG',compress_level=0)
        optimized,mime=courts.compress_image(raw.getvalue())
        self.assertEqual(mime,'image/webp')
        self.assertLess(len(optimized),len(raw.getvalue()))
        with Image.open(BytesIO(optimized)) as result:
            self.assertEqual(result.size,image.size)
            self.assertEqual(result.convert('RGBA').tobytes(),image.tobytes())
        photo,mime=courts.compress_image(raw.getvalue(),profile=True)
        with Image.open(BytesIO(photo)) as result:self.assertLessEqual(max(result.size),1024)

    def test_large_camera_jpeg(self):
        raw=BytesIO()
        Image.new('RGB',(6000,4000),'green').save(raw,'JPEG')
        content,mime=courts.compress_image(raw.getvalue(),profile=True)
        self.assertEqual(mime,'image/webp')
        with Image.open(BytesIO(content)) as photo:
            self.assertLessEqual(max(photo.size),1024)
            self.assertEqual(photo.size,(1024,683))

    def test_assigned_buddy_only_and_maintenance(self):
        uid=self.call(self.buddy,'invite-customer',{'name':'Customer','email':'assets@example.test'})['id']
        self.call(self.buddy,'court',{'member':uid,'name':'Court'})
        image=BytesIO();Image.new('RGB',(600,400),'blue').save(image,'PNG',compress_level=0)
        raw=image.getvalue()
        with self.store.connect() as db:
            court=db.execute('SELECT id FROM customer_courts WHERE member=?',(uid,)).fetchone()[0]
            db.execute('INSERT INTO court_files VALUES (?,?,?,?,?)',('file',court,'image.png','image/png',raw))
            db.execute('INSERT INTO court_photos(court,version,content,mime) VALUES (?,?,?,?)',(court,'old',raw,'image/png'))
        result=optimize(self.store)
        self.assertEqual(result['changed'],2)
        self.assertGreater(result['saved_bytes'],0)
        for actor in (self.other,{'id':uid,'role':'court'}):
            for action,id,name in [('delete-file','file','image.webp'),('delete-photo',court,'Court')]:
                with self.assertRaises(AuthError): self.call(actor,action,{'id':id,'confirmation':name})
        with self.assertRaises(AuthError): self.call(self.buddy,'delete-file',{'id':'file','confirmation':'wrong'})
        self.call(self.buddy,'delete-file',{'id':'file','confirmation':'image.webp'})
        self.call(self.admin,'delete-photo',{'id':court,'confirmation':'Court'})
        with self.store.connect() as db:
            self.assertTrue(courts.data(db,self.admin)['members'][0]['courts'][0]['canDeleteFiles'])
            db.execute('INSERT INTO court_files VALUES (?,?,?,?,?)',('admin-file',court,'test.pdf','application/pdf',b'pdf'))
        self.call(self.admin,'delete-file',{'id':'admin-file','confirmation':'test.pdf'})
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM court_files').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM court_photos').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM customer_courts').fetchone()[0],1)
