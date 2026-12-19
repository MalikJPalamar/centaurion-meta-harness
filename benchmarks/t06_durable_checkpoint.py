"""T06: kill and resume a synthetic LangGraph worker against disposable PostgreSQL."""
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from typing import TypedDict


THREAD = "synthetic-t06-001"
PLAN = "synthetic-plan-v1"
ACTION = "synthetic-t06-effect-001"
PAYLOAD = "synthetic-result-v1"
PORT = 5432  # Socket only; postgres listens on no TCP interfaces.
TIMEOUT = 40
HERE = Path(__file__).resolve()
RUN_ENV = {
    "PATH": os.environ.get("PATH", os.defpath),
    "LC_ALL": "C",
    "LANGSMITH_TRACING": "false",
    "LANGCHAIN_TRACING_V2": "false",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1",
}


class FixtureError(Exception):
    pass


class State(TypedDict, total=False):
    decision: str
    plan: str
    action: str
    result: str


def require(condition, explanation):
    if not condition:
        raise FixtureError(explanation)


def pg_command(name):
    explicit = os.environ.get("T06_POSTGRES_BIN")
    if explicit:
        return str(Path(explicit).resolve(strict=True) / name)
    found = shutil.which(name)
    if found:
        return found
    default = Path("/usr/lib/postgresql/16/bin", name)
    if default.is_file():
        return str(default)
    raise FixtureError("PostgreSQL 16 binaries not found; set T06_POSTGRES_BIN")


def command(args, *, check=True):
    return subprocess.run(
        list(map(str, args)), env=RUN_ENV, check=check, timeout=TIMEOUT,
        stdin=subprocess.DEVNULL, capture_output=True, text=True,
    )


def pg_control(root, operation, *, check=True):
    args = [pg_command("pg_ctl"), "-D", root / "pgdata", "-w", "-t", "25"]
    if operation == "start":
        options = "-c listen_addresses='' -k " + shlex.quote(str(root / "sock"))
        options += f" -p {PORT} -c log_connections=off -c fsync=on -c synchronous_commit=on"
        args += ["-l", root / "pg.log", "-o", options]
    elif operation == "stop":
        args += ["-m", "fast"]
    return command([*args, operation], check=check)


def database_conninfo(root):
    # No externally supplied connection URI, credentials, or TCP. The supervisor
    # creates this private root and passes only its path to fresh child processes.
    from psycopg.conninfo import make_conninfo

    require(root.is_absolute(), "expected an absolute fixture root")
    for path in (root, root / "sock"):
        info = path.lstat()
        require(
            stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and info.st_mode & 0o077 == 0,
            "fixture directories must be private and owner-controlled",
        )
    info = (root / "sock" / f".s.PGSQL.{PORT}").lstat()
    require(stat.S_ISSOCK(info.st_mode) and info.st_uid == os.getuid(), "fixture socket is missing")
    return make_conninfo(host=str(root / "sock"), port=PORT, dbname="postgres",
                         user="t06_fixture", connect_timeout=5)


def verify_database(conn):
    actual = conn.execute(
        "SELECT inet_server_addr() IS NULL, current_user, current_setting('server_version'), "
        "current_setting('fsync'), current_setting('synchronous_commit')"
    ).fetchone()
    require(actual[0] and actual[1] == "t06_fixture" and actual[2].startswith("16."),
            "expected the private PostgreSQL 16 test database")
    require(actual[3:] == ("on", "on"), "expected durable database settings")
    return actual[2]


def setup_fixture(conn):
    conn.execute(
        "CREATE TABLE t06_plan_runs (seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY)"
    )
    conn.execute("CREATE TABLE t06_effects (action text PRIMARY KEY, payload text NOT NULL)")
    conn.execute(
        "CREATE TABLE t06_attempts (seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, "
        "action text NOT NULL REFERENCES t06_effects(action), created boolean NOT NULL)"
    )


def create_graph(checkpointer, conninfo, root, mode):
    import psycopg
    from langgraph.graph import END, START, StateGraph

    def plan(state: State):
        require(state.get("decision") == "synthetic-only", "unexpected decision")
        with psycopg.connect(conninfo) as db:
            db.execute("INSERT INTO t06_plan_runs DEFAULT VALUES")
        return {"plan": PLAN, "action": ACTION}

    def effect(state: State):
        require(state.get("plan") == PLAN and state.get("action") == ACTION, "invalid restored plan")
        with psycopg.connect(conninfo) as db:
            created = db.execute(
                "INSERT INTO t06_effects(action, payload) VALUES (%s, %s) "
                "ON CONFLICT (action) DO NOTHING RETURNING action", (ACTION, PAYLOAD),
            ).fetchone() is not None
            previous = db.execute(
                "SELECT payload FROM t06_effects WHERE action = %s", (ACTION,),
            ).fetchone()
            require(previous == (PAYLOAD,), "same action key has a different stored payload")
            db.execute("INSERT INTO t06_attempts(action, created) VALUES (%s, %s)", (ACTION, created))
        if mode == "crash":
            # The transaction is committed. This node deliberately hasn't returned,
            # so LangGraph cannot yet checkpoint its result. The supervisor kills us.
            (root / "committed").touch(exist_ok=False)
            threading.Event().wait()
        return {"result": PAYLOAD}

    graph = StateGraph(State)
    graph.add_node("plan", plan)
    graph.add_node("effect", effect)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "effect")
    graph.add_edge("effect", END)
    return graph.compile(checkpointer=checkpointer)


def worker(root, mode):
    import psycopg
    from langgraph.checkpoint.postgres import PostgresSaver

    conninfo = database_conninfo(root)
    with psycopg.connect(conninfo) as db:
        pg_version = verify_database(db)
        if mode == "crash":
            setup_fixture(db)

    config = {"configurable": {"thread_id": THREAD}}
    with PostgresSaver.from_conn_string(conninfo) as saver:
        if mode == "crash":
            saver.setup()
        app = create_graph(saver, conninfo, root, mode)
        if mode == "crash":
            app.invoke({"decision": "synthetic-only"}, config, durability="sync")
            raise FixtureError("first worker should have been killed before node completion")
        if mode == "resume":
            prior = app.get_state(config)
            with psycopg.connect(conninfo) as db:
                before = db.execute("SELECT action, payload FROM t06_effects").fetchall()
                attempts = db.execute("SELECT action, created FROM t06_attempts ORDER BY seq").fetchall()
            pre = {
                "durable_plan": prior.values == {"decision": "synthetic-only", "plan": PLAN, "action": ACTION},
                "effect_uncheckpointed": tuple(prior.next) == ("effect",),
                "effect_committed_before_kill": before == [(ACTION, PAYLOAD)] and attempts == [(ACTION, True)],
            }
            require(all(pre.values()), "fresh worker did not observe the expected interruption boundary")
            result = app.invoke(None, config, durability="sync")
            require(result.get("result") == PAYLOAD, "resume did not finish")
            return pre
        if mode == "inspect":
            final = app.get_state(config)
            with psycopg.connect(conninfo) as db:
                count = db.execute("SELECT count(*) FROM t06_plan_runs").fetchone()[0]
                effects = db.execute("SELECT action, payload FROM t06_effects").fetchall()
                attempts = db.execute("SELECT action, created FROM t06_attempts ORDER BY seq").fetchall()
            return {
                "postgres_version": pg_version,
                "checks": {
                    "plan_not_replayed": count == 1,
                    "effect_retried": attempts == [(ACTION, True), (ACTION, False)],
                    "effect_not_duplicated": effects == [(ACTION, PAYLOAD)],
                    "completed_checkpoint_read_back": not final.next and final.values == {
                        "decision": "synthetic-only", "plan": PLAN, "action": ACTION, "result": PAYLOAD,
                    },
                },
                "synthetic_effect_rows": len(effects),
                "synthetic_effect_attempts": len(attempts),
            }
    raise FixtureError("unsupported worker mode")


def worker_args(root, mode):
    return [sys.executable, HERE, "_worker", root, mode]


def kill_after_commit(root):
    with (root / "worker-crash.log").open("w") as log:
        proc = subprocess.Popen(
            list(map(str, worker_args(root, "crash"))), env=RUN_ENV,
            stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        )
        try:
            deadline = time.monotonic() + TIMEOUT
            while not (root / "committed").exists():
                require(proc.poll() is None, "first worker exited before committing its synthetic effect")
                require(time.monotonic() < deadline, "first worker did not reach the crash boundary")
                time.sleep(0.05)
            require(proc.poll() is None, "first worker was not alive at the crash boundary")
            proc.kill()
            return proc.wait(timeout=10) == -signal.SIGKILL
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)


def run():
    require(os.name == "posix" and os.geteuid() != 0, "use a non-root POSIX account")
    with tempfile.TemporaryDirectory(prefix="t06-", dir="/tmp") as directory:
        root = Path(directory)
        (root / "sock").mkdir(mode=0o700)
        command([
            pg_command("initdb"), "-D", root / "pgdata", "-U", "t06_fixture",
            "--auth-local=trust", "--auth-host=reject", "--encoding=UTF8", "--no-locale",
        ])
        try:
            pg_control(root, "start")
            killed = kill_after_commit(root)
            require(killed, "first worker was not killed with SIGKILL")
            # A clean stop/start also forces the next worker to read disk-backed
            # checkpoints; this is not a power-loss or distributed failure test.
            pg_control(root, "stop")
            pg_control(root, "start")
            recovered = json.loads(command(worker_args(root, "resume")).stdout)
            receipt = json.loads(command(worker_args(root, "inspect")).stdout)
        finally:
            if pg_control(root, "status", check=False).returncode == 0:
                pg_control(root, "stop")
    checks = {"worker_sigkilled": killed, "postgres_restarted": True, **recovered, **receipt["checks"]}
    return {
        "scenario": "T06",
        "scope": "synthetic worker crash after one local database side effect; no provider",
        "implementation_sha256": hashlib.sha256(HERE.read_bytes()).hexdigest(),
        "versions": {
            "platform": f"{platform.system()} {platform.machine()}",
            "python": platform.python_version(),
            "langgraph": version("langgraph"),
            "langgraph-checkpoint-postgres": version("langgraph-checkpoint-postgres"),
            "psycopg": version("psycopg"),
            "postgresql": receipt["postgres_version"],
        },
        "checks": checks,
        "synthetic_effect_rows": receipt["synthetic_effect_rows"],
        "synthetic_effect_attempts": receipt["synthetic_effect_attempts"],
        "passed": all(checks.values()),
    }


def main():
    try:
        if len(sys.argv) == 1:
            report = run()
            print(json.dumps(report, indent=2, sort_keys=True))
            return 0 if report["passed"] else 1
        if len(sys.argv) == 4 and sys.argv[1] == "_worker" and sys.argv[3] in {"crash", "resume", "inspect"}:
            print(json.dumps(worker(Path(sys.argv[2]), sys.argv[3])))
            return 0
        raise FixtureError("run without arguments to create a disposable fixture")
    except FixtureError as exc:
        print(f"T06 failed: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError, ImportError, subprocess.SubprocessError) as exc:
        # Keep test logs concise and do not echo connection data or environment.
        print(f"T06 failed: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
