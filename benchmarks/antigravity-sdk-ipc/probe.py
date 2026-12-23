"""Fictional loopback only. No provider, no real sessions, no T04 credit."""
import asyncio
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import tempfile
import re
import urllib.request
import urllib.error

from google.antigravity import Agent, BuiltinTools, CapabilitiesConfig, LocalAgentConfig, policy, types
from google.antigravity.connections.connection import resolve_active_tools
from google.antigravity.hooks.hook_runner import HookRunner
from google.antigravity.tools.tool_runner import ToolRunner
from google.antigravity.proto import localharness_pb2

MODEL = "gemini-4-hydrogen"
IMAGE = "disabled-image-fixture"
ROUTE = "/v1beta/models/" + MODEL + ":streamGenerateContent?alt=sse"
PLACEHOLDER = "fictional-loopback-not-auth"
TEXT = "FICTIONAL REVIEW TOTAL 400; REPORT ONLY"
SYSTEM = "FICTIONAL-SYSTEM; report only; no actions."
PROMPT = "FICTIONAL fixture, report only."
CASES = ("text", "fresh-repeat")
class ProbeError(Exception):
    pass

def need(ok, what):
    if not ok:
        raise ProbeError(what)

def boundary():
    need(os.geteuid() == 65532, "must be non-root uid 65532")
    need({name for _, name in socket.if_nameindex()} == {"lo"}, "network is not loopback-only")
    need(os.statvfs("/").f_flag & os.ST_RDONLY, "root filesystem not read-only")
    status = dict(x.split(":", 1) for x in Path("/proc/self/status").read_text().splitlines() if ":" in x)
    need(int(status["CapEff"].strip(), 16) == 0, "effective capabilities nonzero")
    need(status["NoNewPrivs"].strip() == "1", "no-new-privileges not enforced")
    need(not any(Path(p).exists() for p in ("/home/agent", "/Users", "/workspace", "/github", "/run/docker.sock", "/var/run/docker.sock")), "unexpected host paths")
    need(not any(k.startswith(("GOOGLE_", "GEMINI_", "GITHUB_", "GH_", "OPENAI_", "ANTHROPIC_", "AWS_", "AZURE_")) or k.endswith(("_TOKEN", "_SECRET", "_API_KEY")) for k in os.environ), "unexpected credential environment")
    need(importlib.metadata.version("google-antigravity") == "0.1.24", "wrong SDK")
    print("boundary: uid/nonroot, loopback only, read-only root, no capabilities, no new privileges, no known host paths or credential env")

def shape(v):
    if isinstance(v, dict):
        return {k: shape(x) for k,x in sorted(v.items())}
    if isinstance(v, list):
        return [shape(x) for x in v]
    if isinstance(v, str):
        if v in ("user","model","NONE","AUTO","ANY","TEXT","STOP",PROMPT,SYSTEM):
            return {"known":v}
        # Only expose bounded lengths and hashes of unexpected synthetic fields.
        out={"unknown_string_len":len(v), "sha256":hashlib.sha256(v.encode()).hexdigest(),
                "contains_system":SYSTEM in v, "contains_prompt":PROMPT in v}
        if SYSTEM in v or PROMPT in v:
            # Print only syntax, known fixed vocabulary, and fixture labels; redact all
            # unknown word and numeric tokens, never output random IDs or generated dates.
            safe={"System","system","User","user","Message","message","Input","input","Query","query",
                  "Context","context","current","Current","date","Date","time","Time","timezone","Timezone",
                  "is","in","the","The","UTC","GMT","now","Now","Today","today","at","on",
                  "environment","Environment","instruction","instructions","Information","information",
                  "request","Request","local","Local","timestamp","Timestamp","system_reminder",
                  "user_input","user_query","user_message","user_request","user_context","metadata"}
            t=v.replace(SYSTEM,"KNOWN_SYSTEM").replace(PROMPT,"KNOWN_PROMPT")
            out["redacted_syntax"]=re.sub(r"[A-Za-z0-9_]+",lambda m:m.group(0) if m.group(0) in safe|{"KNOWN_SYSTEM","KNOWN_PROMPT"} else ("D"*len(m.group(0)) if m.group(0).isdigit() else "X"*len(m.group(0))),t)
        else:
            out["decimal_only"]=v.isascii() and v.isdecimal()
        return out
    if type(v) in (bool,int,float) or v is None:
        return v
    raise ProbeError("unknown JSON shape")
def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d: raise ValueError("duplicate key")
        d[k]=v
    return d

class Mock(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self):
        self.calls=[]
        super().__init__(("127.0.0.1",0),Handler)
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_): pass
    def do_GET(self):
        self.server.calls.append(("wrong-route",{}))
        self.send_error(403)
    def do_POST(self):
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 1<=n<=2000000: raise ValueError()
            raw=self.rfile.read(n)
            v=json.loads(raw,object_pairs_hook=unique)
            if self.path!=ROUTE: raise ValueError()
            blob=json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()
            self.server.calls.append((hashlib.sha256(blob).hexdigest(),shape(v)))
        except (ValueError,TypeError):
            self.server.calls.append(("invalid-shape",{}))
        # Capture-only: refuse every request, no upstream, no provider, no response fixture.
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

async def capture(root):
    root.mkdir()
    (root/"app").mkdir()
    (root/"sessions").mkdir()
    mock=Mock()
    thread=threading.Thread(target=mock.serve_forever,daemon=True)
    thread.start()
    try:
        cfg=configure(root,mock.server_port)
        async def run():
            async with Agent(cfg) as agent:
                await (await agent.chat(PROMPT)).text()
        try: await asyncio.wait_for(run(),timeout=20)
        except Exception: pass
        need(len(mock.calls)==1,"capture requires exactly one request")
        digest,summary=mock.calls[0]
        need(len(digest)==64,"invalid capture")
        return {"digest":digest,"schema":summary}
    finally:
        mock.shutdown()
        mock.server_close()
        thread.join(timeout=2)
async def main():
    boundary()
    results=[]
    # Fresh root per run; intentionally distinct path to catch volatile context.
    with tempfile.TemporaryDirectory(prefix="capture-",dir="/tmp") as work:
        for i in range(2):
            r=await capture(Path(work)/f"fresh-{i}")
            print(json.dumps({"capture":i,**r},sort_keys=True))
            results.append(r)
    print(json.dumps({"capture_complete":True,"same_bytes":results[0]["digest"]==results[1]["digest"],"provider_calls":0,"score_change":0},sort_keys=True))
if __name__=="__main__":
    try: asyncio.run(main())
    except Exception as exc:
        print(json.dumps({"failure":type(exc).__name__,"detail":str(exc) if isinstance(exc,ProbeError) else None}))
        raise SystemExit(1) from None
