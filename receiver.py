"""Local Slack-compatible payload validator and fault-injection receiver."""
import json, time, threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
LOG = Path(__file__).with_name('delivery_receipts.jsonl')
mode = 'ok'
lock = threading.Lock()
def valid(p):
    if not isinstance(p, dict) or set(p) != {'text','blocks'}: return False
    b=p['blocks']
    return isinstance(p['text'],str) and isinstance(b,list) and len(b)==3 and all(isinstance(x,dict) for x in b) and b[0]=={'type':'header','text':{'type':'plain_text','text':'Transaction successful'}} and b[1].get('type')=='section' and isinstance(b[1].get('fields'),list) and len(b[1]['fields'])==5 and all(isinstance(f,dict) and f.get('type')=='plain_text' and isinstance(f.get('text'),str) for f in b[1]['fields']) and b[2]=={'type':'context','elements':[{'type':'plain_text','text':'Global AI Services India | Transaction monitor'}]}
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,code,data,headers=None):
        body=json.dumps(data).encode(); self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(body)))
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers()
        try: self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError): pass
    def do_GET(self):
        if self.path=='/health': return self.reply(200,{'status':'ok'})
        if self.path=='/receipts':
            with lock: rows=[json.loads(x) for x in LOG.read_text().splitlines()] if LOG.exists() else []
            return self.reply(200,rows)
        self.reply(404,{'error':'not_found'})
    def do_POST(self):
        global mode
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=16384: raise ValueError()
            p=json.loads(self.rfile.read(n))
        except (ValueError,UnicodeError): return self.reply(400,{'error':'invalid_json'})
        if self.path=='/control':
            if not isinstance(p,dict) or p.get('mode') not in ('ok','rate_limit','failure','timeout'): return self.reply(400,{'error':'invalid_mode'})
            mode=p['mode']; return self.reply(200,{'mode':mode})
        if self.path!='/notify': return self.reply(404,{'error':'not_found'})
        if not valid(p): return self.reply(400,{'error':'invalid_blocks'})
        current=mode
        if current=='rate_limit': return self.reply(429,{'error':'rate_limited'},{'Retry-After':'1'})
        if current=='failure': return self.reply(500,{'error':'receiver_failure'})
        if current=='timeout':
            time.sleep(3); return self.reply(504,{'error':'timeout'})
        with lock:
            receipt={'received_at':datetime.now(timezone.utc).isoformat(),'payload':p}
            with LOG.open('a',encoding='utf-8') as f: f.write(json.dumps(receipt)+'\n')
        self.reply(200,{'accepted':True,'received_at':receipt['received_at']})
if __name__=='__main__': ThreadingHTTPServer(('127.0.0.1',8766),Handler).serve_forever()
