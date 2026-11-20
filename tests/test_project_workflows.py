import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from web.server import HallenradarWeb, LocalList, Problem, state_from
from web.auth import Accounts, AuthError
from web import editorial, linkedin_publish, courts
from hallenradar_sharepoint import project_record, record_key, latest_projects

class ProjectWorkflows(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Accounts(Path(self.tmp.name)/'db.sqlite3')
        self.store.register('Admin','admin@example.test','a-long-test-password',admin=True)
        self.user={'id':1,'role':'admin','language':'en'}
        self.cloud=LocalList(self.store.path)
        self.app=HallenradarWeb(demo=True)
        self.project={'titel':'Arena','projektquelle':'https://example.test/project','ort':'Town','standort':'School road','land':'DE','phase':'planung','zuletzt_geprueft':'2026-11-16','projekt_id':'p1'}
        self.record=project_record('DE|town|school road','p1',self.project,radar=True)
        self.cloud.add(record_key(self.record),self.record)

    def test_dismiss_survives_research_and_is_scoped(self):
        self.app.save_record(self.cloud,{'type':'dismissed','projectId':'p1'},self.user)
        returned=project_record('DE|town|school road','p2',{**self.project,'projekt_id':'p2','zuletzt_geprueft':'2026-11-17'},radar=True)
        self.cloud.add(record_key(returned),returned)
        self.assertFalse(latest_projects(self.cloud.records(),'radar'))
        self.assertFalse(state_from(self.cloud.records())['projects'])
        visible=self.app.visible_records(self.cloud,self.cloud.records(),self.user)
        self.assertFalse(any(r['type']=='radar' for _,r in visible.values()))
        with self.assertRaises(Problem):self.app.save_record(self.cloud,{'type':'lead','projectId':'p1'},self.user)
        other=LocalList(self.store.path,workspace='emea');other.add(record_key(self.record),self.record)
        self.assertIn('p1',latest_projects(other.records(),'radar'))

    def test_research_updates_crm_and_records_history(self):
        self.app.save_record(self.cloud,{'type':'lead','projectId':'p1'},self.user)
        initial=self.cloud.records()
        self.app.jobs['dach']['test']={'countries':['DE']}
        def run(folder,*args,**kwargs):
            path=folder/'bestand.json';state=json.loads(path.read_text())
            state['projects']['DE|town|school road'].update(kontakt='New contact',zuletzt_geprueft='2026-11-17')
            state.update(date='2026-11-17',changes={},errors=[]);path.write_text(json.dumps(state));return True
        with patch('web.server.radar.run',side_effect=run):
            self.app.research(self.cloud,initial,['DE'],'key','quick','dach','test')
        rows=self.cloud.records();lead=latest_projects(rows,'lead')['p1']
        self.assertEqual(lead['ownerId'],1)
        self.assertEqual(lead['project']['kontakt'],'New contact')
        updates=[r for _,r in rows.values() if r['type']=='project-update']
        self.assertEqual(len(updates),1)
        self.assertEqual(updates[0]['changes']['kontakt']['after'],'New contact')
        visible=self.app.visible_records(self.cloud,rows,self.user)
        self.assertEqual(latest_projects(visible,'lead')['p1']['project']['kontakt'],'New contact')

    def test_publish_now_scope_idempotence_and_archive(self):
        env={'LINKEDIN_CLIENT_ID':'test','LINKEDIN_CLIENT_SECRET':'test','HALLENRADAR_WEB_ORIGIN':'https://example.test'}
        def api(action,body,user=None):
            return editorial.workspace(self.store,user or self.user,'POST',action,body,'','model',env)
        identifier=api('draft',{'title':'Post','text':'Hello','stage':'writing'})['id']
        credentials={'sub':'owner','expires':9999999999,'token':'test'}
        with patch('web.linkedin_publish.connection',return_value=credentials):
            with self.assertRaises(AuthError):api('publish-now',{'id':identifier},{'id':999,'role':'member'})
            api('publish-now',{'id':identifier});api('publish-now',{'id':identifier})
            rows=linkedin_publish.process_due(self.store,env)
            self.assertEqual(len(rows),1)
            with patch('web.linkedin_publish.publish',return_value='https://www.linkedin.com/feed/update/test') as publish:
                linkedin_publish.process_post(self.store,env,rows[0])
                linkedin_publish.process_post(self.store,env,rows[0])
                self.assertEqual(publish.call_count,1)
            with self.assertRaises(AuthError):api('publish-now',{'id':identifier})
        with self.store.connect() as db:
            post=json.loads(db.execute('SELECT data FROM editorial WHERE id=?',(identifier,)).fetchone()[0])
            self.assertEqual(post['stage'],'archive')
            self.assertEqual(post['publish_status'],'published')

    def test_buddy_phone_permissions_and_customer_view(self):
        courts.route(self.store,self.user,'POST','invite-buddy',{'name':'Buddy','email':'buddy@example.test'},{},{'HALLENRADAR_WEB_ORIGIN':'https://example.test'})
        buddy={'id':2,'role':'member'}
        env={'HALLENRADAR_WEB_ORIGIN':'https://example.test'}
        member=courts.route(self.store,buddy,'POST','invite-customer',{'name':'Client','email':'client@example.test'},{},env)['id']
        courts.route(self.store,buddy,'POST','buddy-contact',{'phone':'+49 1234'},{},env)
        customer={'id':member,'role':'court'}
        result=courts.route(self.store,customer,'GET','data',{}, {},env)
        self.assertEqual(result['members'][0]['buddyPhone'],'+49 1234')
        with self.assertRaises(AuthError):courts.route(self.store,customer,'POST','buddy-contact',{'id':2,'phone':'bad'},{},env)
        with self.assertRaises(AuthError):courts.route(self.store,buddy,'POST','buddy-contact',{'id':1,'phone':'bad'},{},env)
        courts.route(self.store,self.user,'POST','buddy-contact',{'id':2,'phone':'+45 1234'},{},env)
        self.assertEqual(courts.route(self.store,customer,'GET','data',{}, {},env)['members'][0]['buddyPhone'],'+45 1234')

    def test_all_known_projects_are_rechecked(self):
        import hallenradar as radar
        folder=Path(self.tmp.name)
        projects={str(i):{**self.project,'titel':str(i),'phase':'im_bau' if i==24 else 'planung'} for i in range(25)}
        (folder/'bestand.json').write_text(json.dumps({'projects':projects,'date':'2026-11-16'}))
        checked=[]
        def region(projects,country,region,known,*args,**kwargs):checked.extend(item['id'] for item in known)
        with patch('hallenradar.research_region',side_effect=region):
            radar.run(folder,['DE'],'test','model',quick=True,progress=lambda value:None)
        self.assertEqual(set(checked),set(projects))
