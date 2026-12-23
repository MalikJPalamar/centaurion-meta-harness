"""#25 role graph integrated with #26 egress. Fictional TLS/Unix only; no provider."""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import socketserver
import sqlite3
import ssl
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler

def load(name, path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module)
    return module
s=load('legacy_stage','/fixture/probe.py');ipc=s.ipc
h=load('hardened','/fixture/hardened.py')
# Owner fixture builder is the same exact invented witness exercised by the mock-only tests.
t=load('fixture_builder','/fixture/test_hardened.py')
need=ipc.need
ROLES=('controller','observer')
POINTS=('reserved','connected','handshake','before-write','during-handshake','after-write')
LOSS=tuple(role+'-'+point for role in ROLES for point in POINTS)
CASES=('native-json','native-sse','race','egress-race','bad-json','bad-sse','bad-tool','bad-framing')+LOSS
EVENT=t.event()

def plan_paths(case):
    need(case in CASES,'unknown owner case')
    return [Path('/plans')/(case+'.'+suffix) for suffix in ('plan','source','pins')]

def owner(case):
    raw,source=t.fixture(case)
    pins=h.canonical({'owner':h.digest(raw),'source':h.digest(source)})
    for path,value in zip(plan_paths(case),(raw,source,pins)):
        with path.open('xb') as f:f.write(value);f.flush();os.fsync(f.fileno())
    print('owner fixed fictional source and immutable plan',case,flush=True)

def bound(case):
    need(os.statvfs('/plans').f_flag & os.ST_RDONLY,'plans not read-only')
    paths=plan_paths(case)
    raws=[ipc.Path(p).read_bytes() for p in paths]
    need(all(len(x)<=h.MAX for x in raws),'unbounded plan')
    pins=h.decode(raws[2]);need(set(pins)=={'owner','source'},'unknown pins')
    plan=h.load_plan(raws[0],owner_digest=pins['owner'],source=raws[1],source_digest=pins['source'],now=int(time.time()))
    # Exact source digest appears in the actual compiled SDK prompt, not just a receipt label.
    ipc.PROMPT=h.decode(plan.body)['contents'][0]['parts'][0]['text'];ipc.FIXTURE=ipc.PROMPT
    ipc.EXPECTED={p:ipc.canonical(ipc.request(p)) for p in ipc.PLANS}
    return plan

def initialize():
    for root in ('/state','/egress-state'):
        private=Path(root)/'private';private.mkdir(mode=0o700)
        h.initialize(private/'spent.sqlite')
    print('separate broker and egress durable stores provisioned',flush=True)

def gate(case,point):
    target=case.split('-',1)[1] if case in LOSS else None
    if target!=point:return
    print('phase-reached '+case,flush=True)
    deadline=time.monotonic()+6
    while not Path('/gates/release').exists():
        need(time.monotonic()<deadline,'gate timeout')
        time.sleep(.01)

def release():
    Path('/gates/release').write_text('fictional-supervisor-release')
    print('released',flush=True)

def envelope(case,plan):return h.canonical({'case':case,'binding':plan.binding})

def egress(case):
    plan=bound(case)
    need(not Path('/state/private/spent.sqlite').exists(),'egress sees broker state')
    healthy=h.health_files('/control')
    def admit(raw):return case if raw==envelope(case,plan) else None
    def dispatch(_case,raw):
        try:
            result=h.transmit(plan,journal='/egress-state/private/spent.sqlite',unix_socket='/tls/good.sock',
                              ca_file='/trust/ca.pem',healthy=healthy,phase=lambda point:gate(case,point),
                              operation_timeout=8)
            need(result==ipc.TEXT,'unexpected normalized text')
            return ipc.canonical(EVENT).decode()
        except h.Denied:
            print(json.dumps({'denied':case,'controller_healthy':healthy_role('controller'),
                              'observer_healthy':healthy_role('observer')},sort_keys=True),flush=True)
            return 'denied-egress'
    with ipc.Server('/egress/relay.sock',dispatch,admit) as server:
        print('egress-ready',flush=True);server.serve_forever()

def healthy_role(role):
    return s.lease(role)

def broker(case):
    plan=bound(case)
    need(not Path('/egress-state/private/spent.sqlite').exists(),'broker sees egress state')
    def dispatch(kind,raw):
        if kind!='text':return 'denied-plan'
        try:
            h.reserve('/state/private/spent.sqlite',plan)
            return ipc.send('/egress/relay.sock',envelope(case,plan))
        except (h.Denied,OSError):return 'denied-broker'
    with ipc.Server('/relay/broker.sock',dispatch,ipc.native_admit) as server:
        print('broker-ready',flush=True);server.serve_forever()

class MockHTTP(BaseHTTPRequestHandler):
    def log_message(self,*_):pass
    def do_POST(self):
        try:
            plan=self.server.plan;case=self.server.case
            need(self.path==h.PATH and self.headers.get('Host')==h.HOST,'wrong route')
            need(set(k.lower() for k in self.headers)=={'host','content-type','content-length','connection'},'unknown headers')
            need(self.headers.get('Content-Length')==str(len(plan.body)),'wrong length')
            body=self.rfile.read(len(plan.body));need(body==plan.body,'wrong approved source bytes')
            with ipc.db('/effects/effects.sqlite') as db:db.execute('INSERT INTO effects VALUES (?,?)',(case,h.digest(body)))
            out=t.message()
            if case=='native-sse':out=t.message(b'data: '+h.canonical(EVENT)+b'\n\n',kind='text/event-stream',chunked=True)
            elif case=='bad-json':out=t.message(b'{"x":1,"x":2}')
            elif case=='bad-sse':out=t.message(b'data: {}',kind='text/event-stream')
            elif case=='bad-tool':
                event=t.event();event['candidates'][0]['content']['parts']=[{'functionCall':{'name':'run_command'}}]
                out=t.message(h.canonical(event))
            elif case=='bad-framing':out=t.message(extra=b'Transfer-Encoding: chunked\r\n')
            self.wfile.write(out)
            self.close_connection=True
        except (OSError,ValueError,ipc.ProbeError):self.close_connection=True

class UnixTLS(socketserver.ThreadingUnixStreamServer):
    daemon_threads=True
    def __init__(self,case,plan):
        self.case,self.plan=case,plan
        self.ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);self.ctx.minimum_version=ssl.TLSVersion.TLSv1_2
        self.ctx.load_cert_chain('/certs/trusted.pem','/certs/trusted.key')
        super().__init__('/tls/good.sock',MockHTTP);os.chmod('/tls/good.sock',0o660)
    def get_request(self):
        raw,addr=super().get_request();raw.settimeout(5)
        try:
            gate(self.case,'during-handshake')
            return self.ctx.wrap_socket(raw,server_side=True),addr
        except (OSError,ipc.ProbeError):raw.close();raise

def mock(case):
    plan=bound(case)
    with ipc.db('/effects/effects.sqlite') as db:db.execute('CREATE TABLE IF NOT EXISTS effects(run TEXT,digest TEXT)')
    with UnixTLS(case,plan) as server:
        print('mock-ready',flush=True);server.serve_forever()

async def native(case):
    plan=bound(case)
    need(not Path('/egress/relay.sock').exists() and not Path('/state/private/spent.sqlite').exists()
         and not Path('/egress-state/private/spent.sqlite').exists(),'SDK excessive authority')
    shim=ipc.Shim('text');thread=threading.Thread(target=shim.serve_forever,daemon=True);thread.start()
    result='';error=None;tools=-1;nested=True
    try:
        with tempfile.TemporaryDirectory(dir='/tmp') as root:
            root=Path(root);(root/'app').mkdir();(root/'sessions').mkdir()
            cfg=ipc.configure(root,shim.server_port)
            async with ipc.Agent(cfg) as agent:
                try:result=await (await agent.chat(ipc.PROMPT)).text()
                except Exception as exc:error=type(exc).__name__
                finally:
                    history=agent.conversation.history
                    tools=sum(len(step.tool_calls or []) for step in history)
                    nested=any(bool(step.parent_trajectory_id) for step in history)
    finally:shim.shutdown();shim.server_close();thread.join(timeout=2)
    need(len(shim.calls)==1 and len(shim.receipts)==1 and tools==0 and not nested,'native boundary failed')
    need(result.strip()==ipc.TEXT and error is None,'compiled SDK did not complete source-bound fixture')
    print(json.dumps({'compiled_sdk':True,'case':case,'requests':1,'tool_calls':tools,'nested':nested,
                      'source_bound':True,'native_credit':False},sort_keys=True),flush=True)

def client(case):
    plan=bound(case)
    if case.startswith('native-'):asyncio.run(native(case));return
    if case in ('race','egress-race'):
        route='/egress/relay.sock' if case=='egress-race' else '/relay/broker.sock'
        def one(index):
            raw=envelope(case,plan) if case=='egress-race' else ipc.session_envelope(str(index+1))
            return ipc.send(route,raw)
        with ThreadPoolExecutor(max_workers=8) as pool:answers=list(pool.map(one,range(8)))
        need(sum(not a.startswith('denied-') for a in answers)==1,'one-shot race')
        print('race-one-winner '+case,flush=True);return
    result=ipc.send('/relay/broker.sock',ipc.session_envelope('1'))
    need(result.startswith('denied-'),'failure unexpectedly admitted')
    print('client-denied '+case,flush=True)

def audit(case):
    plan=bound(case)
    with sqlite3.connect('file:/effects/effects.sqlite?mode=ro',uri=True) as db:
        rows=db.execute('SELECT run,digest FROM effects').fetchall()
    with sqlite3.connect('file:/egress-state/private/spent.sqlite?mode=ro',uri=True) as db:
        spent=db.execute('SELECT run,binding FROM spent').fetchall()
    with sqlite3.connect('file:/state/private/spent.sqlite?mode=ro',uri=True) as db:
        broker_spent=db.execute('SELECT run,binding FROM spent').fetchall()
    want=0 if case in LOSS and not case.endswith('after-write') else 1
    need(rows==([(case,h.digest(plan.body))] if want else []),'wrong independent receive ledger')
    need(spent==[(case,plan.binding)],'egress reserve absent or duplicated')
    need(broker_spent==([] if case=='egress-race' else [(case,plan.binding)]),'broker reserve mismatch')
    print(json.dumps({'case':case,'tls_receives':len(rows),'egress_spent':1,'broker_spent':len(broker_spent),
                      'extra_replay_receives':0,'provider_calls':0,'qualification':False},sort_keys=True),flush=True)

if __name__=='__main__':
    ipc.check_boundary()
    mode=sys.argv[1];case=sys.argv[2] if len(sys.argv)>2 else None
    if mode=='owner':owner(case)
    elif mode=='initialize':initialize()
    elif mode=='certs':s.tls_material()
    elif mode=='heartbeat':s.heartbeat(case)
    elif mode=='release':release()
    elif mode=='mock':mock(case)
    elif mode=='egress':egress(case)
    elif mode=='broker':broker(case)
    elif mode=='client':client(case)
    elif mode=='replay':
        plan=bound(case)
        need(ipc.send('/egress/relay.sock',envelope(case,plan))=='denied-egress','egress replay admitted')
        print('independent egress replay denied',flush=True)
    elif mode=='audit':audit(case)
    else:raise RuntimeError('unknown fixture role')
