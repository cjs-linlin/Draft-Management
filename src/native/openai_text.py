"""Bounded, asynchronous OpenAI-compatible chat prompt assistance.

Works with any OpenAI-compatible /chat/completions service, including intranet
HTTP endpoints without authentication. No paid retries or credential logs.
"""
from __future__ import annotations

import json
import threading
import weakref
from urllib.parse import urlsplit, urlunsplit

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from volcengine_images import _SafeError, _public_error, _response_error

MAX_PROMPT_CHARS = 8000
MAX_PAGE_CHARS = 8000
MAX_REQUEST_BYTES = 128 * 1024
MAX_RESPONSE_BYTES = 1024 * 1024
TOTAL_TIMEOUT_MS = 120_000
IDLE_TIMEOUT_MS = 30_000

_FALLBACK_TEMPLATE = "请生成具体、清晰、可直接用于 AI 绘图的画面描述提示词。"


def _validate_endpoint(value: str):
    """Allow http:// and https:// for intranet endpoints; reject unsafe URL shapes."""
    if (not isinstance(value, str) or not value or len(value) > 8192
            or any(ord(c) < 33 for c in value) or "\\" in value):
        raise _SafeError("文本 AI 地址无效。")
    try:
        parsed = urlsplit(value)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.fragment or parsed.port == 0 or not QUrl(value).isValid()):
            raise ValueError
        return parsed
    except ValueError:
        raise _SafeError("文本 AI 地址须为有效的 HTTP(S) 地址。") from None


def _base_url(endpoint: str) -> str:
    """Return the BASE_URL part; a bare host gets the conventional /v1 prefix."""
    value = endpoint.rstrip("/")
    suffix = "/chat/completions"
    if value.endswith(suffix):
        # An explicit full endpoint is honoured verbatim; do not insert /v1.
        return value[:-len(suffix)].rstrip("/")
    parsed = urlsplit(value)
    if parsed.path in ("", "/"):
        value = urlunsplit((parsed.scheme, parsed.netloc, "/v1", "", ""))
    return value.rstrip("/")


def chat_endpoint(endpoint: str) -> str:
    value = endpoint.rstrip("/")
    if value.endswith("/chat/completions"):
        return value
    return _base_url(value) + "/chat/completions"


def models_endpoint(endpoint: str) -> str:
    return _base_url(endpoint) + "/models"


def build_messages(style_template: str, source_text: str, expand_existing: bool) -> list[dict]:
    """Build chat messages from the selected style preset template and page text."""
    if not isinstance(style_template, str) or not isinstance(source_text, str):
        raise ValueError("提示词内容无效。")
    source = source_text.strip()
    if not source:
        raise ValueError("缺少提示词或页面文字。")
    template = style_template.strip() or _FALLBACK_TEMPLATE
    system = ("你是中文 AI 绘图提示词助手。只输出可直接用于文生图的提示词正文，"
              "不要解释、不要标题、不要代码块。\n风格/画面要求（必须遵循）：\n" + template)
    if expand_existing:
        user = "请把下面这段简短描述结合风格要求扩写为完整、具体的提示词：\n" + source[:MAX_PROMPT_CHARS]
    else:
        user = "请阅读以下草稿文字，提炼核心主题与要点，结合风格要求生成一段完整的配图提示词：\n" + source[:MAX_PAGE_CHARS]
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def parse_response(raw) -> str:
    try:
        document = json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        raise _SafeError("服务返回了无效的JSON。") from None
    if isinstance(document, dict) and document.get("error"):
        detail = _response_error(document)
        raise _SafeError("平台返回：" + (detail or "服务返回失败状态。"))
    try:
        content = document["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise _SafeError("服务返回内容不完整。") from None
    if not isinstance(content, str) or not content.strip():
        raise _SafeError("服务未返回提示词内容。")
    text = content.strip()
    if len(text) > MAX_PROMPT_CHARS + 2000:
        text = text[:MAX_PROMPT_CHARS]
    return text.strip()


class TextOperation(QObject):
    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, client, endpoint, api_key, model="", messages=None, probe=False):
        super().__init__(client)
        self._client = weakref.proxy(client)
        self._endpoint, self._key, self._model = endpoint, api_key, model
        self._messages, self._probe = messages, probe
        self._secret = api_key if isinstance(api_key, str) else ""
        self._terminal = False
        self._cancelled = threading.Event()
        self.destroyed.connect(lambda: self._cancelled.set())
        self._reply = None
        self._buffer = bytearray()
        self._limit = MAX_RESPONSE_BYTES if not probe else 1024 * 1024
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self._finish(error="请求超时，请稍后手动重试。"))
        self._start_timer = QTimer(self)
        self._start_timer.setSingleShot(True)
        self._start_timer.timeout.connect(self._start)
        self._start_timer.start(0)

    def cancel(self):
        if not self._terminal:
            self._finish(error="已取消。")

    @Slot()
    def _start(self):
        if self._terminal:
            return
        try:
            if self._client._closed:
                raise _SafeError("文本 AI 服务已关闭。")
            parsed = _validate_endpoint(self._endpoint)
            if (self._key and (not isinstance(self._key, str) or len(self._key) > 8192
                               or any(ord(c) < 33 or ord(c) > 126 for c in self._key))):
                raise _SafeError("请先在AI设置中配置有效的API密钥。")
            self._timer.start(TOTAL_TIMEOUT_MS)
            if self._probe:
                if parsed.query:
                    raise _SafeError("该地址不支持无生成检测，鉴权未确认。")
                self._send(models_endpoint(self._endpoint), "GET", None)
                return
            model = self._model.strip() if isinstance(self._model, str) else ""
            if not model or len(model) > 256 or any(ord(c) < 33 for c in model):
                raise _SafeError("文本 AI 模型无效。")
            if not isinstance(self._messages, list) or not self._messages:
                raise _SafeError("请填写提示词内容。")
            body = json.dumps({"model": model, "messages": self._messages, "stream": False},
                              ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if len(body) > MAX_REQUEST_BYTES:
                raise _SafeError("提示词内容过长，请精简当前页文字。")
            self._send(chat_endpoint(self._endpoint), "POST", body)
        except _SafeError as exc:
            self._finish(error=str(exc))

    def _send(self, url, method, payload):
        try:
            _validate_endpoint(url)
        except _SafeError as exc:
            self._finish(error=str(exc))
            return
        request = QNetworkRequest(QUrl(url))
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setAttribute(QNetworkRequest.Attribute.CacheLoadControlAttribute,
                             QNetworkRequest.CacheLoadControl.AlwaysNetwork)
        request.setAttribute(QNetworkRequest.Attribute.CacheSaveControlAttribute, False)
        for attribute in (QNetworkRequest.Attribute.CookieLoadControlAttribute,
                          QNetworkRequest.Attribute.CookieSaveControlAttribute,
                          QNetworkRequest.Attribute.AuthenticationReuseAttribute):
            request.setAttribute(attribute, QNetworkRequest.LoadControl.Manual)
        request.setTransferTimeout(IDLE_TIMEOUT_MS)
        request.setDecompressedSafetyCheckThreshold(1024 * 1024)
        request.setRawHeader(b"Accept-Encoding", b"identity")
        if self._key:
            request.setRawHeader(b"Authorization", b"Bearer " + self._key.encode("ascii"))
        self._key = ""
        manager = self._client._manager
        self._buffer = bytearray()
        if method == "POST":
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
            reply = manager.post(request, payload)
        else:
            reply = manager.get(request)
        self._reply = reply
        reply.setReadBufferSize(min(self._limit + 1, 256 * 1024))
        reply.metaDataChanged.connect(self._headers)
        reply.readyRead.connect(self._read)
        reply.sslErrors.connect(lambda _errors: self._finish(error="TLS证书校验失败，连接已停止。"))
        reply.finished.connect(self._received)

    @Slot()
    def _headers(self):
        if self._terminal or self._reply is None:
            return
        length = self._reply.header(QNetworkRequest.KnownHeaders.ContentLengthHeader)
        if isinstance(length, int) and length > self._limit:
            self._finish(error="服务响应超过安全限制。")

    @Slot()
    def _read(self):
        if self._terminal or self._reply is None:
            return
        self._buffer.extend(bytes(self._reply.read(self._limit - len(self._buffer) + 1)))
        if len(self._buffer) > self._limit:
            self._finish(error="服务响应超过安全限制。")

    @Slot()
    def _received(self):
        if self._terminal or self._reply is None:
            return
        self._read()
        if self._terminal:
            return
        reply = self._reply
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if isinstance(status, int) and not 200 <= status < 300:
            message = ({401: "API密钥无效或已失效。", 403: "API权限不足。",
                        404: "服务地址不存在或不支持检测，鉴权未确认。",
                        405: "该服务不支持此操作，鉴权未确认。", 429: "请求受限，请稍后手动重试。"}.get(status)
                       or ("服务要求重定向，连接已停止。" if 300 <= status < 400 else f"服务请求失败（HTTP {status}）。"))
            if status >= 400 and len(self._buffer) <= 65536:
                try:
                    detail = _response_error(json.loads(self._buffer))
                except (ValueError, TypeError, RecursionError):
                    detail = ''
                if detail:
                    message += ' 平台返回：' + detail
            self._finish(error=message)
            return
        if reply.error() != QNetworkReply.NetworkError.NoError or not isinstance(status, int):
            self._finish(error="网络连接失败，请检查网络或服务地址。")
            return
        raw, self._buffer = bytes(self._buffer), bytearray()
        self._reply = None
        reply.deleteLater()
        try:
            if self._probe:
                document = json.loads(raw)
                items = document.get("data") if isinstance(document, dict) else None
                if not isinstance(items, list) or any(
                        not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]
                        for item in items):
                    raise _SafeError("模型列表无效，鉴权未确认。")
                if self._secret and any(self._secret in item["id"] for item in items):
                    raise _SafeError("模型列表无效，鉴权未确认。")
                self._finish(result={"authenticated": True, "models": [item["id"] for item in items]})
            else:
                text = parse_response(raw)
                if self._secret and self._secret in text:
                    raise _SafeError("服务返回内容无效。")
                self._finish(result=text)
        except _SafeError as exc:
            self._finish(error=str(exc))
        except (ValueError, TypeError, RecursionError):
            self._finish(error="服务返回了无效的JSON。")

    def _finish(self, *, result=None, error=""):
        if self._terminal:
            return
        error = _public_error(error, self._secret)
        self._terminal = True
        self._cancelled.set()
        self._key, self._secret, self._messages = "", "", None
        self._start_timer.stop()
        self._timer.stop()
        self._buffer.clear()
        if self._reply is not None:
            reply, self._reply = self._reply, None
            if reply.isRunning():
                reply.abort()
            reply.deleteLater()
        self._client._operations.discard(self)
        if error:
            self.failed.emit(error)
        else:
            self.succeeded.emit(result)
        self.finished.emit()
        self.deleteLater()


class TextClient(QObject):
    def __init__(self, parent=None, *, allow_loopback_http=False):
        super().__init__(parent)
        # Loopback HTTP is always allowed for intranet-style endpoints; the flag
        # is accepted for symmetry with ImageClient and never narrows http://.
        self._allow_loopback_http = bool(allow_loopback_http)
        self._manager = QNetworkAccessManager(self)
        self._operations = set()
        self._closed = False

    def complete(self, *, endpoint: str, api_key: str, model: str, messages: list) -> TextOperation:
        frozen = [dict(item) for item in messages] if isinstance(messages, list) else []
        return self._operation(endpoint, api_key, model, frozen, probe=False)

    def probe(self, *, endpoint: str, api_key: str = "") -> TextOperation:
        return self._operation(endpoint, api_key, "", None, probe=True)

    def _operation(self, endpoint, api_key, model, messages, probe):
        operation = TextOperation(self, endpoint, api_key, model, messages, probe=probe)
        self._operations.add(operation)
        return operation

    def shutdown(self):
        self._closed = True
        for operation in tuple(self._operations):
            operation.cancel()
        self._manager.clearAccessCache()
