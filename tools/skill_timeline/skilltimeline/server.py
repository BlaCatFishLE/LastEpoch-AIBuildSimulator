"""Local, buildless test UI served with the Python standard library."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import InputError, simulate
from .validation import validate

ROOT = Path(__file__).resolve().parents[1]
ASSETS = Path(__file__).parent/'web'


def example_files():
    return {p.relative_to(ROOT/'examples').as_posix(): p for p in (ROOT/'examples').glob('*/*.input.json')}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def respond(self, status, body, content_type='application/json; charset=utf-8'):
        data = json.dumps(body, ensure_ascii=False, allow_nan=False).encode('utf-8') if content_type.startswith('application/json') else body
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        request = urlsplit(self.path)
        static = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'), '/style.css': ('style.css', 'text/css'),
                  '/ui-model.mjs': ('ui-model.mjs', 'text/javascript')}
        if request.path in static:
            filename, content_type = static[request.path]
            self.respond(200, (ASSETS/filename).read_bytes(), content_type+'; charset=utf-8')
        elif request.path == '/api/examples':
            labels = {'01-manual-hit':'01 · 手动命中', '02-manual-conflict':'02 · 手动冲突',
                      '03-buff-boundary':'03 · Buff 边界', '04-dynamic-cooldown':'04 · 动态冷却',
                      '05-periodic-snapshot':'05 · 持续伤害快照', '06-fixed-interval':'06 · 固定间隔',
                      '07-maintain-buff':'07 · 自动续 Buff', '08-charge-forced':'08 · 强制充能'}
            rows = []
            for key, p in sorted(example_files().items()):
                name = json.loads(p.read_text(encoding='utf-8'))['name']
                rows.append(dict(id=key, name=labels.get(name, name)))
            self.respond(200, rows)
        elif request.path == '/api/example':
            path = example_files().get(parse_qs(request.query).get('id', [''])[0])
            self.respond(200, json.loads(path.read_text(encoding='utf-8'))) if path else self.respond(404, dict(error='未找到示例'))
        else:
            self.respond(404, dict(error='未找到页面'))

    def do_POST(self):
        if self.path not in ('/api/simulate', '/api/validate'):
            self.respond(404, dict(error='未找到接口'))
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            document = json.loads(self.rfile.read(size).decode('utf-8'))
            if self.path == '/api/validate':
                validate(document)
                self.respond(200, document)  # Preserve explicit settings; runtime normalization is private.
            else:
                self.respond(200, simulate(document))
        except (InputError, ValueError, TypeError) as exc:
            self.respond(400, dict(error=str(exc), field=getattr(exc, 'field', None)))


def make_server(port=8871):
    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def serve(port=8871):
    server = make_server(port)
    print(f'SkillTimeline: http://127.0.0.1:{server.server_port}/', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
