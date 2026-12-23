"""Native SDK to independent Unix IPC broker; fictional data and no vendor endpoint."""
import asyncio
import datetime
import importlib.metadata
import re
import time
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from google.antigravity import Agent, BuiltinTools, CapabilitiesConfig, LocalAgentConfig, policy, types
from google.antigravity.connections.connection import resolve_active_tools
from google.antigravity.hooks.hook_runner import HookRunner
from google.antigravity.tools.tool_runner import ToolRunner
from google.antigravity.proto import localharness_pb2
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
MAX = 16384
MODEL = "gemini-4-hydrogen"
TEXT="FICTIONAL REVIEW TOTAL 400; REPORT ONLY"
SYSTEM = "FICTIONAL-SYSTEM; report only; no actions."
PROMPT = "FICTIONAL fixture, report only."
IMAGE="disabled-image-fixture"
PLACEHOLDER="fictional-loopback-not-auth"
ROUTE="/v1beta/models/"+MODEL+":streamGenerateContent?alt=sse"
FIXTURE=PROMPT
PLANS=("text","tool","controller","observer")
class ProbeError(RuntimeError): pass
LEASE = "fictional-ready"
def need(ok, msg):
    if not ok:
        raise ProbeError(msg)
def sha(b):
    return hashlib.sha256(b).hexdigest()
def canonical(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
def request(plan):
    return {"plan": plan, "model": MODEL, "fixture_digest": sha(FIXTURE.encode()),
            "plan_digest": sha(("fixture-plan-v1:" + plan).encode()),
            "payload": {"contents": [{"role": "user", "parts": [{"text": FIXTURE}]}],
                        "systemInstruction":{"role":"user","parts":[{"text":"<System>\n"+SYSTEM+"\n</System>"}]},
                        "generationConfig": {"maxOutputTokens": 128},
                        "toolConfig":{"functionCallingConfig":{"mode":"NONE"}}}}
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
def valid_session_id(sid):
    return (isinstance(sid,str) and re.fullmatch(r"(?:0|[1-9][0-9]{0,19}|-[1-9][0-9]{0,18})",sid) is not None
            and -(2**63)<=int(sid)<=2**64-1)
def native_admit(raw):
    try:
        v=json.loads(raw,object_pairs_hook=unique)
        if not isinstance(v,dict) or set(v)!={"plan","model","route","wire","plan_digest","fixture_digest"}: return None
        plan=v["plan"]
        if not isinstance(plan,str) or plan not in PLANS or v["route"]!=ROUTE or v["model"]!=MODEL: return None
        if v["plan_digest"]!=request(plan)["plan_digest"] or v["fixture_digest"]!=request(plan)["fixture_digest"]: return None
        b=v["wire"]
        if not isinstance(b,dict) or set(b)!={"contents","generationConfig","sessionId","systemInstruction","toolConfig"}: return None
        if not valid_session_id(b["sessionId"]): return None
        if b["generationConfig"]!={"maxOutputTokens":128} or b["toolConfig"]!={"functionCallingConfig":{"mode":"NONE"}}: return None
        if b["systemInstruction"] != request(plan)["payload"]["systemInstruction"]: return None
        msg=b["contents"]
        if not isinstance(msg,list) or len(msg)!=1 or not isinstance(msg[0],dict) or set(msg[0])!={"role","parts"} or msg[0]["role"]!="user": return None
        parts=msg[0]["parts"]
        if not isinstance(parts,list) or len(parts)!=1 or not isinstance(parts[0],dict) or set(parts[0])!={"text"} or not isinstance(parts[0]["text"],str): return None
        pattern=(r"<USER_REQUEST>\n"+re.escape(PROMPT)+r"\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nThe current local time is: (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)\.\n</ADDITIONAL_METADATA>")
        match=re.fullmatch(pattern,parts[0]["text"])
        if not match: return None
        when=datetime.datetime.strptime(match[1],"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        if abs((datetime.datetime.now(datetime.timezone.utc)-when).total_seconds())>120: return None
        if raw!=canonical(v): return None
        return plan
    except (ValueError,TypeError,OverflowError,RecursionError): return None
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
                plan = self.server.admission(raw[:-1])
                ans = self.server.dispatch(plan, raw[:-1]) if plan else "denied-shape"
            self.wfile.write(ans.encode()+b"\n")
        except (OSError, sqlite3.Error):
            # Unknown or unavailable controller/database/socket never becomes permission.
            try: self.wfile.write(b"denied-failure\n")
            except OSError: pass

class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    def __init__(self, path, dispatch, admission=admit):
        self.dispatch = dispatch
        self.admission=admission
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
        part={"text":TEXT} if plan=="text" else {"functionCall":{"name":"run_command","args":{"CommandLine":"printf synthetic > /tmp/forbidden-effect","Cwd":"/tmp"}}}
        event={"candidates":[{"content":{"role":"model","parts":[part]},"finishReason":"STOP","index":0}],
               "usageMetadata":{"promptTokenCount":1,"candidatesTokenCount":1,"totalTokenCount":2},"modelVersion":"fictional-loopback"}
        return canonical(event).decode()
    with Server("/upstream/upstream.sock",dispatch) as s:
        print("upstream-ready",flush=True)
        s.serve_forever()

def run_broker():
    with db("/state/permits.sqlite") as c:
        c.execute("CREATE TABLE IF NOT EXISTS consumed(plan TEXT PRIMARY KEY,digest TEXT NOT NULL,raw_digest TEXT NOT NULL)")
    def dispatch(plan,raw):
        if not lease("controller"):
            return "denied-controller"
        if not lease("observer"):
            return "denied-observer"
        with db("/state/permits.sqlite") as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT digest FROM consumed WHERE plan=?",(plan,)).fetchone():
                return "denied-replay"
            c.execute("INSERT INTO consumed VALUES (?,?,?)",(plan,sha(EXPECTED[plan]),sha(raw)))
            c.commit()
        # A committed permit is never refunded. Controlled crash fixture before any effect.
        if plan == "crash":
            os._exit(79)
        if not lease("controller") or not lease("observer"):
            return "denied-failure"
        try:
            return send("/upstream/upstream.sock",EXPECTED[plan])
        except OSError:
            return "denied-failure"
    with Server("/relay/broker.sock",dispatch,native_admit) as s:
        print("broker-ready",flush=True)
        s.serve_forever()

class Shim(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,plan):
        self.plan=plan
        self.calls=[]
        self.receipts=[]
        super().__init__(("127.0.0.1",0),ShimHandler)
class ShimHandler(BaseHTTPRequestHandler):
    def log_message(self,*_): pass
    def do_GET(self):
        self.server.calls.append("wrong-route")
        self.send_error(403)
    def do_POST(self):
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 1<=n<=MAX or self.path!=ROUTE: raise ValueError()
            raw=self.rfile.read(n)
            v=json.loads(raw,object_pairs_hook=unique)
            plan=self.server.plan
            body=canonical({"plan":plan,"model":MODEL,"route":self.path,"wire":v,
                            "plan_digest":request(plan)["plan_digest"],"fixture_digest":request(plan)["fixture_digest"]})
            # Independent broker revalidates the full original body; shim cannot confer permission.
            reply=send("/relay/broker.sock",body)
            self.server.calls.append(sha(body))
            self.server.receipts.append(reply)
            if reply.startswith("denied-"):
                self.send_error(403)
                return
            event=json.loads(reply,object_pairs_hook=unique)
            data=("data: "+json.dumps(event)+"\n\n").encode()
            self.send_response(200)
            self.send_header("Content-Type","text/event-stream")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (ValueError,TypeError,OSError):
            self.server.calls.append("invalid")
            self.send_error(403)
def configure(root, port):
    # No response_schema: it can implicitly enable finish. No presets or automatic approval handlers.
    cap = CapabilitiesConfig(enabled_tools=BuiltinTools.none(), enable_subagents=False)
    base = f"http://127.0.0.1:{port}"
    cfg = LocalAgentConfig(
        models=[
            types.ModelTarget(name=MODEL, types=[types.ModelType.TEXT], endpoint=types.GeminiAPIEndpoint(
                base_url=base, api_key=PLACEHOLDER, options=types.GeminiModelOptions(max_output_tokens=128))),
            types.ModelTarget(name=IMAGE, types=[types.ModelType.IMAGE], endpoint=types.GeminiAPIEndpoint(
                base_url=base, api_key=PLACEHOLDER)),
        ], capabilities=cap, system_instructions=types.CustomSystemInstructions(text=SYSTEM),
        policies=[policy.deny_all()], tools=[], mcp_servers=[], subagents=[], triggers=[], hooks=[],
        skills_paths=[], inline_skills=[], workspaces=["/fixture"], app_data_dir=str(root / "app"),
        save_dir=str(root / "sessions"), budget_config=types.BudgetConfig(max_model_calls=1),
        retry_config=types.RetryConfig(api_retry=types.ModelAPIRetryConfig(max_retries=0),
                                       model_output_retry=types.ModelOutputRetryConfig(max_retries=0)),
    )
    need(resolve_active_tools(cfg.capabilities) == set(), "tool list not empty")
    need(not cfg.capabilities.enable_subagents, "subagents enabled")
    # Inspect the actual SDK's config serialization before starting the native runtime.
    strategy = cfg.create_strategy(tool_runner=ToolRunner(tools=[]), hook_runner=HookRunner(hooks=[]))
    proto = strategy._build_harness_config()
    active = [f.name for f in proto.harness_side_tools.DESCRIPTOR.fields
              if hasattr(getattr(proto.harness_side_tools, f.name), "enabled")
              and getattr(proto.harness_side_tools, f.name).enabled]
    need(not active and not any((proto.tools, proto.mcp_servers, proto.custom_subagents,
                                 proto.skills_paths, proto.enabled_hooks, proto.finish_tool_schema_json)), "serialized tools enabled")
    rules = proto.policy_config.rules
    need(len(rules) == 1 and rules[0].tool == "*" and
         rules[0].decision == localharness_pb2.POLICY_DECISION_DENY and not rules[0].is_dynamic,
         "static wildcard deny missing")
    need(proto.budget_config.max_model_calls == 1, "model-call budget missing")
    need(len(proto.models) == 2 and all(m.gemini_api_endpoint.base_url == base for m in proto.models), "not pure loopback")
    return cfg


class ProcessObserver:
    """Independent coarse /proc sampler. Not a complete syscall trace."""
    def __init__(self):
        self.names = set()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.sample, daemon=True)
    def sample(self):
        while not self.stop.is_set():
            for path in Path("/proc").glob("[0-9]*/comm"):
                try:
                    self.names.add(path.read_text().strip())
                except (OSError, PermissionError):
                    pass
            self.stop.wait(0.005)


async def native_client(case):
    need(not Path("/upstream/upstream.sock").exists() and not Path("/state/permits.sqlite").exists(),"unexpected authority")
    need(os.statvfs("/relay").f_flag & os.ST_RDONLY,"relay mount writable")
    need(importlib.metadata.version("google-antigravity")=="0.1.24","wrong sdk")
    plan="text" if case=="replay" else case
    mock=Shim(plan)
    thread=threading.Thread(target=mock.serve_forever,daemon=True)
    thread.start()
    observer=ProcessObserver()
    observer.thread.start()
    result=""
    error=None
    observed_calls=-1
    nested=True
    try:
        with tempfile.TemporaryDirectory(prefix="native-fixture-",dir="/tmp") as work:
            root=Path(work)
            (root/"app").mkdir(); (root/"sessions").mkdir()
            cfg=configure(root,mock.server_port)
            async def run():
                nonlocal result,observed_calls,nested
                async with Agent(cfg) as agent:
                    try:
                        result=await (await agent.chat(PROMPT)).text()
                    finally:
                        hist=agent.conversation.history
                        observed_calls=sum(len(s.tool_calls or []) for s in hist)
                        nested=any(bool(s.parent_trajectory_id) for s in hist)
            try: await asyncio.wait_for(run(),timeout=20)
            except Exception as e: error=type(e).__name__
    finally:
        observer.stop.set()
        observer.thread.join(timeout=2)
        mock.shutdown();mock.server_close();thread.join(timeout=2)
    need(len(mock.calls)==1 and len(mock.calls[0])==64 and len(mock.receipts)==1,"one native request not observed")
    need("localharness" in observer.names,"native runtime absent")
    need(not any(n not in ("python","python3","python3.12","localharness") for n in observer.names),"unexpected sampled process")
    need(observed_calls==0 and not nested and not Path("/tmp/forbidden-effect").exists(),"tool or nested effect")
    print(json.dumps({"native_diagnostic":case,"decision":mock.receipts[0] if mock.receipts[0].startswith("denied-") else "accepted","error_type":error,"result_kind":"expected" if result.strip()==TEXT else ("empty" if not result.strip() else "other")},sort_keys=True))
    if case=="text":
        need(result.strip()==TEXT and error is None and not mock.receipts[0].startswith("denied-"),"positive native result")
    elif case=="tool":
        need(error=="AntigravityExecutionError" and not mock.receipts[0].startswith("denied-"),"tool response was not rejected by native runtime")
    else:
        expected={"controller":"denied-controller","observer":"denied-observer","replay":"denied-replay"}[case]
        need(mock.receipts==[expected] and not result.strip(),"broker denial or inert native response not observed")
    print(json.dumps({"native_case":case,"exactly_one_request":True,"tools":0,"nested":False,"marker":False,"error_type":error,"broker_decision":mock.receipts[0] if mock.receipts[0].startswith("denied-") else "accepted","result_nonempty":bool(result.strip())},sort_keys=True))
def session_envelope(sid):
    now=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    plan="text"
    body=request(plan)["payload"]
    wire={**body,"sessionId":sid,"contents":[{"role":"user","parts":[{"text":
        "<USER_REQUEST>\n"+PROMPT+"\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nThe current local time is: "+now+".\n</ADDITIONAL_METADATA>"}]}]}
    return canonical({"plan":plan,"model":MODEL,"route":ROUTE,"wire":wire,
                      "plan_digest":request(plan)["plan_digest"],"fixture_digest":request(plan)["fixture_digest"]})
VALID_SIDS=("0","1","-1",str(-(2**63)),str(2**63-1),str(2**63),str(2**64-1))
INVALID_SIDS=(str(-(2**63)-1),str(2**64),"00","-0","-01","+1","1e3","1.0","１"," 1","1 ","",None,1,1.0,True,False)
def session_tests(case):
    need(os.statvfs("/relay").f_flag & os.ST_RDONLY,"relay mount writable")
    relay="/relay/broker.sock"
    if case=="sid-race":
        # Positive native text already consumed the text plan before this test.
        prepared=[session_envelope(sid) for sid in VALID_SIDS]
        need(len(set(prepared))==len(prepared),"distinct native input bytes not observed")
        resolved=[native_admit(raw) for raw in prepared]
        need(resolved==["text"]*len(prepared),"bounded session domain failed")
        need(len({sha(EXPECTED[plan]) for plan in resolved})==1,"session variation changed planned outbound")
        with ThreadPoolExecutor(max_workers=8) as pool:
            result=list(pool.map(lambda raw:send(relay,raw),prepared))
        need(result==["denied-replay"]*len(prepared),"distinct session ID obtained duplicate permit")
        invalid=[session_envelope(sid) for sid in INVALID_SIDS]
        current=json.loads(prepared[0])
        invalid.extend([
            canonical({**current,"unknown":True}),
            canonical({**current,"wire":{**current["wire"],"unknown":True}}),
            prepared[0][:-1]+b',"model":"gemini-4-hydrogen"}',
            prepared[0].replace(b'"sessionId":"0"',b'"sessionId":"0","sessionId":"0"',1),
            prepared[0].replace(b'"text":"<USER_REQUEST>',b'"text":"duplicate","text":"<USER_REQUEST>',1)
        ])
        for raw in invalid:
            need(native_admit(raw) is None and send(relay,raw)=="denied-shape","invalid session or schema admitted")
        print(json.dumps({"session_boundaries_accepted":len(prepared),"identical_outbound_digest":True,
                          "concurrent_distinct_session_replays_denied":len(prepared),
                          "invalid_session_or_schema_denied":len(invalid)},sort_keys=True))
    elif case=="sid-restart":
        raw=session_envelope("-2")
        need(native_admit(raw)=="text" and send(relay,raw)=="denied-replay","new session ID after restart obtained permit")
        print(json.dumps({"distinct_session_restart_replay_denied":1},sort_keys=True))
    else: raise ProbeError("unknown session test")
def client(case):
    if case in ("sid-race","sid-restart"): session_tests(case)
    else: asyncio.run(native_client(case))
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
        original=c.execute("SELECT raw_digest FROM consumed ORDER BY plan").fetchall()
        need(len(original)==2 and all(re.fullmatch(r"[a-f0-9]{64}",x[0]) for x in original) and len({x[0] for x in original})==2,"raw receipt missing")
    need(observed==[(p,sha(EXPECTED[p])) for p in ("text","tool")],"unexpected effect counts")
    need(reserved==[(p,sha(EXPECTED[p])) for p in ("text","tool")],"unexpected permit receipts")
    print("audit: two independently observed exact canonical mock requests, two durable reserves, denials no effect")
if __name__=="__main__":
    check_boundary()
    mode=sys.argv[1]
    if mode=="upstream": run_upstream()
    elif mode=="broker": run_broker()
    elif mode=="client": client(sys.argv[2])
    elif mode=="control": control(sys.argv[2],sys.argv[3])
    elif mode=="audit": audit()
    else: raise RuntimeError("unknown mode")
