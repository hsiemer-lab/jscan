import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from time import time
from web.auth import Accounts
from web import editorial, linkedin_publish as li

class LinkedInIdentity(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Accounts(Path(self.tmp.name)/'db.sqlite3')
        self.store.register('Old Name','admin@example.test','long-testing-password',admin=True)
        self.user={'id':1,'role':'admin','language':'en'}
        editorial.workspace(self.store,self.user,'POST','brand',{'position':'Sales','company':'Junckers','headline':'Saved headline','about':'Saved biography'},'','model')
    def test_connected_name_is_global_and_overrides_brand_name(self):
        with self.store.connect() as db:
            li.save_connection(db,1,{'name':'LinkedIn Name','sub':'abc'})
            self.assertEqual(db.execute('SELECT name FROM users WHERE id=1').fetchone()[0],'LinkedIn Name')
        result=editorial.workspace(self.store,self.user,'POST','brand',{'displayName':'Old name','internalName':'Old name','company':'Junckers'},'','model')
        self.assertEqual(result['brand']['displayName'],'LinkedIn Name')
        self.assertEqual(result['brand']['internalName'],'LinkedIn Name')
        self.assertEqual(result['brand']['company'],'Junckers')
    def test_refresh_preserves_profile_texts_and_reports_missing_fields(self):
        with self.store.connect() as db:
            li.save_connection(db,1,{'name':'Old LinkedIn Name','sub':'abc','token':'test','expires':time()+3600})
        with patch.object(li,'call',return_value=(json.dumps({'sub':'abc','name':'New LinkedIn Name'}).encode(),{})),patch.object(li,'download_avatar',return_value=None):
            result=li.profile_preview(self.store,1,{})
        self.assertEqual(result['unavailableFields'],['position','company','headline','about'])
        data=editorial.workspace(self.store,self.user,'GET','data',{},'','model')
        self.assertEqual(data['brand']['internalName'],'New LinkedIn Name')
        for key,value in {'position':'Sales','company':'Junckers','headline':'Saved headline','about':'Saved biography'}.items():
            self.assertEqual(data['brand'][key],value)
