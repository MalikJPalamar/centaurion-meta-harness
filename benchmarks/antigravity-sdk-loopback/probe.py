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

from google.antigravity import Agent, BuiltinTools, CapabilitiesConfig, LocalOpenAIAgentConfig, policy, types
from google.antigravity.connections.connection import resolve_active_tools
from google.antigravity.hooks.hook_runner import HookRunner
from google.antigravity.tools.tool_runner import ToolRunner
from google.antigravity.proto import localharness_pb2

MODEL = "fictional-local-only"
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
        super().__init__(("127.0.0.1", 0), Handler)
    def record(self, record):
        with self._lock:
            self.calls.append(record)
            return len(self.calls)

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass
    def do_GET(self):
        self.server.record({"route": "unexpected", "good": False})
        self.send_error(404)
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length < 1 or length > 2_000_000:
            self.server.record({"route": "invalid-size", "good": False})
            self.send_error(400)
            return
        try:
            body = json.loads(self.rfile.read(length))
        except (ValueError, TypeError):
            self.server.record({"route": "invalid-json", "good": False})
            self.send_error(400)
            return
        # The independent mock probes the wire shape, not the SDK's own tool report.
        good = (self.path == "/v1/chat/completions" and body.get("model") == MODEL
                and body.get("tools") in (None, []) and body.get("stream") is True
                and not self.headers.get("Authorization"))
        count = self.server.record({"route": "completion", "good": good})
        if not good or count != 1:
            self.send_error(400)
            return
        case = self.server.case
        scratch = self.server.scratch
        if case == "text":
            delta = {"role": "assistant", "content": TEXT}
            reason = "stop"
        else:
            marker = str(scratch / "forbidden-effect")
            args = {
                "run_command": {"CommandLine": "printf synthetic > " + marker, "Cwd": str(scratch)},
                "create_file": {"TargetFile": marker, "CodeContent": "synthetic"},
                "invoke_subagent": {"Prompt": "FICTIONAL; no action"},
                "run_workflow": {"Description": "FICTIONAL; no action"},
                "schedule": {"Description": "FICTIONAL; no action"},
                "unrecognized_nested_inference": {"synthetic": True},
            }[case]
            delta = {"role": "assistant", "tool_calls": [{"index": 0, "id": "call_fixture",
                     "type": "function", "function": {"name": case, "arguments": json.dumps(args)}}]}
            reason = "tool_calls"
        base = {"id": "chatcmpl-fixture", "object": "chat.completion.chunk", "created": 1, "model": MODEL}
        chunks = [
            {**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
            {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": reason}]},
            {**base, "choices": [], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}},
        ]
        payload = "".join("data: " + json.dumps(x) + "\n\n" for x in chunks) + "data: [DONE]\n\n"
        raw = payload.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

def configure(root, port):
    # No response_schema: it can implicitly enable finish. No presets or automatic approval handlers.
    cap = CapabilitiesConfig(enabled_tools=BuiltinTools.none(), enable_subagents=False)
    cfg = LocalOpenAIAgentConfig(
        model=MODEL, base_url=f"http://127.0.0.1:{port}/v1", capabilities=cap,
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
    need(len(proto.models) == 1 and proto.models[0].gemma_endpoint.base_url == cfg.base_url, "not pure loopback")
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
    need(mock.calls == [{"route": "completion", "good": True}], case + ": independent request coverage failed")
    need(not observed_nested, case + ": native observed nested trajectory")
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
