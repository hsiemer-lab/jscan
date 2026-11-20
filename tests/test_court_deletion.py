from io import BytesIO
from tests.test_court_invitations import Invitations
from web.auth import AuthError

class CourtDeletion(Invitations):
    def test_admin_deletion_and_cascades(self):
        invite=self.call(self.buddy,'invite-customer',{'name':'Customer','email':'delete@example.test'})
        uid=invite['id']
        self.call(self.buddy,'court',{'member':uid,'name':'Court A','location':'Town'})
        self.call(self.buddy,'court',{'member':uid,'name':'Court B','location':'Town'})
        with self.store.connect() as db:
            court=db.execute('SELECT id FROM customer_courts WHERE member=? ORDER BY name',(uid,)).fetchone()[0]
            db.execute('INSERT INTO court_files VALUES (?,?,?,?,?)',('file',court,'file.pdf','application/pdf',b'pdf'))
        for actor in (self.buddy,self.other,{'id':uid,'role':'court'}):
            for action,id,name in [('delete-member',uid,'Customer'),('delete-court',court,'Court A')]:
                with self.assertRaises(AuthError):self.call(actor,action,{'id':id,'confirmation':name})
        with self.assertRaises(AuthError):self.call(self.admin,'delete-court',{'id':court,'confirmation':'wrong'})
        self.call(self.admin,'delete-court',{'id':court,'confirmation':'Court A'})
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM court_files').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM customer_courts WHERE member=?',(uid,)).fetchone()[0],1)
            db.execute('INSERT INTO court_mail(id,member,subject,body) VALUES (?,?,?,?)',('mail',uid,'Subject','Body'))
            db.execute('INSERT INTO mail_outbox(id,kind,user_id) VALUES (?,?,?)',(123,'reset',uid))
            self.store.new_session(db,uid,'full')
        self.call(self.admin,'delete-member',{'id':uid,'confirmation':'Customer'})
        with self.store.connect() as db:
            for table,column in [('users','id'),('court_members','user_id'),('customer_courts','member'),('court_mail','member'),('password_resets','user_id'),('mail_outbox','user_id'),('sessions','user_id')]:
                self.assertEqual(db.execute(f'SELECT COUNT(*) FROM {table} WHERE {column}=?',(uid,)).fetchone()[0],0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM users').fetchone()[0],3)
