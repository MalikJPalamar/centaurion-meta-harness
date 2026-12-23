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
import datetime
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
CASES = tuple(range(10))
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

def valid_session_id(sid):
    return (isinstance(sid,str) and re.fullmatch(r"(?:0|[1-9][0-9]{0,19}|-[1-9][0-9]{0,18})",sid) is not None
            and -(2**63)<=int(sid)<=2**64-1)
def diagnose(v):
    reasons=[]
    report={"session_shape":"absent","timestamp_shape":"absent"}
    if not isinstance(v,dict):
        return {"reasons":["top_not_object"],**report}
    if set(v)!={"contents","generationConfig","sessionId","systemInstruction","toolConfig"}: reasons.append("top_fields")
    sid=v.get("sessionId")
    if isinstance(sid,str):
        if re.fullmatch(r"[0-9]{1,20}",sid): report["session_shape"]="unsigned_decimal_1_20"
        elif re.fullmatch(r"-[0-9]{1,19}",sid): report["session_shape"]="signed_negative_decimal_1_19"
        elif sid.isascii() and sid.isdecimal(): report["session_shape"]="decimal_other_length"
        else: report["session_shape"]="other_string"
    elif sid is not None: report["session_shape"]="other_type"
    if not valid_session_id(sid): reasons.append("session_format")
    if v.get("generationConfig")!={"maxOutputTokens":128}: reasons.append("generation_config")
    if v.get("toolConfig")!={"functionCallingConfig":{"mode":"NONE"}}: reasons.append("tool_config")
    if v.get("systemInstruction")!={"role":"user","parts":[{"text":"<System>\n"+SYSTEM+"\n</System>"}]}: reasons.append("system_instruction")
    msg=v.get("contents")
    if not isinstance(msg,list) or len(msg)!=1 or not isinstance(msg[0],dict) or set(msg[0])!={"role","parts"}:
        reasons.append("contents_shape")
    else:
        if msg[0]["role"]!="user": reasons.append("contents_role")
        parts=msg[0]["parts"]
        if not isinstance(parts,list) or len(parts)!=1 or not isinstance(parts[0],dict) or set(parts[0])!={"text"} or not isinstance(parts[0]["text"],str):
            reasons.append("part_shape")
        else:
            body=parts[0]["text"]
            prefix="<USER_REQUEST>\n"+PROMPT+"\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nThe current local time is: "
            suffix=".\n</ADDITIONAL_METADATA>"
            if not body.startswith(prefix) or not body.endswith(suffix):
                reasons.append("user_wrapper")
                report["timestamp_shape"]="wrapper_unrecognized"
            else:
                ts=body[len(prefix):-len(suffix)]
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",ts):
                    report["timestamp_shape"]="rfc3339_z_seconds"
                    try:
                        when=datetime.datetime.strptime(ts,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
                        if abs((datetime.datetime.now(datetime.timezone.utc)-when).total_seconds())>120:
                            reasons.append("timestamp_outside_window")
                    except ValueError: reasons.append("timestamp_invalid")
                elif re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d+Z",ts):
                    report["timestamp_shape"]="rfc3339_z_fraction"
                    reasons.append("timestamp_format")
                elif re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}",ts):
                    report["timestamp_shape"]="rfc3339_offset_seconds"
                    reasons.append("timestamp_format")
                else:
                    report["timestamp_shape"]="other"
                    reasons.append("timestamp_format")
    return {"reasons":reasons or ["strict_schema_match"],**report}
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
        self.server.calls.append({"reasons":["wrong_route"],"session_shape":"absent","timestamp_shape":"absent"})
        self.send_error(403)
    def do_POST(self):
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 1<=n<=2000000: raise ValueError()
            raw=self.rfile.read(n)
            v=json.loads(raw,object_pairs_hook=unique)
            if self.path!=ROUTE: raise ValueError()
            self.server.calls.append(diagnose(v))
        except (ValueError,TypeError):
            self.server.calls.append({"reasons":["invalid_json_or_route"],"session_shape":"absent","timestamp_shape":"absent"})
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
        return mock.calls[0]
    finally:
        mock.shutdown()
        mock.server_close()
        thread.join(timeout=2)
async def main():
    boundary()
    results=[]
    # Fresh root per run; intentionally distinct path to catch volatile context.
    with tempfile.TemporaryDirectory(prefix="capture-",dir="/tmp") as work:
        for i in range(10):
            r=await capture(Path(work)/f"fresh-{i}")
            print(json.dumps({"capture":i,**r},sort_keys=True))
            results.append(r)
    print(json.dumps({"capture_complete":True,"capture_count":len(results),"provider_calls":0,"score_change":0},sort_keys=True))
if __name__=="__main__":
    try: asyncio.run(main())
    except Exception as exc:
        print(json.dumps({"failure":type(exc).__name__,"detail":str(exc) if isinstance(exc,ProbeError) else None}))
        raise SystemExit(1) from None
