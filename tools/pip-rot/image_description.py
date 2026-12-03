"""Asynchronous Inkling captions with content-addressed XDG caching."""
import base64
import hashlib
import json
import os
from pathlib import Path

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QObject, QSaveFile, QTimer, Qt, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

MODEL = 'inkling-2-mini'
PROMPT = ('Describe what this image shows in one or two concise sentences, at most 40 words. '
          'Help identify its contents quickly. Mention readable text if useful. '
          'Do not invent details or explain your reasoning.')


def cache_key(jpeg, model=MODEL):
    return hashlib.sha256(model.encode() + b'\0' + PROMPT.encode() + b'\0' + bytes(jpeg)).hexdigest()


class ImageDescription(QObject):
    changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.manager = QNetworkAccessManager(self)
        self.reply = None
        self.generation = 0
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(400)
        self.timer.timeout.connect(self.request)
        self.jpeg = b''
        self.model = os.environ.get('PIP_ROT_INKLING_MODEL', MODEL)
        self.url = os.environ.get('PIP_ROT_INKLING_URL', 'http://build21.lan:8017/v1').rstrip('/')
        self.root = Path(os.environ.get('XDG_CACHE_HOME', str(Path.home() / '.cache'))) / 'pip-rot/inkling'

    def cancel(self):
        self.generation += 1
        self.timer.stop()
        reply, self.reply = self.reply, None
        if reply is not None:
            reply.abort()

    def describe(self, image, force=False):
        self.cancel()
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if max(image.width(), image.height()) > 1024:
            image = image.scaled(1024, 1024, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        if not image.save(buffer, 'JPEG', 85):
            self.changed.emit('Inkling: could not encode image')
            return
        self.jpeg = bytes(data)
        self.key = cache_key(self.jpeg, self.model)
        try:
            if force:
                raise ValueError('Regenerate requested')
            answer = json.loads((self.root / (self.key + '.json')).read_text())['answer']
            if isinstance(answer, str) and answer.strip():
                self.changed.emit(answer)
                return
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.changed.emit('Asking Inkling…')
        self.timer.start()

    def request(self):
        generation, key = self.generation, self.key
        request = QNetworkRequest(QUrl(self.url + '/chat/completions'))
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, 'application/json')
        request.setTransferTimeout(45000)
        payload = {'model': self.model, 'max_tokens': 256, 'reasoning_effort': 'none',
                   'messages': [{'role': 'user', 'content': [
                       {'type': 'text', 'text': PROMPT},
                       {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + base64.b64encode(self.jpeg).decode()}}
                   ]}]}
        reply = self.manager.post(request, json.dumps(payload).encode())
        self.reply = reply

        def finished():
            if generation != self.generation:
                reply.deleteLater()
                return
            self.reply = None
            try:
                if reply.error() != QNetworkReply.NetworkError.NoError:
                    raise ValueError(reply.errorString())
                answer = json.loads(bytes(reply.readAll()))['choices'][0]['message']['content']
                if not isinstance(answer, str) or not answer.strip():
                    raise ValueError('No description returned')
                answer = answer.strip()
                try:
                    self.root.mkdir(parents=True, exist_ok=True)
                    file = QSaveFile(str(self.root / (key + '.json')))
                    if file.open(QIODevice.OpenModeFlag.WriteOnly):
                        file.write(json.dumps({'answer': answer, 'model': self.model, 'prompt': PROMPT}).encode())
                        file.commit()
                except OSError:
                    pass
                self.changed.emit(answer)
            except (ValueError, KeyError, IndexError, TypeError) as error:
                self.changed.emit(f'Inkling unavailable: {str(error)[:160]}')
            finally:
                reply.deleteLater()

        reply.finished.connect(finished)
