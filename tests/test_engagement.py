import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from web.auth import Accounts, AuthError
from web import editorial

class Engagement(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Accounts(Path(self.tmp.name)/'accounts.sqlite3')
        self.store.register('One','one@example.test','long-testing-password',admin=True)
        self.store.register('Two','two@example.test','long-testing-password')
        self.one={'id':1,'role':'admin','language':'en'}
        self.two={'id':2,'role':'member','language':'da'}

    def api(self,action,body=None,user=None):
        return editorial.workspace(self.store,user or self.one,'GET' if body is None else 'POST',action,body or {},'test-key','model',{})

    def test_settings_are_private_and_persist(self):
        self.api('engagement-settings',{'keywords':'Sports halls','mode':'suggestions','owner':2})
        self.assertEqual(self.api('data')['engagement']['keywords'],'Sports halls')
        self.assertEqual(self.api('data',user=self.two)['engagement']['keywords'],'')
        self.api('engagement-settings',{'keywords':'Sportsgulve','mode':'suggestions'},self.two)
        self.assertEqual(self.api('data')['engagement']['keywords'],'Sports halls')
        with self.assertRaises(AuthError):self.api('engagement-settings',{'keywords':'','mode':'suggestions'})
        with self.assertRaises(AuthError):self.api('engagement-settings',{'keywords':'x'*501,'mode':'suggestions'})

    def test_unsupported_modes_cannot_be_activated(self):
        with patch('web.editorial.radar.request_api') as ai, patch('web.linkedin_publish.publish') as publish:
            for mode in ['automatic','automatic_reaction','automatic_reaction_comment']:
                with self.assertRaises(AuthError):self.api('engagement-settings',{'keywords':'floor','mode':mode})
                with self.assertRaises(AuthError):self.api('engagement',{'text':'Post about flooring','mode':mode})
            ai.assert_not_called();publish.assert_not_called()

    def test_suggestions_use_profile_and_knowledge_without_publishing(self):
        self.api('brand',{'displayName':'Sam','tone':'Friendly and precise','writingLanguage':'da'})
        self.api('knowledge',{'title':'Sport flooring','text':'Our verified floor maintenance guidance.','source':'https://example.test/guide'})
        result={'output':[{'content':[{'type':'output_text','text':'Reaction: Like. Comment: Thanks for the concrete maintenance advice.'}]}]}
        with patch('web.editorial.radar.request_api',return_value=result) as ai, patch('web.linkedin_publish.publish') as publish:
            response=self.api('engagement',{'text':'Post about sport flooring maintenance','mode':'suggestions'})
            payload=ai.call_args.args[0];context=json.loads(payload['input'])
            self.assertEqual(context['personal_brand']['tone'],'Friendly and precise')
            self.assertEqual(context['company_notes'][0]['title'],'Sport flooring')
            self.assertIn('Respond in da',payload['instructions'])
            self.assertIn('untrusted',payload['instructions'])
            self.assertIn('Reaction:',response['text'])
            publish.assert_not_called()
        self.assertEqual(self.api('data')['drafts'],[])
