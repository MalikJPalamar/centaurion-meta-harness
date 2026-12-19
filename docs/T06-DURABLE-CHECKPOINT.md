# T06 — durable synthetic worker restart

**Expected evidence:** PostgreSQL holds the planning checkpoint, a worker is actually killed with
SIGKILL *after* committing a synthetic side effect but *before* returning from that node, and a
fresh worker resumes the same thread. A separate process reads the finished checkpoint. It sees
one planning call, two effect-node attempts, and **one** effect row; the second attempt was a
conflict-safe no-op. The supervisor also cleanly stops and restarts the isolated PostgreSQL server
after killing the worker.

## Run without touching an existing database

Use an unprivileged POSIX account, Git checkout, Python 3.12 (CI pins 3.12.12) and local PostgreSQL
16 binaries. Need installed package wheels, not a provider account. Create a fresh virtual environment:

    python3 -m venv .venv-t06
    .venv-t06/bin/python -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: -r requirements-t06.txt
    T06_POSTGRES_BIN=/usr/lib/postgresql/16/bin .venv-t06/bin/python benchmarks/t06_durable_checkpoint.py

On machines where initdb and pg_ctl are on PATH, T06_POSTGRES_BIN is optional. For a different
PostgreSQL 16 installation supply its bin directory. The script refuses root and does not accept a
connection string. It initializes its own temporary disk cluster and grants trust only for its
owner-controlled Unix socket directory (0700); TCP is disabled and rejected. The script stops its own
server and removes its temporary files. Complete dependency versions and the install report with wheel
digests are retained by the dedicated GitHub Actions workflow alongside source/commit metadata and
the JSON result. CI also constrains every installed distribution to the tested Linux x86_64/Python 3.12
lock and fails on any inventory drift. For the same Linux environment, add
-c requirements-t06-linux-py312.lock to the local pip command. The lock pins versions, not wheel
hashes; the separate installation report retains those for each run.

## What this proves, and what it does not

LangGraph's synchronous checkpoint commits the plan before the effect starts. The SQL transaction
binds the effect payload and an idempotency key (primary key) in the same PostgreSQL database;
ON CONFLICT DO NOTHING plus an exact payload comparison makes a retry safe in that sink.
The test crosses a real worker process boundary. It is not a two-machine/agent-harness test, power loss
test, or exactly-once claim about email, APIs or other external systems. Such effects need their own
deduplication contract or a transactional outbox with downstream idempotency. No model is invoked and
telemetry is disabled in the benchmark subprocesses.

Sources: [LangGraph checkpointers](https://docs.langchain.com/oss/python/langgraph/checkpointers),
[recovery](https://docs.langchain.com/oss/python/langgraph/fault-tolerance),
[PostgreSQL pg_ctl](https://www.postgresql.org/docs/16/app-pg-ctl.html) and
[PostgresSaver package](https://pypi.org/project/langgraph-checkpoint-postgres/3.3.0/).
Direct packages use upstream licenses: LangGraph/checkpointer are MIT; Psycopg is LGPL-3.0-only;
PostgreSQL uses the PostgreSQL License. See the upstream projects for dependency/distribution terms.
