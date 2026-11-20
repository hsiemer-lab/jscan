from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import hallenradar as radar
from web.auth import Accounts, WORKSPACES
from web.server import LocalList, SEARCH_GROUPS

class SouthAmerica(TestCase):
    def test_access_and_separate_storage(self):
        self.assertIn('southamerica',WORKSPACES)
        self.assertNotIn('southamerica',Accounts.workspaces({'role':'member','workspaces':'dach'}))
        self.assertIn('southamerica',Accounts.workspaces({'role':'member','workspaces':'southamerica'}))
        self.assertEqual(set(SEARCH_GROUPS['dach']['DACH']),{'DE','AT','CH'})
        self.assertEqual(len(SEARCH_GROUPS['southamerica']['Südamerika']),13)
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'db.sqlite3'
            for area in WORKSPACES:
                cloud=LocalList(path,workspace=area)
                with cloud.connect() as db:
                    cloud.initialize(db)
                    db.execute(f'INSERT INTO {cloud.table} (key,payload) VALUES (?,?)',('same','{"area":"'+area+'"}'))
            cloud=LocalList(path,workspace='southamerica')
            with cloud.connect() as db:
                self.assertEqual(db.execute(f'SELECT payload FROM {cloud.table}').fetchone()[0],'{"area":"southamerica"}')
    def test_legacy_quick_request_still_runs_all_sources(self):
        with patch.object(radar,'request_research',return_value=[]) as research:
            radar.research_region({},'BR','Sul',[],'2026-11-19','key','model',{},[],lambda _:None,quick=True)
        self.assertEqual(research.call_count,len(radar.RESEARCH_FOCUSES))
    def test_brazil_visits_all_regions(self):
        with TemporaryDirectory() as tmp,patch.object(radar,'research_region') as research:
            radar.run(Path(tmp),['BR'],'key','model',broad=False,quick=True,progress=lambda _:None)
        self.assertEqual([call.args[2] for call in research.call_args_list],list(radar.REGIONS['BR']))
