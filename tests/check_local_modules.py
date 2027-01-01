"""Check three loopback services. Shiguang uses Omnora --verify-network-media on Windows."""
import concurrent.futures
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit


def check(exe):
    with tempfile.TemporaryDirectory() as scratch:
        env = dict(os.environ, LOCAL_TEST='1', APPDATA=scratch,
                   LOCALAPPDATA=scratch, HOME=scratch, USERPROFILE=scratch, TEMP=scratch, TMP=scratch)
        env.pop('OMNORA_SHIGUANG', None)
        process = subprocess.Popen([exe], env=env, cwd=scratch, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                try:
                    line = pool.submit(process.stdout.readline, 512).result(timeout=30)
                except concurrent.futures.TimeoutError:
                    process.kill()
                    raise
            endpoint = urlsplit(line.decode('ascii').strip())
            assert endpoint.hostname == '127.0.0.1' and endpoint.scheme == 'http' and endpoint.port
            assert len(endpoint.fragment) >= 20
            def post(op, *, token=None, origin=None):
                conn = http.client.HTTPConnection('127.0.0.1', endpoint.port, timeout=8)
                try:
                    headers = {'Content-Type': 'application/json',
                               'Origin': origin or 'http://' + endpoint.netloc,
                               'X-Session': endpoint.fragment if token is None else token}
                    conn.request('POST', '/api/' + op,
                                 body=json.dumps({'op': op}), headers=headers)
                    reply = conn.getresponse()
                    reply.read(65536)
                    return reply.status
                finally:
                    conn.close()
            op = 'ping'
            assert post(op, token='') in (401, 403)
            assert post(op, token='stale') in (401, 403)
            assert post(op, origin='http://example.invalid') in (401, 403)
            assert post(op) == 200
            assert post('exit') == 200
            assert process.wait(timeout=18) == 0
            with socket.socket() as probe:
                probe.settimeout(2)
                assert probe.connect_ex(('127.0.0.1', endpoint.port)) != 0
            print('PASS', exe.name, 'authentication, origin, shutdown, port release', flush=True)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdout.close()


if __name__ == '__main__':
    root = Path(sys.argv[1]).resolve(strict=True)
    for module in ('modules/Feidu.exe', 'modules/Lueying.exe', 'modules/Zhaixing.exe'):
        check(root / module)
