import os, tempfile, unittest
from pathlib import Path
os.environ['EXILE_LOCAL_DATA']=tempfile.mkdtemp(prefix='exile-account-test-')
from fastapi.testclient import TestClient
import account_server as a
class TestAccount(unittest.TestCase):
    def test_import(self):
        headers={'host':a.HOST,'x-exile-local':'1'}
        with TestClient(a.app,base_url='http://'+a.HOST,headers=headers) as c:
            def data(i,account='Fixture#0000'):
                return {'account':account,'league':'TestLeague','confirmed':True,'payload':{'result':[{'item_id':i,'time':'2026-12-01T10:00:00Z','price':{'amount':'45','currency':'divine'},'item':{'name':'Fixture item','typeLine':'Belt','account':'do-not-store'}}]}}
            self.assertEqual(c.post('/api/preview',json=data('a')).json()['count'],1)
            first=c.post('/api/import',json=data('a')).json()
            self.assertTrue(first['result']['baseline'])
            self.assertEqual(len(first['alerts']),0)
            next=c.post('/api/import',json=data('b')).json()
            self.assertEqual(len(next['alerts']),1)
            self.assertEqual(c.post('/api/import',json=data('b')).json()['result']['added'],0)
            state=c.get('/api/state',params={'account':'Fixture#0000','league':'TestLeague'}).json()
            self.assertEqual(state['stats']['count'],2)
            self.assertNotIn('account',state['sales'][0]['item'])
            self.assertTrue(c.post('/api/import',json=data('a','Other#0000')).json()['result']['baseline'])
            c.post('/api/prefs',json={'account':'Fixture#0000','league':'TestLeague','enabled':True,'currency':'divine','minimum':'50'})
            self.assertEqual(len(c.post('/api/import',json=data('c')).json()['alerts']),0)
            self.assertEqual(c.post('/api/import',json={**data('d'),'confirmed':False}).status_code,422)
            self.assertEqual(c.post('/api/import',json=data('d'),headers={'x-exile-local':'0'}).status_code,403)
if __name__=='__main__':unittest.main()
