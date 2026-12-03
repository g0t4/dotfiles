"""Real asynchronous HTTP, disk reuse, forced regeneration, and stale-result rejection."""
import json
from pathlib import Path
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer
from PySide6.QtGui import QColor, QImage

import image_description as module
from image_description import ImageDescription, cache_key


def pump():
    loop = QEventLoop()
    QTimer.singleShot(30, loop.quit)
    loop.exec()


def until(predicate):
    for _ in range(160):
        pump()
        if predicate():
            return
    raise AssertionError('Async caption did not settle')


requests = []
gate = threading.Event()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        requests.append(body)
        number = len(requests)
        if number == 3:
            gate.wait(5)
        self.send_response(500 if number == 5 else 200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        try:
            self.wfile.write(json.dumps({'choices': [{'message': {'content': f'Caption {number}'}}]}).encode())
        except BrokenPipeError:
            pass


def image(color):
    result = QImage(40, 30, QImage.Format.Format_RGB32)
    result.fill(QColor(color))
    return result


app = QCoreApplication([])
server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    with tempfile.TemporaryDirectory() as directory, patch.dict('os.environ', {'XDG_CACHE_HOME': directory}):
        caption = ImageDescription()
        assert caption.root == Path(directory) / 'pip-rot/inkling'
        caption.url = f'http://127.0.0.1:{server.server_port}/v1'
        caption.timer.setInterval(0)
        seen = []
        caption.changed.connect(seen.append)
        caption.describe(image('red'))
        until(lambda: seen[-1] == 'Caption 1')
        red_key = caption.key
        assert (caption.root / (red_key + '.json')).exists()
        caption.describe(image('red'))
        assert seen[-1] == 'Caption 1' and len(requests) == 1
        caption.describe(image('red'), force=True)
        until(lambda: seen[-1] == 'Caption 2')
        assert requests[0]['model'] == 'inkling-2-mini'
        assert requests[0]['messages'][0]['content'][1]['image_url']['url'].startswith('data:image/jpeg;base64,')
        assert cache_key(b'abc') != cache_key(b'abd')
        assert cache_key(b'abc', 'other') != cache_key(b'abc')
        old = cache_key(b'abc')
        with patch.object(module, 'PROMPT', 'different prompt'):
            assert old != cache_key(b'abc')
        assert old == cache_key(b'abc')
        caption.describe(image('blue'))
        blue_key = caption.key
        until(lambda: len(requests) == 3)
        caption.describe(image('green'))
        until(lambda: seen[-1] == 'Caption 4')
        gate.set()
        for _ in range(6):
            pump()
        assert seen[-1] == 'Caption 4'
        assert not (caption.root / (blue_key + '.json')).exists()
        caption.describe(image('red'))
        assert seen[-1] == 'Caption 2' and len(requests) == 4
        caption.describe(image('white'))
        caption.cancel()
        for _ in range(4):
            pump()
        assert len(requests) == 4
        caption.describe(image('white'))
        error_key = caption.key
        until(lambda: seen[-1].startswith('Inkling unavailable:'))
        assert not (caption.root / (error_key + '.json')).exists()
        blocked_cache = Path(directory) / 'not-a-directory'
        blocked_cache.write_text('occupied')
        caption.root = blocked_cache / 'cache'
        caption.describe(image('black'))
        until(lambda: seen[-1] == 'Caption 6')
        caption.cancel()
finally:
    gate.set()
    server.shutdown()
    server.server_close()
print('PASS: async captions, image payload, XDG cache, cache reuse, regeneration, prompt rollback, cancellation, stale responses')
