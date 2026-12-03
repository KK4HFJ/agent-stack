"""Smoke tests for the agent stack images, run by CI against containers on one Docker network:
gate (published on 127.0.0.1:8080), browser, kicad. Fails loudly; prints what it checked."""
import asyncio
import base64
import io
import json
import os
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

GATE = 'http://127.0.0.1:8080'
KT, BT = os.environ['KICAD_RUNNER_TOKEN'], os.environ['BROWSER_MCP_TOKEN']
VIEW = base64.b64encode(f"{os.environ['VIEW_USER']}:{os.environ['VIEW_PASSWORD']}".encode()).decode()


def req(path, body=None, headers=None, method=None):
    r = urllib.request.Request(GATE + path, data=body, method=method or ('POST' if body else 'GET'),
                               headers=headers or {})
    try:
        with urllib.request.urlopen(r, timeout=900) as x:
            return x.status, x.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def check(name, cond, extra=''):
    print(('PASS ' if cond else 'FAIL ') + name + (f'  ({extra})' if extra else ''))
    if not cond:
        sys.exit(1)


# ---- gate: who gets in
check('browser MCP without token -> 401', req('/browser/mcp', b'{}', {'content-type': 'application/json'})[0] == 401)
check('browser MCP wrong token -> 401', req('/browser/mcp', b'{}', {'content-type': 'application/json',
      'authorization': 'Bearer wrong-wrong-wrong-wrong-wrong'})[0] == 401)
check('viewer without password -> 401', req('/view/vnc.html')[0] == 401)
c, page = req('/view/vnc.html', headers={'authorization': 'Basic ' + VIEW})
check('viewer with password -> noVNC page', c == 200 and b'noVNC' in page, c)
check('unknown path -> 404', req('/nothing')[0] == 404)

# ---- kicad: the LED board through DRC, Gerbers and renders in the real KiCad 10
c, body = req('/kicad/job', b'{}', {'authorization': 'Bearer wrong-wrong-wrong-wrong-wrong'})
check('kicad wrong token -> 401', c == 401)
buf = io.BytesIO()
with zipfile.ZipFile(buf, 'w') as z:
    z.write(Path(__file__).with_name('test-led.kicad_pcb'), 'test-led/test-led.kicad_pcb')
job = {'jobs': ['drc', 'gerbers', 'render'], 'zip_b64': base64.b64encode(buf.getvalue()).decode()}
c, body = req('/kicad/job', json.dumps(job).encode(), {'authorization': 'Bearer ' + KT,
              'content-type': 'application/json'})
r = json.loads(body)
for j, res in r.get('results', {}).items():
    print(f'--- {j} (rc {res["returncode"]})\n{res["log"][-1500:]}')
check('kicad jobs ran', c == 200 and all(v['ok'] for v in r['results'].values()), c)
names = zipfile.ZipFile(io.BytesIO(base64.b64decode(r['outputs_zip_b64']))).namelist()
print('outputs:', names)
check('gerbers + drill made', any(n.endswith('.gbr') for n in names) and any(n.endswith('.drl') for n in names))
check('top and bottom renders made', 'render_top.png' in names and 'render_bottom.png' in names)
check('DRC report parsed', isinstance(r.get('drc'), dict), 'violations: %d' % len(r.get('drc', {}).get('violations', [])))


# ---- browser: a real page through the gate with an MCP client
async def browse():
    from mcp import ClientSession
    from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
    client = create_mcp_http_client(headers={'authorization': 'Bearer ' + BT})
    async with client, streamable_http_client(GATE + '/browser/mcp', http_client=client) as (rd, wr), \
            ClientSession(rd, wr) as s:
        await s.initialize()
        tools = {t.name for t in (await s.list_tools()).tools}
        res = await s.call_tool('browser_navigate', {'url': 'https://example.com'})
        text = ' '.join(getattr(c, 'text', '') for c in res.content)
        return tools, text

tools, text = asyncio.run(browse())
check('browser MCP lists browser_navigate', 'browser_navigate' in tools, len(tools))
check('browser opened example.com', 'Example Domain' in text, text[:200].replace('\n', ' '))
print('all smoke tests passed')
