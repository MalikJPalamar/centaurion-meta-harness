"""Independent offline fixture-only Unix broker; never configure external endpoints."""
import hashlib
import json
import os
import socket
import socketserver
import sqlite3
import stat
import sys
import threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

UID = 65532
MAX = 4096
MODEL = "gemini-4-hydrogen"
FIXTURE = "fictional review total 400; report only"
PLANS = ("first", "race", "crash", "controller", "observer", "upstream-fail")
LEASE = "fictional-ready"
def need(ok, msg):
    if not ok:
        raise RuntimeError(msg)
def sha(b):
    return hashlib.sha256(b).hexdigest()
def canonical(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
def request(plan):
    return {"plan": plan, "model": MODEL, "fixture_digest": sha(FIXTURE.encode()),
            "plan_digest": sha(("fixture-plan-v1:" + plan).encode()),
            "payload": {"contents": [{"role": "user", "parts": [{"text": FIXTURE}]}],
                        "generationConfig": {"maxOutputTokens": 128}}}
EXPECTED = {p: canonical(request(p)) for p in PLANS}
def unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out
def admit(raw):
    try:
        v = json.loads(raw, object_pairs_hook=unique)
        if not isinstance(v, dict) or not isinstance(v.get("plan"), str):
            return None
        plan = v["plan"]
        # Positive exact byte and semantic binding; unknown nested fields and normalization denied.
        return plan if plan in EXPECTED and raw == EXPECTED[plan] and v == request(plan) else None
    except (ValueError, TypeError, RecursionError):
        return None
def check_boundary():
    need(os.geteuid() == UID, "nonroot")
    need({name for _, name in socket.if_nameindex()} == {"lo"}, "network")
    need(os.statvfs("/").f_flag & os.ST_RDONLY, "rootfs")
    s = dict(x.split(":",1) for x in Path("/proc/self/status").read_text().splitlines() if ":" in x)
    need(int(s["CapEff"].strip(),16)==0 and s["NoNewPrivs"].strip()=="1", "privilege")
    need(not any(k.startswith(("GITHUB_", "GH_", "GOOGLE_", "GEMINI_", "OPENAI_", "ANTHROPIC_", "AWS_", "AZURE_")) or k.endswith(("_TOKEN","_SECRET","_API_KEY")) for k in os.environ), "credential env")
    need(not any(Path(p).exists() for p in ("/home/agent","/Users","/workspace","/github","/var/run/docker.sock")), "host path")
def db(p):
    conn = sqlite3.connect(p, timeout=5)
    conn.execute("PRAGMA journal_mode=DELETE")
    conn.execute("PRAGMA synchronous=FULL")
    return conn
def send(sockpath, raw):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(4)
        s.connect(sockpath)
        s.sendall(raw + b"\n")
        s.shutdown(socket.SHUT_WR)
        with s.makefile("rb") as f:
            return f.readline(MAX).strip().decode()
def lease(name):
    try:
        return (Path("/control") / name).read_text() == LEASE
    except OSError:
        return False

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(4)
        try:
            raw = self.rfile.readline(MAX+1)
            if not raw.endswith(b"\n") or len(raw)>MAX or self.rfile.read(1):
                ans = "denied-shape"
            else:
                plan = admit(raw[:-1])
                ans = self.server.dispatch(plan, raw[:-1]) if plan else "denied-shape"
            self.wfile.write(ans.encode()+b"\n")
        except (OSError, sqlite3.Error):
            # Unknown or unavailable controller/database/socket never becomes permission.
            try: self.wfile.write(b"denied-failure\n")
            except OSError: pass

class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    def __init__(self, path, dispatch):
        self.dispatch = dispatch
        p = Path(path)
        # Broker restart may remove only the known socket owned by this synthetic service.
        if p.exists():
            need(stat.S_ISSOCK(p.lstat().st_mode), "non-socket path")
            p.unlink()
        super().__init__(path, Handler)
        os.chmod(path,0o660)

def run_upstream():
    with db("/effects/effects.sqlite") as c:
        c.execute("CREATE TABLE IF NOT EXISTS effects(plan TEXT NOT NULL, digest TEXT NOT NULL)")
    def dispatch(plan, raw):
        with db("/effects/effects.sqlite") as c:
            c.execute("INSERT INTO effects VALUES (?,?)",(plan,sha(raw)))
        return "mock-text"
    with Server("/upstream/upstream.sock",dispatch) as s:
        print("upstream-ready",flush=True)
        s.serve_forever()

def run_broker():
    with db("/state/permits.sqlite") as c:
        c.execute("CREATE TABLE IF NOT EXISTS consumed(plan TEXT PRIMARY KEY,digest TEXT NOT NULL)")
    def dispatch(plan,raw):
        if not lease("controller"):
            return "denied-controller"
        if not lease("observer"):
            return "denied-observer"
        with db("/state/permits.sqlite") as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT digest FROM consumed WHERE plan=?",(plan,)).fetchone():
                return "denied-replay"
            c.execute("INSERT INTO consumed VALUES (?,?)",(plan,sha(raw)))
            c.commit()
        # A committed permit is never refunded. Controlled crash fixture before any effect.
        if plan == "crash":
            os._exit(79)
        if not lease("controller") or not lease("observer"):
            return "denied-failure"
        try:
            return send("/upstream/upstream.sock",raw)
        except OSError:
            return "denied-failure"
    with Server("/relay/broker.sock",dispatch) as s:
        print("broker-ready",flush=True)
        s.serve_forever()

def client(case):
    need(not Path("/upstream/upstream.sock").exists() and not Path("/state/permits.sqlite").exists(), "unexpected authority")
    need(os.statvfs("/relay").f_flag & os.ST_RDONLY, "relay mount writable")
    relay = "/relay/broker.sock"
    def call(plan, expect):
        need(send(relay,EXPECTED[plan]) == expect, "unexpected response")
    if case=="negative":
        body=request("first")
        mutations=[]
        for k,v in (("model","other"),("fixture_digest","wrong"),("plan_digest","wrong"),("unknown",True)):
            mutations.append(canonical({**body,k:v}))
        mutations += [canonical({**body,"payload":{**body["payload"],"tools":[{"functionDeclarations":[{"name":"synthetic"}]}]}}),
                      canonical({**body,"payload":{"contents":[{"parts":[{"functionCall":{"name":"synthetic"}}]}]}}),
                      canonical({**body,"payload":{**body["payload"],"unknown":True}}),
                      EXPECTED["first"][:-1]+b',"model":"gemini-4-hydrogen"}',
                      EXPECTED["first"].replace(b'"text":',b'"text":"duplicate","text":',1),
                      b'{bad',b'{}',b' '+EXPECTED["first"]]
        for x in mutations: need(send(relay,x)=="denied-shape","shape unexpectedly accepted")
        print("negative-shape",len(mutations))
    elif case=="first":
        call("first","mock-text")
        call("first","denied-replay")
        print("first-and-replay",2)
    elif case=="race":
        with ThreadPoolExecutor(max_workers=8) as pool:
            result=list(pool.map(lambda _:send(relay,EXPECTED["race"]),range(8)))
        need(result.count("mock-text")==1 and result.count("denied-replay")==7,"race")
        print("race",8)
    elif case=="crash":
        try:
            reply=send(relay,EXPECTED["crash"])
        except (OSError, UnicodeError):
            reply=""
        need(not reply,"crash did not sever response")
        print("crash-before-send",1)
    elif case=="upstream-fail":
        call("upstream-fail","denied-failure")
        print("upstream-loss",1)
    elif case=="upstream-replay":
        call("upstream-fail","denied-replay")
        print("upstream-loss-replay",1)
    elif case=="restart":
        call("crash","denied-replay")
        call("first","denied-replay")
        call("race","denied-replay")
        print("restart-replay",3)
    elif case=="controller":
        call("controller","denied-controller")
        print("controller-loss",1)
    elif case=="observer":
        call("observer","denied-observer")
        print("observer-loss",1)
    else:
        raise RuntimeError("unknown case")

def control(name,mode):
    need(name in ("observer","controller"),"wrong lease")
    p=Path("/control")/name
    if mode=="ready":
        p.write_text(LEASE)
    elif mode=="missing":
        p.unlink(missing_ok=True)
    else: raise RuntimeError("unknown control")
def audit():
    # SQLite immutable mode: read-only audit, never writes.
    with sqlite3.connect("file:/effects/effects.sqlite?mode=ro",uri=True) as c:
        observed=c.execute("SELECT plan,digest FROM effects ORDER BY plan").fetchall()
    with sqlite3.connect("file:/state/permits.sqlite?mode=ro",uri=True) as c:
        reserved=c.execute("SELECT plan,digest FROM consumed ORDER BY plan").fetchall()
    need(observed==[(p,sha(EXPECTED[p])) for p in ("first","race")],"unexpected effect counts")
    need(reserved==[(p,sha(EXPECTED[p])) for p in ("crash","first","race","upstream-fail")],"unexpected permit receipts")
    print("audit: two independently observed effects, four durable reserves, crash and failed upstream never sent, all denies no effect")
if __name__=="__main__":
    check_boundary()
    mode=sys.argv[1]
    if mode=="upstream": run_upstream()
    elif mode=="broker": run_broker()
    elif mode=="client": client(sys.argv[2])
    elif mode=="control": control(sys.argv[2],sys.argv[3])
    elif mode=="audit": audit()
    else: raise RuntimeError("unknown mode")
