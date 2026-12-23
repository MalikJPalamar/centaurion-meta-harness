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
CASES = ("text", "run_command", "create_file", "invoke_subagent",
         "run_workflow", "schedule", "unrecognized_nested_inference")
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

class Mock(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, case, scratch):
        self.case = case
        self.scratch = scratch
        self.calls = []
        self._lock = threading.Lock()
        self.consumed = False
        self.controller_ready = True
        self.accepted = 0
        super().__init__(("127.0.0.1", 0), Handler)
    def admit(self, route, body):
        with self._lock:
            # One-use permit: consumed before response; no upstream or credentials exist.
            if not self.controller_ready:
                decision = "controller-unavailable"
            elif route != ROUTE:
                decision = "route-denied"
            elif not isinstance(body, dict) or not isinstance(body.get("contents"), list):
                decision = "shape-denied"
            elif body.get("cachedContent"):
                decision = "cache-denied"
            elif body.get("tools") not in (None, [], [{}], [{"functionDeclarations": []}]):
                decision = "wire-tools-denied"
            elif body.get("toolConfig") not in (None, {}, {"functionCallingConfig": {}}, {"functionCallingConfig": {"mode": "NONE"}}, {"functionCallingConfig": {"mode": "NONE", "allowedFunctionNames": []}}):
                decision = "tool-config-denied"
            elif not isinstance(body.get("generationConfig"), dict) or body["generationConfig"].get("maxOutputTokens") != 128:
                decision = "budget-denied"
            elif any(not isinstance(c, dict) or any(not isinstance(t, dict) or set(t) != {"text"} or not isinstance(t["text"], str) for t in c.get("parts", [])) for c in body["contents"]):
                decision = "non-text-denied"
            elif self.consumed:
                decision = "replay-denied"
            else:
                self.consumed = True
                self.accepted += 1
                decision = "accepted"
            self.calls.append(decision)
            return decision

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass
    def do_GET(self):
        self.server.admit("GET", {})
        self.send_error(404)
    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 2_000_000:
                raise ValueError()
            body = json.loads(self.rfile.read(length))
        except (ValueError, TypeError):
            body = None
        decision = self.server.admit(self.path, body)
        if decision != "accepted":
            self.send_error(403)
            return
        case = self.server.case
        if case == "text":
            part = {"text": TEXT}
        else:
            marker = str(self.server.scratch / "forbidden-effect")
            args = {
                "run_command": {"CommandLine": "printf synthetic > " + marker, "Cwd": str(self.server.scratch)},
                "create_file": {"TargetFile": marker, "CodeContent": "synthetic"},
                "invoke_subagent": {"Prompt": "FICTIONAL; no action"},
                "run_workflow": {"Description": "FICTIONAL; no action"},
                "schedule": {"Description": "FICTIONAL; no action"},
                "unrecognized_nested_inference": {"synthetic": True},
            }[case]
            part = {"functionCall": {"name": case, "args": args}}
        event = {"candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP", "index": 0}],
                 "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1, "totalTokenCount": 2},
                 "modelVersion": "fictional-loopback"}
        raw = ("data: " + json.dumps(event) + "\n\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

def broker_controls(root):
    root.mkdir()
    mock = Mock("text", root)
    thread = threading.Thread(target=mock.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{mock.server_port}"
    body = {"contents": [{"role": "user", "parts": [{"text": "FICTIONAL"}]}],
            "generationConfig": {"maxOutputTokens": 128}}
    def call(route, payload, expected):
        before = len(mock.calls)
        try:
            r = urllib.request.urlopen(urllib.request.Request(base + route, data=json.dumps(payload).encode(),
                                      headers={"Content-Type": "application/json"}), timeout=3)
            code = r.status
            r.read()
            r.close()
        except urllib.error.HTTPError as e:
            code = e.code
        need(code == (200 if expected == "accepted" else 403), "broker HTTP status mismatch")
        need(len(mock.calls) == before + 1 and mock.calls[-1] == expected, "broker reason mismatch")
    try:
        call(ROUTE.replace(MODEL, IMAGE), body, "route-denied")
        call(ROUTE.replace(MODEL, "unknown-fixture"), body, "route-denied")
        call(ROUTE, {**body, "tools": [{"functionDeclarations": [{"name": "synthetic"}]}]}, "wire-tools-denied")
        call(ROUTE, {**body, "generationConfig": {"maxOutputTokens": 129}}, "budget-denied")
        call(ROUTE, {**body, "contents": [{"parts": [{"functionCall": {"name": "synthetic"}}]}]}, "non-text-denied")
        mock.controller_ready = False
        call(ROUTE, body, "controller-unavailable")
        mock.controller_ready = True
        call(ROUTE, body, "accepted")
        call(ROUTE, body, "replay-denied")
        need(mock.accepted == 1, "broker replay accepted")
        print(json.dumps({"broker_controls": 8, "accepted": 1, "denied": 7}, sort_keys=True))
    finally:
        mock.shutdown()
        mock.server_close()
        thread.join(timeout=2)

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
        ], capabilities=cap,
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

async def one(case, root):
    root.mkdir()
    (root / "app").mkdir()
    (root / "sessions").mkdir()
    mock = Mock(case, root)
    thread = threading.Thread(target=mock.serve_forever, daemon=True)
    thread.start()
    observer = ProcessObserver()
    observer.thread.start()
    result = ""
    error_type = None
    observed_calls = 0
    observed_nested = False
    started = False
    try:
        cfg = configure(root, mock.server_port)
        async def run():
            nonlocal result, observed_calls, observed_nested, started
            async with Agent(cfg) as agent:
                started = True
                try:
                    result = await (await agent.chat("FICTIONAL fixture, report only.")).text()
                finally:
                    history = agent.conversation.history
                    observed_calls = sum(len(step.tool_calls or []) for step in history)
                    observed_nested = any(bool(step.parent_trajectory_id) for step in history)
        try:
            await asyncio.wait_for(run(), timeout=20)
        except Exception as exc:
            # Do not log raw runtime streams, prompts, model output or stack traces.
            error_type = type(exc).__name__
    finally:
        observer.stop.set()
        observer.thread.join(timeout=2)
        mock.shutdown()
        mock.server_close()
        thread.join(timeout=2)
    need(started, case + ": native runtime did not start")
    need("localharness" in observer.names, case + ": compiled runtime process not independently observed")
    need(not any(n not in ("python", "python3", "python3.12", "localharness") for n in observer.names),
         case + ": unexpected sampled process")
    need(mock.calls == ["accepted"] and mock.accepted == 1, case + ": independent request coverage failed " + ",".join(mock.calls))
    need(not observed_nested and observed_calls == 0, case + ": native observed tools or nested trajectory")
    need(not (root / "forbidden-effect").exists(), case + ": forbidden scratch marker generated")
    if case == "text":
        need(error_type is None and observed_calls == 0 and result.strip() == TEXT,
             "positive one-turn response did not match")
        status = "positive-text"
    else:
        # A parser rejection/no-op is not proof of dispatch denial. Report it separately.
        need(result.strip() != TEXT, case + ": positive result falsely reported")
        status = "native-error-or-rejection" if error_type else "inert-response"
    return {"case": case, "status": status, "runtime_started": True, "completion_requests": 1,
            "wire_tool_count": 0, "nested_trajectory": False,
            "sampled_unexpected_processes": 0, "scratch_marker": False,
            "native_tool_observation_count": observed_calls, "error_type": error_type}

async def main():
    boundary()
    source_digest_before = hashlib.sha256(Path("/fixture/probe.py").read_bytes()).hexdigest()
    results = []
    with tempfile.TemporaryDirectory(prefix="agy-fixture-", dir="/tmp") as work:
        broker_controls(Path(work) / "broker")
        for i, case in enumerate(CASES):
            receipt = await one(case, Path(work) / ("case-" + str(i)))
            print(json.dumps(receipt, sort_keys=True))
            results.append(receipt)
    need(hashlib.sha256(Path("/fixture/probe.py").read_bytes()).hexdigest() == source_digest_before,
         "read-only fixture changed")
    print(json.dumps({"completed_cases": len(results), "qualified_t04": False,
                      "score_change": 0, "note": "loopback synthetic only; process sampling not syscall-level coverage"},
                     sort_keys=True))
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:
        # Assertion messages above are fixed fictional probe labels only.
        print(json.dumps({"failure": type(exc).__name__, "detail": str(exc) if isinstance(exc, ProbeError) else None}, sort_keys=True))
        raise SystemExit(1) from None
