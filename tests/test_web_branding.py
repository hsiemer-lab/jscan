import json
from unittest import TestCase
from web.server import HallenradarWeb, STATIC

class WebBranding(TestCase):
    def test_separate_install_entries(self):
        app=HallenradarWeb(demo=True)
        def get(path,query=''):
            return app.route({'REQUEST_METHOD':'GET','PATH_INFO':path,'QUERY_STRING':query})
        jscan=json.loads(get('/manifest.webmanifest')[0]);court=json.loads(get('/court.webmanifest')[0])
        self.assertEqual(jscan['name'],'JSCAN');self.assertEqual(court['name'],'COURT MEMBER')
        self.assertNotEqual(jscan['id'],court['id'])
        for manifest in (jscan,court):
            for icon in manifest['icons']:
                content,mime,_=get(icon['src'])
                self.assertEqual(mime,'image/png');self.assertTrue(content.startswith(b'\x89PNG'))
        root=get('/')[0].decode();login=get('/','portal=court')[0].decode()
        self.assertIn('<title>JSCAN</title>',root)
        self.assertIn('<title>COURT MEMBER</title>',login)
        self.assertIn('href="/court.webmanifest"',login)
        self.assertIn('content="COURT MEMBER"',login)

    def test_help_topics_and_visible_brand(self):
        for name in ['hilfe.html','help.html','hjaelp.html']:
            text=(STATIC/name).read_text()
            for anchor in ['court-start','shop','photos-library','permissions','phone-app']:
                self.assertIn('id="'+anchor+'"',text)
            self.assertNotIn('Hallenradar',text)
        for path in STATIC.glob('*.html'):
            self.assertNotIn('Hallenradar',path.read_text())

    def test_shared_theme_and_help_navigation(self):
        from html.parser import HTMLParser
        class Markup(HTMLParser):
            def __init__(self):
                super().__init__();self.ids=[];self.anchors=[]
            def handle_starttag(self,tag,attrs):
                attrs=dict(attrs)
                if 'id' in attrs:self.ids.append(attrs['id'])
                if tag=='a' and attrs.get('href','').startswith('#'):self.anchors.append(attrs['href'][1:])
        app=HallenradarWeb(demo=True)
        css,mime,_=app.route({'REQUEST_METHOD':'GET','PATH_INFO':'/experience.css','QUERY_STRING':''})
        self.assertTrue(css);self.assertIn('text/css',mime)
        for name in ['index.html','linkedin.html','court.html','help.html','hilfe.html','hjaelp.html']:
            source=(STATIC/name).read_text();markup=Markup();markup.feed(source)
            self.assertEqual(len(markup.ids),len(set(markup.ids)),name)
            self.assertIn('href="/experience.css"',source)
            self.assertIn('main-content',markup.ids)
            for anchor in markup.anchors:self.assertIn(anchor,markup.ids,(name,anchor))
            if 'help' in name or name in ['hilfe.html','hjaelp.html']:
                self.assertIn('id="engagement"',source)
                self.assertIn('17.11.2026',source)
        header=(STATIC/'index.html').read_text().split('</header>')[0]
        self.assertGreater(header.index('id="help-link"'),header.index('id="sign-out"'))

    def test_report_has_accessible_mobile_field_labels(self):
        from html.parser import HTMLParser
        class Cells(HTMLParser):
            def __init__(self):super().__init__();self.labels=[]
            def handle_starttag(self,tag,attrs):
                if tag=='td':self.labels.append(dict(attrs).get('data-label'))
        app=HallenradarWeb(demo=True)
        for language in ['de','en','da']:
            page,_,_=app.route({'REQUEST_METHOD':'GET','PATH_INFO':'/bericht.html','QUERY_STRING':'lang='+language})
            cells=Cells();cells.feed(page.decode())
            self.assertEqual(len(cells.labels),21)
            self.assertTrue(all(cells.labels))
            self.assertIn('data-dismiss-project',page.decode())
