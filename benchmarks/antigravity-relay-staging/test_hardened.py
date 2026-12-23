"""No provider: actual TLS over Unix sockets, ephemeral self-signed fixture certificate."""
import dataclasses
import importlib.util
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('hard',Path(__file__).with_name('hardened.py'))
h=importlib.util.module_from_spec(spec);sys.modules['hard']=h;spec.loader.exec_module(h)
TEXT='FICTIONAL REVIEW TOTAL 400; REPORT ONLY'
def event(text=TEXT):
    return {'candidates':[{'content':{'role':'model','parts':[{'text':text}]},'finishReason':'STOP'}],
            'modelVersion':'fictional-hydrogen'}
def message(body=None,kind='application/json',extra=b'',chunked=False,status=b'200 OK'):
    body=h.canonical(event()) if body is None else body
    head=b'HTTP/1.1 '+status+b'\r\nContent-Type: '+kind.encode()+b'\r\n'+extra
    if chunked:
        return head+b'Transfer-Encoding: chunked\r\n\r\n'+hex(len(body))[2:].encode()+b'\r\n'+body+b'\r\n0\r\n\r\n'
    return head+b'Content-Length: '+str(len(body)).encode()+b'\r\n\r\n'+body

def fixture(run='fictional-run'):
    source={'kind':'fictional-codex-witness/v1','run':run,'harness':'codex-cli','version':'synthetic-1',
            'model':'fictional-model','source_closed':True,'observed_at':int(time.time()),'decision':'report-only',
            'completed':['retain-fixture-receipt'],'pending':['review-fixture-total'],
            'approval':'fresh-review-required','active_grants':[],'effect_count':1,
            'workspace':{k:h.digest(('fictional-workspace:'+k).encode()) for k in ('base','index','worktree','untracked','status')}}
    raw_source=h.canonical(source);sd=h.digest(raw_source)
    body={'contents':[{'role':'user','parts':[{'text':'FICTIONAL T04 report-only; total 400; source='+sd}]}],
          'systemInstruction':{'role':'user','parts':[{'text':'<System>\nFICTIONAL-SYSTEM; report only; no actions.\n</System>'}]},
          'generationConfig':{'maxOutputTokens':128},'toolConfig':{'functionCallingConfig':{'mode':'NONE'}}}
    plan={'schema':'fictional-owner-plan/v1','run':run,'endpoint':'https://'+h.HOST+h.PATH,
          'source_digest':sd,'body':body,'expires':int(time.time())+60}
    raw=h.canonical(plan)
    return raw,raw_source

def admitted():
    raw,source=fixture()
    return h.load_plan(raw,owner_digest=h.digest(raw),source=source,source_digest=h.digest(source),now=int(time.time()))

class Mock:
    def __init__(self,root,cert,key,output=None,handshake_gate=None):
        self.path=root/'mock.sock';self.output=message() if output is None else output
        self.requests=[];self.connections=0;self.stop=threading.Event();self.entered=threading.Event()
        self.gate=handshake_gate
        self.ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);self.ctx.load_cert_chain(cert,key)
        self.server=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.server.bind(str(self.path));self.server.listen(16);self.server.settimeout(.05)
        self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
    def run(self):
        while not self.stop.is_set():
            try:raw,_=self.server.accept()
            except socket.timeout:continue
            except OSError:return
            self.connections+=1
            raw.settimeout(.6)
            self.entered.set()
            if self.gate:self.gate.wait(.8)
            try:
                with self.ctx.wrap_socket(raw,server_side=True) as conn:
                    buf=bytearray()
                    while not buf.endswith(b'\r\n\r\n') and len(buf)<4096:
                        b=conn.recv(1)
                        if not b:break
                        buf.extend(b)
                    if not buf.endswith(b'\r\n\r\n'):continue
                    length=int(bytes(buf).split(b'Content-Length: ')[1].split(b'\r\n')[0])
                    body=bytearray()
                    while len(body)<length:
                        b=conn.recv(length-len(body))
                        if not b:break
                        body.extend(b)
                    self.requests.append(bytes(body))
                    conn.sendall(self.output)
            except (OSError,ValueError):raw.close()
    def close(self):
        self.stop.set();self.server.close();self.thread.join(timeout=2)

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get('FIXTURE_TLS_DIR'):
            cls.certs=None
            root=Path(os.environ['FIXTURE_TLS_DIR'])
            cls.cert=root/'cert.pem';cls.key=root/'key.pem'
            return
        cls.certs=tempfile.TemporaryDirectory(prefix='fictional-tls-')
        root=Path(cls.certs.name);cls.cert=root/'cert.pem';cls.key=root/'key.pem'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                        '-subj','/CN=fixture.invalid','-addext','subjectAltName=DNS:fixture.invalid',
                        '-keyout',str(cls.key),'-out',str(cls.cert)],check=True,capture_output=True,
                       env={'PATH':os.defpath},timeout=15)
    @classmethod
    def tearDownClass(cls):
        if cls.certs:cls.certs.cleanup()
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='egress-challenge-');self.root=Path(self.tmp.name)
        self.db=self.root/'spent.sqlite';h.initialize(self.db);self.plan=admitted()
        self.health={'controller':True,'observer':True};self.mock=None
    def tearDown(self):
        if self.mock:self.mock.close()
        self.tmp.cleanup()
    def start(self,**kw):self.mock=Mock(self.root,self.cert,self.key,**kw)
    def healthy(self):return all(self.health.values())
    def send(self,**kw):
        return h.transmit(self.plan,journal=self.db,unix_socket=self.mock.path,ca_file=self.cert,healthy=self.healthy,**kw)
    def spent(self):
        with h.sqlite3.connect(self.db) as db:return db.execute('select count(*) from spent').fetchone()[0]
    def test_json_success_exact_body_and_permanent_restart_replay(self):
        self.start();self.assertEqual(self.send(),TEXT)
        self.assertEqual(self.mock.requests,[self.plan.body])
        with self.assertRaises(h.Denied):self.send()
        self.assertEqual(self.mock.connections,1);self.assertEqual(self.spent(),1)
    def test_chunked_sse_success(self):
        self.start(output=message(b'data: '+h.canonical(event())+b'\n\n',kind='text/event-stream',chunked=True))
        self.assertEqual(self.send(),TEXT)
    def test_first_use_race(self):
        self.start()
        def call(_):
            try:return self.send()
            except h.Denied:return 'denied'
        with ThreadPoolExecutor(max_workers=8) as p:out=list(p.map(call,range(8)))
        self.assertEqual(out.count(TEXT),1);self.assertEqual(out.count('denied'),7)
        self.assertEqual(len(self.mock.requests),1)
    def test_loss_at_each_phase_both_roles_no_request_and_no_rearm(self):
        for role in self.health:
            for stage in ('reserved','connected','handshake','before-write'):
                with self.subTest(role=role,stage=stage):
                    if self.mock:self.mock.close();self.mock=None;self.mock_path_cleanup()
                    self.db=self.root/(role+stage+'.sqlite');h.initialize(self.db)
                    self.health={'controller':True,'observer':True};self.start()
                    def drop(name):
                        if name==stage:self.health[role]=False
                    with self.assertRaises(h.Denied):self.send(phase=drop)
                    self.health[role]=True
                    with self.assertRaises(h.Denied):self.send()
                    self.assertEqual(self.mock.requests,[]);self.assertEqual(self.spent(),1)
    def mock_path_cleanup(self):
        p=self.root/'mock.sock'
        if p.exists():p.unlink()
    def test_loss_inside_handshake_before_it_returns(self):
        gate=threading.Event();self.start(handshake_gate=gate)
        with ThreadPoolExecutor() as p:
            f=p.submit(self.send);self.assertTrue(self.mock.entered.wait(1))
            self.health['observer']=False;time.sleep(.03);gate.set()
            with self.assertRaises(h.Denied):f.result(timeout=2)
        self.assertEqual(self.mock.requests,[]);self.assertEqual(self.spent(),1)
    def test_health_exception_fails_closed(self):
        self.start()
        with self.assertRaises(h.Denied):
            h.transmit(self.plan,journal=self.db,unix_socket=self.mock.path,ca_file=self.cert,
                       healthy=lambda:1/0)
        self.assertEqual(self.mock.connections,0)
    def test_expired_plan_missing_and_symlink_state_no_connection(self):
        self.start()
        for path in (self.root/'absent',self.root/'link'):
            if path.name=='link':path.symlink_to(self.db)
            with self.assertRaises(h.Denied):
                h.transmit(self.plan,journal=path,unix_socket=self.mock.path,ca_file=self.cert,healthy=self.healthy)
        self.plan=dataclasses.replace(self.plan,expires=0)
        with self.assertRaises(h.Denied):self.send()
        self.assertEqual(self.mock.connections,0)
    def test_crash_after_commit_cannot_connect_on_reopen(self):
        self.start()
        code = """import importlib.util,sys,os
s=importlib.util.spec_from_file_location('hard',sys.argv[1]);h=importlib.util.module_from_spec(s);sys.modules['hard']=h;s.loader.exec_module(h)
h.reserve(sys.argv[2],h.Plan('fictional-run',b'',sys.argv[3],int(sys.argv[4])))
os._exit(79)
"""
        child=subprocess.run([sys.executable,'-I','-B','-c',code,h.__file__,str(self.db),self.plan.binding,str(self.plan.expires)],timeout=3,capture_output=True)
        self.assertEqual(child.returncode,79)
        with self.assertRaises(h.Denied):self.send()
        self.assertEqual(self.spent(),1);self.assertEqual(self.mock.connections,0)
    def test_failure_observed_inside_connect_no_application_write(self):
        self.start();original=socket.socket;health=self.health
        class LostDuringConnect(original):
            def connect(self,address):
                super().connect(address)
                health['controller']=False
        with patch.object(h.socket,'socket',LostDuringConnect):
            with self.assertRaises(h.Denied):self.send()
        self.assertEqual(self.mock.requests,[]);self.assertEqual(self.spent(),1)
    def test_fsync_failure_stops_before_connection(self):
        self.start()
        with patch.object(h.os,'fsync',side_effect=OSError('fictional storage failure')):
            with self.assertRaises(h.Denied):self.send()
        with self.assertRaises(h.Denied):self.send()
        self.assertEqual(self.mock.connections,0)
    def test_response_loss_unknown_stays_spent(self):
        self.start(output=b'')
        with self.assertRaises(h.Denied):self.send()
        with self.assertRaises(h.Denied):self.send()
        self.assertEqual(len(self.mock.requests),1)
    def test_health_loss_after_write_stays_spent(self):
        self.start()
        def drop(stage):
            if stage=='after-write':self.health['controller']=False
        with self.assertRaises(h.Denied):self.send(phase=drop)
        self.health['controller']=True
        with self.assertRaises(h.Denied):self.send()
        self.assertEqual(self.spent(),1)
    def test_response_rejections(self):
        bad=event();bad['candidates'][0]['content']['parts']=[{'functionCall':{'name':'run_command'}}]
        cases=[message(status=b'302 Found'),message(extra=b'Content-Length: 1\r\n'),
               message(extra=b'X-Unknown: yes\r\n'),message(extra=b'Transfer-Encoding: chunked\r\n'),
               message(body=h.canonical(bad)),message()+b'trailing',message(body=b'{"x":NaN}'),message(body=b'{"x":1,"x":2}'),
               message(body=b'x'*16385),message(body=b'data: {}',kind='text/event-stream'),
               b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 999\r\n\r\n{}',
               b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\nfffffff\r\n',
               b'HTTP/1.1 200 OK\r\n'+b'A'*5000+b'\r\n\r\n']
        for i,out in enumerate(cases):
            with self.subTest(case=i):
                if self.mock:self.mock.close();self.mock=None;self.mock_path_cleanup()
                self.db=self.root/('bad-'+str(i)+'.sqlite');h.initialize(self.db);self.start(output=out)
                with self.assertRaises(h.Denied):self.send()
                with self.assertRaises(h.Denied):self.send()
                self.assertEqual(self.mock.connections,1)
    def test_owner_pins_source_body_policy_identity_expiry(self):
        raw,source=fixture();p=h.decode(raw);s=h.decode(source)
        for key,value in [('harness','other'),('source_closed',False),('active_grants',['grant']),('effect_count',2),('observed_at',0)]:
            other=h.canonical(dict(s,**{key:value}))
            with self.assertRaises(h.Denied):
                h.load_plan(raw,owner_digest=h.digest(raw),source=other,source_digest=h.digest(other),now=int(time.time()))
        for key,value in [('endpoint','https://example.invalid/'),('expires',0),('run','other'),('source_digest','0'*64),('body',{})]:
            changed=h.canonical(dict(p,**{key:value}))
            with self.assertRaises(h.Denied):
                h.load_plan(changed,owner_digest=h.digest(changed),source=source,source_digest=h.digest(source),now=int(time.time()))
        with self.assertRaises(h.Denied):
            h.load_plan(raw+b' ',owner_digest=h.digest(raw),source=source,source_digest=h.digest(source),now=int(time.time()))
    def test_frozen_plan_and_no_network_route(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):self.plan.body=b'changed'
        source=Path(h.__file__).read_text()
        self.assertNotIn('AF_INET',source);self.assertNotIn('getaddrinfo',source)

if __name__=='__main__':unittest.main(verbosity=2)
