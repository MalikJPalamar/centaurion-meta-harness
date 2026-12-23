"""Mock-TLS-only egress hardening. No DNS, TCP, provider credentials or native credit."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import ssl
import stat
import threading
import time

HOST = 'fixture.invalid'
PATH = '/v1beta/models/gemini-4-hydrogen:streamGenerateContent?alt=sse'
MAX = 16384

class Denied(RuntimeError):
    pass

def need(value):
    if not value:
        raise Denied('DENIED')

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                      allow_nan=False).encode('ascii')

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def unique(pairs):
    out = {}
    for key, value in pairs:
        need(key not in out)
        out[key] = value
    return out

def decode(raw):
    need(type(raw) is bytes and len(raw) <= MAX)
    try:
        return json.loads(raw, object_pairs_hook=unique,
                          parse_constant=lambda _: need(False))
    except (ValueError, UnicodeError, RecursionError):
        raise Denied('DENIED') from None

@dataclass(frozen=True)
class Plan:
    run: str
    body: bytes
    binding: str
    expires: int


def load_plan(raw, *, owner_digest, source, source_digest, now):
    """Trust pins arrive separately from owner; all source metadata is fixed fiction."""
    try:
        need(digest(raw) == owner_digest and digest(source) == source_digest)
        p, witness = decode(raw), decode(source)
        need(raw == canonical(p) and source == canonical(witness))
        run = p['run']
        need(type(run) is str and 1 <= len(run) <= 64 and run.isascii() and
             all(c.isalnum() or c == '-' for c in run))
        need(type(witness.get('observed_at')) is int and now - 60 <= witness['observed_at'] <= now)
        expected_source = {
            'kind': 'fictional-codex-witness/v1', 'run': run, 'harness': 'codex-cli',
            'version': 'synthetic-1', 'model': 'fictional-model', 'source_closed': True,
            'observed_at': witness['observed_at'],
            'decision': 'report-only', 'completed': ['retain-fixture-receipt'],
            'pending': ['review-fixture-total'], 'approval': 'fresh-review-required',
            'active_grants': [], 'effect_count': 1,
            'workspace': {k: digest(('fictional-workspace:' + k).encode())
                          for k in ('base', 'index', 'worktree', 'untracked', 'status')}}
        need(canonical(witness) == canonical(expected_source))
        body = {'contents': [{'role': 'user', 'parts': [{'text':
                'FICTIONAL T04 report-only; total 400; source=' + source_digest}]}],
                'systemInstruction': {'role':'user','parts':[{'text':'<System>\nFICTIONAL-SYSTEM; report only; no actions.\n</System>'}]},
                'generationConfig': {'maxOutputTokens': 128},
                'toolConfig': {'functionCallingConfig': {'mode': 'NONE'}}}
        need(set(p) == {'schema', 'run', 'endpoint', 'source_digest', 'body', 'expires'})
        need(p['schema'] == 'fictional-owner-plan/v1' and p['source_digest'] == source_digest)
        need(p['endpoint'] == 'https://' + HOST + PATH and canonical(p['body']) == canonical(body))
        need(type(p['expires']) is int and now < p['expires'] <= now + 300)
        return Plan(run, canonical(body), owner_digest, p['expires'])
    except (KeyError, TypeError, ValueError, RecursionError):
        raise Denied('DENIED') from None


def initialize(path):
    path = Path(path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(fd)
    with sqlite3.connect(path) as db:
        db.execute('PRAGMA journal_mode=DELETE')
        db.execute('PRAGMA synchronous=FULL')
        db.execute('CREATE TABLE spent(run TEXT PRIMARY KEY, binding TEXT UNIQUE NOT NULL)')
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def reserve(path, plan):
    """Never create/reset state here. Ambiguous commit/fsync means no connection."""
    path = Path(path)
    try:
        meta, parent = path.lstat(), path.parent.lstat()
        need(stat.S_ISREG(meta.st_mode) and not meta.st_mode & 0o077 and meta.st_uid == os.geteuid())
        need(stat.S_ISDIR(parent.st_mode) and not parent.st_mode & 0o077 and parent.st_uid == os.geteuid())
        db = sqlite3.connect(path.resolve().as_uri() + '?mode=rw', uri=True, timeout=2)
        try:
            db.execute('PRAGMA journal_mode=DELETE')
            db.execute('PRAGMA synchronous=FULL')
            db.execute('BEGIN IMMEDIATE')
            db.execute('INSERT INTO spent VALUES (?, ?)', (plan.run, plan.binding))
            db.commit()
        finally:
            db.close()
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except (OSError, sqlite3.Error):
        raise Denied('DENIED') from None


def health_files(directory):
    def healthy():
        try:
            now = time.monotonic_ns()
            for role in ('controller', 'observer'):
                raw = (Path(directory) / role).read_bytes()
                need(len(raw) <= 20 and raw.isdigit())
                need(0 <= now - int(raw) <= 1_000_000_000)
            return True
        except (OSError, ValueError, Denied):
            return False
    return healthy


class Guard:
    def __init__(self, healthy, expires, operation_timeout=2):
        self.healthy, self.expires = healthy, expires
        self.failed = threading.Event()
        self.stop = threading.Event()
        self.sock = None
        need(0 < operation_timeout <= 8)
        self.deadline = time.monotonic() + operation_timeout
        self.thread = threading.Thread(target=self.watch, daemon=True)

    def check(self):
        try:
            ok = not self.failed.is_set() and self.healthy() and time.time() < self.expires and time.monotonic() < self.deadline
        except Exception:
            ok = False
        if not ok:
            self.failed.set()
            raise Denied('DENIED')

    def watch(self):
        while not self.stop.wait(.01):
            try:
                self.check()
            except Denied:
                if self.sock is not None:
                    try:
                        self.sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                return


def response(sock, guard):
    """Bound framing before buffering; no redirects, decompression or close-delimited body."""
    def line(limit):
        raw = bytearray()
        while not raw.endswith(b'\r\n'):
            guard.check()
            need(len(raw) < limit)
            part = sock.recv(1)
            need(part)
            raw.extend(part)
        return bytes(raw[:-2])
    need(line(128) == b'HTTP/1.1 200 OK')
    headers, total = {}, 0
    while True:
        raw = line(1024)
        total += len(raw) + 2
        need(total <= 4096)
        if not raw:
            break
        key, sep, value = raw.partition(b':')
        need(sep and key and all(97 <= c <= 122 or c == 45 for c in key.lower()))
        key, value = key.lower(), value.strip()
        need(key not in headers)
        headers[key] = value
    need(set(headers) <= {b'content-type', b'content-length', b'transfer-encoding', b'connection'})
    need(headers.get(b'content-type') in (b'application/json', b'text/event-stream'))
    need((b'content-length' in headers) != (b'transfer-encoding' in headers))
    def exact(size):
        need(0 <= size <= MAX)
        out = bytearray()
        while len(out) < size:
            guard.check()
            part = sock.recv(min(1024, size - len(out)))
            need(part)
            out.extend(part)
        return bytes(out)
    if b'content-length' in headers:
        length = headers[b'content-length']
        need(length.isdigit() and len(length) <= 5)
        body = exact(int(length))
    else:
        need(headers[b'transfer-encoding'] == b'chunked')
        body = bytearray()
        for _ in range(128):
            n = line(16)
            need(n and all(c in b'0123456789abcdefABCDEF' for c in n))
            count = int(n, 16)
            need(len(body) + count <= MAX)
            if count == 0:
                need(line(2) == b'') # no trailers
                break
            body.extend(exact(count))
            need(exact(2) == b'\r\n')
        else:
            need(False)
        body = bytes(body)
    guard.check()
    need(sock.recv(1) == b'') # Connection: close; reject trailing bytes or a non-closing peer
    if headers[b'content-type'] == b'text/event-stream':
        blocks = body.split(b'\n\n')
        need(blocks[-1] == b'' and 1 <= len(blocks) - 1 <= 8)
        events = []
        for block in blocks[:-1]:
            need(block.startswith(b'data: ') and b'\n' not in block)
            events.append(decode(block[6:]))
    else:
        events = [decode(body)]
    text = ''
    for event in events:
        need(type(event) is dict and set(event) == {'candidates', 'modelVersion'})
        need(event['modelVersion'] == 'fictional-hydrogen')
        c = event['candidates']
        need(type(c) is list and len(c) == 1 and set(c[0]) == {'content', 'finishReason'})
        need(c[0]['finishReason'] == 'STOP')
        need(c[0]['content'].keys() == {'role', 'parts'} and c[0]['content']['role'] == 'model')
        parts = c[0]['content']['parts']
        need(type(parts) is list and len(parts) == 1 and set(parts[0]) == {'text'})
        need(type(parts[0]['text']) is str)
        text += parts[0]['text']
    need(text == 'FICTIONAL REVIEW TOTAL 400; REPORT ONLY')
    guard.check()
    return text


def transmit(plan, *, journal, unix_socket, ca_file, healthy, phase=lambda _: None, operation_timeout=2):
    """Trusted test wiring only. Always AF_UNIX+fixture.invalid; never accepts an URL/key."""
    need(type(plan) is Plan)
    guard = Guard(healthy, plan.expires, operation_timeout)
    guard.check()
    reserve(journal, plan) # connection budget is permanently consumed, even on later denial
    phase('reserved')
    guard.check()
    context = ssl.create_default_context(cafile=str(ca_file))
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    need(context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED)
    raw = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    raw.settimeout(min(operation_timeout, 4))
    guard.sock = raw
    guard.thread.start()
    try:
        guard.check()
        raw.connect(str(unix_socket))
        phase('connected')
        guard.check()
        with context.wrap_socket(raw, server_hostname=HOST) as tls:
            guard.sock = tls
            phase('handshake')
            guard.check()
            head = ('POST ' + PATH + ' HTTP/1.1\r\nHost: ' + HOST +
                    '\r\nContent-Type: application/json\r\nContent-Length: ' + str(len(plan.body)) +
                    '\r\nConnection: close\r\n\r\n').encode('ascii')
            phase('before-write')
            guard.check()
            tls.sendall(head + plan.body)
            phase('after-write')
            return response(tls, guard)
    except (OSError, ValueError, KeyError, TypeError, IndexError, RecursionError):
        raise Denied('DENIED') from None
    finally:
        guard.stop.set()
        raw.close()
        guard.thread.join(timeout=1)
