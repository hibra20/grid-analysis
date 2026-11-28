"""Server control, resource sampling and response decoding shared by the benchmark scripts."""

import json
import os
import struct
import subprocess
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get('BENCH_DATA', ROOT / '.data' / 'full')).resolve()
MANIFEST = json.loads((DATA / 'manifest.json').read_text())
RESULTS = ROOT / 'results'
PORTS = {'python': 8801, 'rust': 8802, 'python-4w': 8803}
BACKENDS = ('python', 'rust')


def command(backend):
    port = str(PORTS[backend])
    if backend == 'rust':
        return [str(ROOT / 'rust_backend/target/release/bench-backend'), port]
    cmd = [str(ROOT / '.venv/bin/python'), '-m', 'uvicorn', 'app:app', '--app-dir', str(ROOT / 'python_backend'),
           '--host', '127.0.0.1', '--port', port, '--log-level', 'warning', '--no-access-log']
    if backend == 'python-4w':
        cmd += ['--workers', '4']
    return cmd


def base(backend):
    return f'http://127.0.0.1:{PORTS[backend]}'


def fetch(url, timeout=600):
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return response.read(), dict(response.headers)


class Sampler(threading.Thread):
    """Memory and CPU time of a process and its children, sampled every `interval` seconds."""

    def __init__(self, pid, interval=0.02):
        super().__init__(daemon=True)
        self.process = psutil.Process(pid)
        self.interval = interval
        self.stop_event = threading.Event()
        self.peak = 0
        self.cpu_start = self.cpu()

    def tree(self):
        try:
            return [self.process, *self.process.children(recursive=True)]
        except psutil.NoSuchProcess:
            return []

    def rss(self):
        total = 0
        for process in self.tree():
            try:
                total += process.memory_info().rss
            except psutil.NoSuchProcess:
                pass
        return total

    def cpu(self):
        total = 0.0
        for process in self.tree():
            try:
                times = process.cpu_times()
                total += times.user + times.system
            except psutil.NoSuchProcess:
                pass
        return total

    def run(self):
        while not self.stop_event.is_set():
            self.peak = max(self.peak, self.rss())
            time.sleep(self.interval)

    def reset(self):
        self.peak = self.rss()
        self.cpu_start = self.cpu()

    def reading(self):
        return {'peak_rss_mb': round(max(self.peak, self.rss()) / 2**20, 1), 'cpu_s': round(self.cpu() - self.cpu_start, 4)}


@contextmanager
def server(backend, env=None):
    """Start a backend, wait until /health answers, yield (info, sampler); stop it afterwards."""
    port = PORTS[backend]
    for connection in psutil.process_iter():
        try:
            if any(c.laddr and c.laddr.port == port and c.status == 'LISTEN' for c in connection.net_connections()):
                raise RuntimeError(f'Port {port} is already in use (pid {connection.pid}).')
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            pass
    environment = {**os.environ, 'BENCH_DATA': str(DATA), **(env or {})}
    log = open(RESULTS / f'server-{backend}.log', 'a')
    spawned = time.perf_counter()
    process = subprocess.Popen(command(backend), env=environment, stdout=log, stderr=log)
    sampler = None
    try:
        while True:
            if process.poll() is not None:
                raise RuntimeError(f'{backend} backend stopped during start; see {log.name}')
            try:
                body, _ = fetch(base(backend) + '/health', timeout=1)
                break
            except OSError:
                time.sleep(0.005)
            if time.perf_counter() - spawned > 180:
                raise RuntimeError(f'{backend} backend did not start')
        info = json.loads(body)
        info['ready_ms'] = (time.perf_counter() - spawned) * 1000
        sampler = Sampler(process.pid)
        info['idle_rss_mb'] = round(sampler.rss() / 2**20, 1)
        sampler.start()
        yield info, sampler
    finally:
        if sampler:
            sampler.stop_event.set()
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        log.close()


def decode_binary(body):
    assert body[:4] == b'GLB1', body[:20]
    length = struct.unpack_from('<I', body, 4)[0]
    header = json.loads(body[8:8 + length])
    at = (8 + length + 7) // 8 * 8
    columns = {}
    for column in header['columns']:
        raw = body[at:at + column['bytes']]
        if column['type'] == 'str':
            data = json.loads(raw)
        else:
            code = {'f64': 'd', 'i32': 'i', 'i64': 'q'}[column['type']]
            data = list(memoryview(raw).cast(code))
            if code == 'd':
                data = [None if v != v else v for v in data]
        assert len(data) == column['length'], (column, len(data))
        columns[column['name']] = data
        at += (column['bytes'] + 7) // 8 * 8
    return {'meta': header['meta'], 'columns': columns}


def loadgen(url, paths, requests, concurrency):
    job = json.dumps({'base': url, 'paths': paths, 'requests': requests, 'concurrency': concurrency})
    done = subprocess.run([str(ROOT / 'rust_backend/target/release/loadgen')], input=job, capture_output=True, text=True,
                          timeout=3600)
    if done.returncode:
        raise RuntimeError('load generator: ' + done.stderr[-2000:])
    report = json.loads(done.stdout)
    failed = [s for s in report['samples'] if s['status'] != 200]
    if failed:
        raise RuntimeError(f'{len(failed)} requests failed, e.g. {failed[0]["status"]} for {paths[failed[0]["path"]]}')
    return report
