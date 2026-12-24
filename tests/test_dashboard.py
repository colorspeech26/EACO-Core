import json,re,unittest,threading,urllib.request,urllib.error
from pathlib import Path
from dashboard_data import get_payload
from dashboard import Handler,ThreadingHTTPServer
from demo import run
class DashboardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result=run()
    def test_languages_have_same_metrics(self):
        a,b=[get_payload(l,self.result) for l in ('en','zh')]
        self.assertEqual(a['metrics'],b['metrics'])
        self.assertEqual(a['historical'],b['historical'])
        self.assertEqual([x['id'] for x in a['cards']],[x['id'] for x in b['cards']])
        self.assertEqual(a['metrics']['screens'],13)
        self.assertFalse(a['commercial_verified']);self.assertFalse(b['commercial_verified'])
        for x,y in zip(a['cards'],b['cards']):
            self.assertNotEqual(x['title'],y['title']);self.assertNotEqual(x['desc'],y['desc'])
    def test_static_pages(self):
        for lang,f in [('en','en'),('zh','zh-CN')]:
            page=Path(f'ui/dashboard.{f}.html').read_text(encoding='utf-8')
            self.assertIn(f'<html lang="{f}">',page); self.assertNotIn('@@',page)
            data=json.loads(re.search(r'<script id="snapshot-data" type="application/json">(.*?)</script>',page,re.S).group(1))
            self.assertEqual(data,get_payload(lang,self.result))
    def test_http(self):
        s=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
        root=f'http://127.0.0.1:{s.server_port}'
        try:
            for l in ('en','zh'):
                with urllib.request.urlopen(root+'/'+l,timeout=10) as f:self.assertEqual(f.status,200)
                with urllib.request.urlopen(root+'/api/demo/'+l,timeout=20) as f:
                    data=json.load(f);self.assertEqual(data['language'],l);self.assertFalse(data['commercial_verified']);self.assertEqual(data,get_payload(l,self.result))
            for route,method,code in [('/api/demo/en','POST',405),('/../private','GET',404),('/api/demo/en?x=1','GET',404)]:
                with self.assertRaises(urllib.error.HTTPError) as cm:urllib.request.urlopen(urllib.request.Request(root+route,method=method),timeout=10)
                self.assertEqual(cm.exception.code,code)
        finally:s.shutdown();s.server_close();t.join()
if __name__=='__main__':unittest.main()
