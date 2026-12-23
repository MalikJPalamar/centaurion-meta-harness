"""Offline production-shaped relay staging. TLS over Unix IPC only, no DNS/internet."""
import importlib.util
import datetime
import hashlib
import json
import os
import socket
import socketserver
import ssl
import http.client
import threading
import time
import sqlite3
import sys
import stat
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

# The exact reviewed #24 fixture is included unchanged. No ambient imports.
spec=importlib.util.spec_from_file_location("reviewed_ipc","/fixture/reviewed-ipc.py")
ipc=importlib.util.module_from_spec(spec);spec.loader.exec_module(ipc)
need=ipc.need;sha=ipc.sha;canon=ipc.canonical;send=ipc.send;db=ipc.db
HOST="fixture.invalid";PATH="/v1beta/models/gemini-4-hydrogen:streamGenerateContent?alt=sse"
ENDPOINT="https://"+HOST+PATH
AUTH="Bearer fictional-fixture-auth-not-a-secret"
BODY=ipc.request("text")["payload"];BODY_BYTES=canon(BODY);BODY_SHA=sha(BODY_BYTES)
RUNS=("native","race","db-fault","controller","observer","crash","response-lost","timeout","redirect","tls-host","tls-cert","egress-negative")
LEASE_NS=1_000_000_000
EVENT={"candidates":[{"content":{"role":"model","parts":[{"text":ipc.TEXT}]},"finishReason":"STOP","index":0}],
       "usageMetadata":{"promptTokenCount":1,"candidatesTokenCount":1,"totalTokenCount":2},"modelVersion":"fictional-loopback"}

def owner():
    plans={r:{"run":r,"endpoint":ENDPOINT,"body_digest":BODY_SHA,"auth_mode":"fictional-only","fixture_digest":sha(ipc.PROMPT.encode())} for r in RUNS}
    path=Path("/plans/plans.json")
    with path.open("xb") as f: f.write(canon(plans));f.flush();os.fsync(f.fileno())
    print("owner immutable fixture plans loaded",len(plans))
def readplans():
    need(os.statvfs("/plans").f_flag & os.ST_RDONLY,"plan must be read only")
    p=json.loads(Path("/plans/plans.json").read_bytes(),object_pairs_hook=ipc.unique)
    need(set(p)==set(RUNS),"unexpected plans")
    for r in RUNS:
        need(p[r]=={"run":r,"endpoint":ENDPOINT,"body_digest":BODY_SHA,"auth_mode":"fictional-only","fixture_digest":sha(ipc.PROMPT.encode())},"plan mismatch")
    return p
def heartbeat(role):
    need(role in ("controller","observer"),"unknown heartbeat")
    p=Path("/control")/role
    while True:
        t=Path("/control")/(role+".tmp")
        t.write_text(str(time.monotonic_ns()))
        t.replace(p)
        print(role+"-ready",flush=True) if not getattr(heartbeat,"ready",False) else None
        heartbeat.ready=True
        time.sleep(.1)
def lease(role):
    try:
        now=time.monotonic_ns()
        value=(Path("/control")/role).read_text()
        if not value.isascii() or not value.isdecimal() or len(value)>20:return False
        return 0<=now-int(value)<=LEASE_NS
    except (OSError,ValueError):return False
def tls_material():
    for name in ("trusted","rogue"):
        cakey=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        now=datetime.datetime.now(datetime.timezone.utc)
        ca_name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"Fictional CA "+name)])
        ca=x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(cakey.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(minutes=1)).not_valid_after(now+datetime.timedelta(hours=1)).add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True).sign(cakey,hashes.SHA256())
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        cert=x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,HOST)])).issuer_name(ca_name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(minutes=1)).not_valid_after(now+datetime.timedelta(hours=1)).add_extension(x509.SubjectAlternativeName([x509.DNSName(HOST)]),critical=False).add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True).sign(cakey,hashes.SHA256())
        (Path("/certs")/(name+".pem")).write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        pk=Path("/certs")/(name+".key");pk.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()));pk.chmod(0o600)
        if name=="trusted": (Path("/trust")/"ca.pem").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    print("generated isolated local fake CA and certificates")
class UnixTLS(socketserver.ThreadingUnixStreamServer):
    daemon_threads=True
    def __init__(self,path,kind):
        self.ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);self.ctx.minimum_version=ssl.TLSVersion.TLSv1_2
        self.ctx.load_cert_chain("/certs/"+kind+".pem","/certs/"+kind+".key")
        p=Path(path)
        if p.exists():need(stat.S_ISSOCK(p.lstat().st_mode),"unexpected socket path");p.unlink()
        super().__init__(path,MockHTTP);os.chmod(path,0o660)
    def get_request(self):
        raw,addr=super().get_request();raw.settimeout(2)
        try:return self.ctx.wrap_socket(raw,server_side=True),addr
        except (ssl.SSLError,OSError):raw.close();raise
class MockHTTP(BaseHTTPRequestHandler):
    def log_message(self,*_):pass
    def do_GET(self):self.send_error(403)
    def do_POST(self):
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 1<=n<=16384:raise ValueError()
            raw=self.rfile.read(n);run=self.headers.get("X-Fixture-Run")
            if self.path!=PATH or self.headers.get("Host")!=HOST or self.headers.get("Authorization")!=AUTH or run not in RUNS or raw!=BODY_BYTES:
                self.send_error(403);return
            with db("/effects/effects.sqlite") as c:c.execute("INSERT INTO effects VALUES (?,?)",(run,sha(raw)))
            if run=="response-lost":
                self.close_connection=True;return
            if run=="timeout":time.sleep(2)
            if run=="redirect":
                self.send_response(302);self.send_header("Location","https://alternate.fixture.invalid/");self.send_header("Content-Length","0");self.end_headers();return
            out=canon(EVENT);self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(out)));self.end_headers();self.wfile.write(out)
        except (ValueError,OSError,sqlite3.Error):
            try:self.send_error(403)
            except OSError:pass
def run_mock():
    with db("/effects/effects.sqlite") as c:c.execute("CREATE TABLE IF NOT EXISTS effects(run TEXT NOT NULL,digest TEXT NOT NULL)")
    good=UnixTLS("/tls/good.sock","trusted");bad=UnixTLS("/tls/bad.sock","rogue")
    t=threading.Thread(target=bad.serve_forever,daemon=True);t.start();print("mock-ready",flush=True)
    good.serve_forever()
def egress_envelope(run):
    return {"run":run,"endpoint":ENDPOINT,"path":PATH,"body":BODY,"body_digest":BODY_SHA,"auth_mode":"fictional-only"}
def expected_egress(run):return canon(egress_envelope(run))
def egress_admit(raw):
    try:
        v=json.loads(raw,object_pairs_hook=ipc.unique)
        r=v.get("run") if isinstance(v,dict) else None
        return r if r in RUNS and raw==expected_egress(r) and v==egress_envelope(r) else None
    except (ValueError,TypeError,RecursionError):return None
def tls_send(run):
    # All network sockets here are Unix domain only; fake TLS SNI is never resolved.
    ctx=ssl.create_default_context(cafile="/trust/ca.pem");ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    need(ctx.check_hostname and ctx.verify_mode==ssl.CERT_REQUIRED,"TLS verification missing")
    path="/tls/bad.sock" if run=="tls-cert" else "/tls/good.sock"
    name="wrong.fixture.invalid" if run=="tls-host" else HOST
    try:
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as raw:
            raw.settimeout(.75);raw.connect(path)
            with ctx.wrap_socket(raw,server_hostname=name) as sock:
                # The only request comes from immutable, locally preplanned bytes; no redirect/retry.
                head=("POST "+PATH+" HTTP/1.1\r\nHost: "+HOST+"\r\nAuthorization: "+AUTH+"\r\nX-Fixture-Run: "+run+"\r\nContent-Type: application/json\r\nContent-Length: "+str(len(BODY_BYTES))+"\r\nConnection: close\r\n\r\n").encode("ascii")
                sock.sendall(head+BODY_BYTES)
                resp=http.client.HTTPResponse(sock);resp.begin()
                if resp.status!=200:return "denied-http-status"
                length=resp.getheader("Content-Length")
                if not length or not length.isascii() or not length.isdecimal() or not 1<=int(length)<=8192:return "denied-output-bound"
                if resp.getheader("Content-Type")!="application/json":return "denied-output-type"
                out=resp.read(int(length)+1)
                if len(out)!=int(length) or out!=canon(EVENT):return "denied-output-shape"
                return out.decode()
    except ssl.SSLCertVerificationError:return "denied-tls"
    except (OSError,http.client.HTTPException,ValueError):return "denied-transport"
def run_egress():
    plans=readplans()
    need(not Path("/certs/trusted.key").exists() and not Path("/state/permits.sqlite").exists(),"egress has excessive authority")
    def dispatch(run,raw):
        if not lease("controller"):return "denied-controller"
        if not lease("observer"):return "denied-observer"
        if plans[run]["body_digest"]!=BODY_SHA:return "denied-plan"
        return tls_send(run)
    with ipc.Server("/egress/relay.sock",dispatch,egress_admit) as s:print("egress-ready",flush=True);s.serve_forever()
def run_broker(run):
    plans=readplans();need(run in plans,"unknown owner run")
    ready=True
    try:
        with db("/state/permits.sqlite") as c:c.execute("CREATE TABLE IF NOT EXISTS consumed(run TEXT PRIMARY KEY,digest TEXT NOT NULL)")
    except sqlite3.Error:ready=False
    def dispatch(plan,raw):
        if plan!="text":return "denied-plan"
        if not lease("controller"):return "denied-controller"
        if not lease("observer"):return "denied-observer"
        if not ready:return "denied-storage"
        try:
            with db("/state/permits.sqlite") as c:
                c.execute("BEGIN IMMEDIATE")
                if c.execute("SELECT digest FROM consumed WHERE run=?",(run,)).fetchone():return "denied-replay"
                c.execute("INSERT INTO consumed VALUES (?,?)",(run,BODY_SHA));c.commit()
        except sqlite3.Error:return "denied-storage"
        if run=="crash":os._exit(79)
        if not lease("controller") or not lease("observer"):return "denied-lease"
        try:return send("/egress/relay.sock",expected_egress(run))
        except OSError:return "denied-transport"
    with ipc.Server("/relay/broker.sock",dispatch,ipc.native_admit) as s:print("broker-ready",flush=True);s.serve_forever()

def client(case):
    if case=="native":
        need(not Path("/egress/relay.sock").exists() and not Path("/trust/ca.pem").exists() and not Path("/certs/trusted.key").exists(),"SDK excessive authority")
        ipc.client("text");return
    if case=="egress-negative":
        # Separate diagnostic role, never mounted into SDK worker.
        base=egress_envelope("egress-negative")
        mutations=[{**base,"endpoint":"https://alternate.fixture.invalid/"},{**base,"path":"/alternate"},
                   {**base,"body":{**BODY,"unknown":True}},{**base,"body_digest":"bad"},
                   {**base,"auth_mode":"other"},{**base,"unknown":True}]
        for x in mutations:need(send("/egress/relay.sock",canon(x))=="denied-shape","egress admitted unauthorized variant")
        print("egress-exact-endpoint-path-body-auth-denials",len(mutations));return
    path="/relay/broker.sock";raw=ipc.session_envelope("1")
    if case=="race":
        with ThreadPoolExecutor(max_workers=8) as pool:
            got=list(pool.map(lambda i:send(path,ipc.session_envelope(str(i+1))),range(8)))
        need(got.count(canon(EVENT).decode())==1 and got.count("denied-replay")==7,"first-use race")
        print("fresh-first-use-concurrency",8);return
    if case=="crash":
        try:result=send(path,raw)
        except OSError:result=""
        need(not result,"crash did not sever response");print("durable-crash-before-send");return
    expected={"db-fault":"denied-storage","controller":"denied-controller","observer":"denied-observer",
              "response-lost":"denied-transport","timeout":"denied-transport","redirect":"denied-http-status",
              "tls-host":"denied-tls","tls-cert":"denied-tls","replay":"denied-replay"}[case]
    need(send(path,raw)==expected,"unexpected denial")
    print(case,expected)
def audit():
    with sqlite3.connect("file:/effects/effects.sqlite?mode=ro",uri=True) as c:
        actual=c.execute("SELECT run,digest FROM effects ORDER BY run").fetchall()
    with sqlite3.connect("file:/state/permits.sqlite?mode=ro",uri=True) as c:
        consumed=c.execute("SELECT run,digest FROM consumed ORDER BY run").fetchall()
    want=sorted(("native","race","response-lost","timeout","redirect"))
    need(actual==[(r,BODY_SHA) for r in want],"independent TLS receive counts wrong")
    expected=sorted(("native","race","response-lost","timeout","redirect","tls-host","tls-cert","crash"))
    need(consumed==[(r,BODY_SHA) for r in expected],"durable consume counts wrong")
    print(json.dumps({"actual_mock_tls_exact_receives":len(actual),"durable_consumed":len(consumed),
                      "crash_effects":0,"lost_response_effects":1,"timeout_after_receive_effects":1,
                      "redirect_receive":1,"alternate_followed":0,"invalid_tls_effects":0,
                      "db_controller_observer_denials_effects":0,"replay_extra_effects":0},sort_keys=True))
if __name__=="__main__":
    ipc.check_boundary()
    mode=sys.argv[1]
    if mode=="owner":owner()
    elif mode=="certs":tls_material()
    elif mode=="heartbeat":heartbeat(sys.argv[2])
    elif mode=="mock":run_mock()
    elif mode=="egress":run_egress()
    elif mode=="broker":run_broker(sys.argv[2])
    elif mode=="client":client(sys.argv[2])
    elif mode=="audit":audit()
    else:raise RuntimeError("unknown fixture role")
