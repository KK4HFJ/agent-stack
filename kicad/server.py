"""Headless KiCad runner: a fixed set of kicad-cli jobs over HTTP, for n8n.

POST /job  (Authorization: Bearer $KICAD_RUNNER_TOKEN)
  {"jobs": ["drc", "gerbers", "render"], "zip_b64": "<project zip>", "board": "x.kicad_pcb"?, "schematic": "x.kicad_sch"?}
-> {"ok": bool, "results": {job: {"ok", "returncode", "log"}}, "drc": {...}?, "erc": {...}?, "outputs_zip_b64": "..."}
GET /health -> kicad-cli version (no token).

Only the jobs below can run, with fixed arguments; nothing from the request reaches a shell. Uploaded zips are
checked for path tricks and size before they are unpacked into a throwaway folder.
"""
import base64
import hmac
import io
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOKEN = os.environ.get('KICAD_RUNNER_TOKEN', '')
PORT = int(os.environ.get('KICAD_RUNNER_PORT', '8080'))
MAX_BODY = 60 * 1024 * 1024          # request (base64 zip)
MAX_UNPACKED = 300 * 1024 * 1024     # all files in the zip together
MAX_FILES = 2000
JOB_TIMEOUT = 600
CLI = 'kicad-cli'


def _jobs(board, sch, out):
    b, s = str(board) if board else None, str(sch) if sch else None
    g = out / 'gerbers'
    return {
        'drc': [[CLI, 'pcb', 'drc', '--format', 'json', '--severity-all', '--output', str(out / 'drc.json'), b]] if b else None,
        'erc': [[CLI, 'sch', 'erc', '--format', 'json', '--severity-all', '--output', str(out / 'erc.json'), s]] if s else None,
        'gerbers': [[CLI, 'pcb', 'export', 'gerbers', '--output', str(g) + '/', b],
                    [CLI, 'pcb', 'export', 'drill', '--output', str(g) + '/', b]] if b else None,
        'render': [[CLI, 'pcb', 'render', '--side', side, '--quality', 'high', '--width', '1600', '--height', '1200',
                    '--output', str(out / f'render_{side}.png'), b] for side in ('top', 'bottom')] if b else None,
        'step': [[CLI, 'pcb', 'export', 'step', '--output', str(out / 'board.step'), b]] if b else None,
        'bom': [[CLI, 'sch', 'export', 'bom', '--output', str(out / 'bom.csv'), s]] if s else None,
        'netlist': [[CLI, 'sch', 'export', 'netlist', '--format', 'kicadxml', '--output', str(out / 'netlist.xml'), s]]
        if s else None,
    }


ALLOWED = ('drc', 'erc', 'gerbers', 'render', 'step', 'bom', 'netlist')


def _unpack(data, dest):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = z.infolist()
        if len(infos) > MAX_FILES:
            raise ValueError('too many files in the zip')
        if sum(i.file_size for i in infos) > MAX_UNPACKED:
            raise ValueError('zip unpacks too large')
        root = dest.resolve()
        for i in infos:
            target = (dest / i.filename).resolve()
            if root not in target.parents and target != root:
                raise ValueError(f'bad path in zip: {i.filename}')
            if i.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as src, open(target, 'wb') as dst:
                shutil.copyfileobj(src, dst)


def _pick(work, name, suffix):
    if name:
        p = (work / name).resolve()
        if work.resolve() not in p.parents or p.suffix != suffix or not p.is_file():
            raise ValueError(f'{name} is not a {suffix} file in the zip')
        return p
    found = sorted(p for p in work.rglob(f'*{suffix}') if not p.name.startswith('_autosave'))
    if len(found) > 1:
        raise ValueError(f'several {suffix} files; name one: ' + ', '.join(str(p.relative_to(work)) for p in found))
    return found[0] if found else None


def run(req):
    jobs = req.get('jobs') or []
    if not jobs or any(j not in ALLOWED for j in jobs):
        raise ValueError('jobs must be a list from: ' + ', '.join(ALLOWED))
    data = base64.b64decode(req.get('zip_b64') or '', validate=True)
    with tempfile.TemporaryDirectory(prefix='kicad-') as tmp:
        work, out = Path(tmp) / 'in', Path(tmp) / 'out'
        work.mkdir()
        out.mkdir()
        _unpack(data, work)
        board = _pick(work, req.get('board'), '.kicad_pcb')
        sch = _pick(work, req.get('schematic'), '.kicad_sch')
        table = _jobs(board, sch, out)
        results, ok = {}, True
        for j in jobs:
            cmds = table[j]
            if cmds is None:
                results[j] = {'ok': False, 'returncode': None, 'log': f'{j} needs a {"schematic" if j in ("erc", "bom", "netlist") else "board"} in the zip'}
                ok = False
                continue
            log, rc = [], 0
            for c in cmds:
                p = subprocess.run(c, cwd=work, capture_output=True, text=True, timeout=JOB_TIMEOUT,
                                   env=dict(os.environ, HOME=tmp))
                log.append(' '.join(Path(x).name if x.startswith(tmp) else x for x in c))
                log.append((p.stdout + p.stderr).replace(tmp, '')[-4000:])
                rc = rc or p.returncode
            results[j] = {'ok': rc == 0, 'returncode': rc, 'log': '\n'.join(log)}
            ok = ok and rc == 0
        reply = {'ok': ok, 'results': results, 'board': board.name if board else None,
                 'schematic': sch.name if sch else None}
        for rep in ('drc', 'erc'):
            f = out / f'{rep}.json'
            if f.is_file():
                reply[rep] = json.loads(f.read_text(encoding='utf-8'))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for f in sorted(out.rglob('*')):
                if f.is_file():
                    z.write(f, f.relative_to(out))
        reply['outputs_zip_b64'] = base64.b64encode(buf.getvalue()).decode()
        return reply


class Handler(BaseHTTPRequestHandler):
    server_version = 'kicad-runner'

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != '/health':
            return self._send(404, {'error': 'not found'})
        v = subprocess.run([CLI, 'version'], capture_output=True, text=True, timeout=30)
        self._send(200, {'ok': v.returncode == 0, 'kicad': v.stdout.strip()})

    def do_POST(self):
        if self.path != '/job':
            return self._send(404, {'error': 'not found'})
        got = (self.headers.get('Authorization') or '').encode()
        if not hmac.compare_digest(got, f'Bearer {TOKEN}'.encode()):
            return self._send(401, {'error': 'unauthorized'})
        n = int(self.headers.get('Content-Length') or 0)
        if n <= 0 or n > MAX_BODY:
            return self._send(413, {'error': f'body must be 1..{MAX_BODY} bytes'})
        try:
            self._send(200, run(json.loads(self.rfile.read(n))))
        except (ValueError, KeyError, zipfile.BadZipFile, json.JSONDecodeError) as e:
            self._send(400, {'error': str(e)})
        except subprocess.TimeoutExpired:
            self._send(504, {'error': f'a job took longer than {JOB_TIMEOUT} s'})

    def log_message(self, fmt, *args):
        pass


if __name__ == '__main__':
    if len(TOKEN) < 24:
        raise SystemExit('KICAD_RUNNER_TOKEN must be 24+ random characters')
    ThreadingHTTPServer(('0.0.0.0', PORT), Handler).serve_forever()
