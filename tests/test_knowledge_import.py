import json
import socket
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, MagicMock
from web.auth import Accounts, AuthError
from web import editorial
from web.knowledge_import import destination, fetch_page, PageText

class KnowledgeImport(TestCase):
    def test_private_addresses_and_credentials_blocked(self):
        for address in ('127.0.0.1','10.0.0.1','169.254.169.254','::1','::ffff:127.0.0.1'):
            with patch('socket.getaddrinfo', return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',(address,443))]):
                with self.assertRaises(ValueError): destination('https://example.com')
        for url in ('file:///etc/passwd','https://user:pass@example.com','https://example.com:8443'):
            with self.assertRaises(ValueError): destination(url)

    def test_extract_ignores_scripts(self):
        parser=PageText();parser.feed('<h1>Sports floors</h1><script>do something</script><p>Verified facts</p>')
        self.assertEqual(parser.parts,['Sports floors','Verified facts'])

    def test_redirect_revalidated(self):
        conn=MagicMock();conn.getresponse.return_value.status=302
        conn.getresponse.return_value.getheader.return_value='http://127.0.0.1/private'
        with patch('web.knowledge_import.destination', side_effect=[(__import__('urllib.parse',fromlist=['urlsplit']).urlsplit('http://example.com'),'example.com',80,'93.184.216.34'),ValueError()]), patch('web.knowledge_import.http.client.HTTPConnection', return_value=conn), patch('web.knowledge_import.socket.create_connection') as connect:
            with self.assertRaises(AuthError): fetch_page('http://example.com')
            self.assertEqual(connect.call_args.args[0],('93.184.216.34',80))
            conn.close.assert_called()

    def test_import_uses_own_profile_without_saving_until_confirmed(self):
        with TemporaryDirectory() as tmp:
            store=Accounts(Path(tmp)/'db.sqlite3');store.register('Admin','admin@example.test','long-testing-password',admin=True)
            user={'id':1,'role':'admin','language':'en'}
            editorial.workspace(store,user,'POST','brand',{'position':'Sales Manager','company':'Junckers'},'', 'model')
            response={'output':[{'content':[{'type':'output_text','text':json.dumps({'title':'Floor facts','text':'Relevant supported facts'})}]}]}
            with patch('web.knowledge_import.fetch_page',return_value={'source':'https://example.com/final','text':'Source facts'}),patch('web.editorial.radar.request_api',return_value=response) as api:
                result=editorial.workspace(store,user,'POST','knowledge-import',{'source':'https://example.com'},'key','model')
                context=json.loads(api.call_args.args[0]['input'])
                self.assertEqual(context['profile']['company'],'Junckers')
                self.assertEqual(result['source'],'https://example.com/final')
            self.assertEqual(editorial.workspace(store,user,'GET','data',{},'','model')['knowledge'],[])
            editorial.workspace(store,user,'POST','knowledge',result,'','model')
            self.assertEqual(len(editorial.workspace(store,user,'GET','data',{},'','model')['knowledge']),1)
