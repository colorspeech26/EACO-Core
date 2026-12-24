"""Local read-only demonstration server. Only fixed fixtures; no uploads."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from dashboard_data import get_payload
import argparse,json,threading
ROOT=Path(__file__).resolve().parent
LOCK=threading.Lock()
class Handler(BaseHTTPRequestHandler):
    def send(self,status,data,mime):
        self.send_response(status);self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    def do_GET(self):
        if self.path in ('/','/en','/zh'):
            lang='zh-CN' if self.path=='/zh' else 'en'
            self.send(200,(ROOT/'ui'/f'dashboard.{lang}.html').read_bytes(),'text/html; charset=utf-8')
        elif self.path in ('/api/demo/en','/api/demo/zh'):
            try:
                with LOCK:payload=get_payload(self.path.rsplit('/',1)[1])
                self.send(200,json.dumps(payload,ensure_ascii=False,allow_nan=False).encode(),'application/json; charset=utf-8')
            except Exception:
                self.send(500,b'{"error":"offline_demo_failed"}','application/json')
        else:self.send(404,b'Not found','text/plain')
    def do_POST(self):self.send(405,b'Read-only demo','text/plain')
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--port',type=int,default=8765);a=p.parse_args()
    if not 1024<=a.port<=65535:p.error('port must be 1024-65535')
    s=ThreadingHTTPServer(('127.0.0.1',a.port),Handler)
    print(f'EACO demonstration: http://127.0.0.1:{a.port}/en | http://127.0.0.1:{a.port}/zh',flush=True)
    try:s.serve_forever()
    except KeyboardInterrupt:pass
    finally:s.server_close()
if __name__=='__main__':main()
