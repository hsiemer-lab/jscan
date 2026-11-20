from io import BytesIO
from PIL import Image
from tests import test_court_invitations as fixtures
from web import courts
from web.auth import AuthError

class CourtPhotos(fixtures.Invitations):
    def test_photo_access_replacement_and_deletion(self):
        member=self.call(self.buddy,'invite-customer',{'name':'Customer','email':'photo@example.test'})['id']
        self.call(self.buddy,'court',{'member':member,'name':'Photo Court'})
        with self.store.connect() as db:
            court=db.execute('SELECT id FROM customer_courts WHERE member=?',(member,)).fetchone()[0]
        image=BytesIO()
        Image.new('RGB',(1500,800),'red').save(image,format='PNG')
        raw=image.getvalue()
        customer={'id':member,'role':'court'}
        def photo(actor,method='GET',content=raw):
            return courts.route(self.store,actor,method,'photo',{}, {'QUERY_STRING':'id='+court,'CONTENT_LENGTH':str(len(content)),'wsgi.input':BytesIO(content)},self.env)
        for actor in (customer,self.other):
            with self.assertRaises(AuthError): photo(actor,'PUT')
        with self.assertRaises(AuthError): photo(self.buddy,'PUT',b'<svg></svg>')
        photo(self.buddy,'PUT')
        with Image.open(BytesIO(photo(customer)[0])) as output:
            self.assertEqual(output.format,'WEBP')
            self.assertLessEqual(output.width,1024)
        with self.assertRaises(AuthError):photo(self.other)
        with self.store.connect() as db:
            version=db.execute('SELECT version FROM court_photos WHERE court=?',(court,)).fetchone()[0]
        photo(self.buddy,'PUT')
        with self.store.connect() as db:
            self.assertNotEqual(version,db.execute('SELECT version FROM court_photos WHERE court=?',(court,)).fetchone()[0])
            self.assertIn('/api/courts/photo?',courts.data(db,customer)['members'][0]['courts'][0]['photo'])
        self.call(self.admin,'delete-court',{'id':court,'confirmation':'Photo Court'})
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM court_photos').fetchone()[0],0)
