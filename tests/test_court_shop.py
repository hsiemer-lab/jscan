from unittest import TestCase, main
from web.courts import estimate
from web.auth import AuthError
from web.notifications import court_env, configured

class ShopQuantities(TestCase):
    def calc(self, product='hp-sport-linemarking-11', variant='RAL 9001 White', pack=2.3, **kwargs):
        return estimate(dict(product=product, variant=variant, pack=pack, **kwargs))

    def test_lines_width_and_rounding(self):
        result=self.calc(mode='lines', length=120, width=5)
        self.assertEqual(result['litresMax'],1)
        self.assertEqual(result['quantity'],1)
        self.assertEqual(self.calc(mode='lines',length=120,width=10)['litresMax'],2)
        self.assertEqual(self.calc(mode='lines',length=600,width=5)['quantity'],3)

    def test_area_range(self):
        result=self.calc(mode='area',area=48,coats=1)
        self.assertEqual((result['litresMin'], result['litresMax'], result['quantity']), (6,8,4))

    def test_hp800_exact_boundary_and_two_coats(self):
        self.assertEqual(self.calc('hp800-sport','Matt',4.95,mode='area',area=49.5,coats=1)['quantity'],1)
        self.assertEqual(self.calc('hp800-sport','Matt',24.2,mode='area',area=242,coats=2)['quantity'],2)

    def test_primer_variants_and_coats(self):
        self.assertEqual(self.calc('wb-primer-11','Clear',2.5,mode='area',area=20,coats=1)['quantity'],1)
        self.assertEqual(self.calc('wb-primer-11','White',5,mode='area',area=41,coats=2)['quantity'],3)
        for variant,pack,coats in [('White',2.5,1),('Nordic',2.5,1),('Clear',5,2)]:
            with self.assertRaises(AuthError):
                self.calc('wb-primer-11',variant,pack,mode='area',area=20,coats=coats)

    def test_invalid_inputs(self):
        for area in [0,-1,'NaN','Infinity',True,'not a number']:
            with self.assertRaises(AuthError):self.calc(mode='area',area=area,coats=1)
        with self.assertRaises(AuthError): self.calc(mode='manual',quantity=1.5)
        with self.assertRaises(AuthError): self.calc(mode='manual',quantity=1000)
        with self.assertRaises(AuthError): self.calc(variant='Nordic',mode='manual',quantity=1)
        with self.assertRaises(AuthError): estimate({'product':[]})

    def test_mailbox_isolation(self):
        general={'SMTP_USER':'siemer@sposearch.de','SMTP_PASSWORD':'old-secret','HALLENRADAR_WEB_ORIGIN':'https://example.test'}
        self.assertFalse(configured(court_env(general)))
        routed=court_env({**general,'COURT_SMTP_PASSWORD':'new-secret'})
        self.assertTrue(configured(routed))
        self.assertEqual(routed['SMTP_FROM'],'courtbuddy@sposearch.de')
        self.assertEqual(routed['SMTP_PASSWORD'],'new-secret')
        self.assertEqual(general['SMTP_PASSWORD'],'old-secret')

if __name__=='__main__':main()
