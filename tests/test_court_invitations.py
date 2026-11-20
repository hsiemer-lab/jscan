import json
from email.message import EmailMessage
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs
from web.auth import Accounts, AuthError
from web import courts, notifications


class Invitations(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Accounts(Path(self.tmp.name) / 'accounts.db')
        self.store.register('Admin', 'admin@example.test', 'a-long-test-password', admin=True)
        self.env = {'HALLENRADAR_WEB_ORIGIN':'https://example.test', 'OPENAI_API_KEY':'test'}
        self.admin = {'id':1, 'role':'admin', 'name':'Admin'}
        self.call(self.admin, 'invite-buddy', {'name':'Buddy','email':'buddy@example.test'})
        self.call(self.admin, 'invite-buddy', {'name':'Other','email':'other@example.test'})
        with self.store.connect() as db:
            self.buddy = db.execute('SELECT * FROM users WHERE id=2').fetchone()
            self.other = db.execute('SELECT * FROM users WHERE id=3').fetchone()

    def call(self, actor, action, body):
        return courts.route(self.store, actor, 'POST', action, body, {}, self.env)

    def test_scope_renewal_and_draft(self):
        invite = self.call(self.buddy, 'invite-customer', {
            'name':'Customer', 'email':'customer@example.test', 'buddy':3, 'language':'da'})
        with self.store.connect() as db:
            member = db.execute('SELECT * FROM court_members WHERE user_id=?', (invite['id'],)).fetchone()
            self.assertEqual(member['buddy'], 2)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM mail_outbox').fetchone()[0], 0)
        for action in ('renew-invite', 'invitation-draft'):
            with self.assertRaises(AuthError):
                self.call(self.other, action, {'id':invite['id']})
        with self.assertRaises(AuthError):
            self.call(self.buddy, 'invite-buddy', {'name':'Illegal', 'email':'illegal@example.test'})
        with patch('web.notifications.personal_intro', return_value='Hej Customer, velkommen!') as generate:
            draft = self.call(self.buddy, 'invitation-draft', {'id':invite['id']})
            self.assertEqual(draft['language'], 'da')
            self.assertEqual(draft['email'], 'customer@example.test')
            self.assertEqual(generate.call_args.args[0]['sender_name'], 'Buddy')
            self.assertNotIn('reset', json.dumps(generate.call_args.args[0]))
        renewed = self.call(self.buddy, 'renew-invite', {'id':invite['id']})
        old_token = parse_qs(urlsplit(invite['invite']).fragment)['reset'][0]
        token = parse_qs(urlsplit(renewed['invite']).fragment)['reset'][0]
        with self.assertRaises(AuthError):
            self.store.reset_password(old_token, 'a-long-test-password')
        self.store.reset_password(token, 'a-long-test-password')


class PersonalMessages(TestCase):
    def test_preserves_links_facts_and_html(self):
        msg = EmailMessage()
        msg['Subject'] = 'Invitation'
        msg.set_content('Hello Sam\n3 cans\nhttps://example.test/#reset=SECRET')
        msg.add_alternative('<html><body><a href="https://example.test/#reset=SECRET">Open</a></body></html>', subtype='html')
        with patch('web.notifications.personal_intro', return_value='Welcome, Sam!') as generate:
            notifications.personalize(msg, {})
            self.assertNotIn('SECRET', json.dumps(generate.call_args.args[0]))
        self.assertIn('3 cans', msg.get_body(('plain',)).get_content())
        self.assertIn('#reset=SECRET', msg.get_body(('plain',)).get_content())
        self.assertIn('Welcome, Sam!', msg.get_body(('html',)).get_content())
        self.assertIn('href="https://example.test/#reset=SECRET"', msg.get_body(('html',)).get_content())

    def test_outage_preserves_security_message(self):
        msg = EmailMessage()
        msg['Subject'] = 'Reset'
        msg.set_content('Reset within 30 minutes')
        original = msg.as_bytes()
        with patch('web.notifications.personal_intro', side_effect=RuntimeError):
            notifications.personalize(msg, {})
        self.assertEqual(msg.as_bytes(), original)

    def test_fresh_generation_context_and_timeout(self):
        response = {'output':[{'content':[{'type':'output_text','text':'Hi Sam, welcome aboard.'}]}]}
        with patch('web.notifications.radar.request_api', return_value=response) as api:
            for _ in range(2):
                notifications.personal_intro({'recipient_name':'Sam'}, {'OPENAI_API_KEY':'test'})
        self.assertNotEqual(api.call_args_list[0].args[0]['input'], api.call_args_list[1].args[0]['input'])
        self.assertEqual(api.call_args.kwargs['timeout'], 30)

if __name__ == '__main__':
    main()
