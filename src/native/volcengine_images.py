"""Bounded, asynchronous reference-image requests. No paid retries or credential logs."""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
import ipaddress
import json
import math
import secrets
from pathlib import Path
import stat
import threading
import unicodedata
import weakref
from urllib.parse import unquote, urlsplit, urlunsplit

from PySide6.QtCore import (QBuffer, QByteArray, QIODevice, QObject, QRunnable,
                            QThreadPool, QTimer, QUrl, Signal, Slot)
from PySide6.QtGui import QImageReader
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from image_platforms import (ALL_PROVIDER_DEFAULTS, PROVIDER_DEFAULTS,
                             TEXT_IMAGE_SIZES, reference_limits)

MAX_IMAGE_BYTES = 30 * 1024 * 1024
MAX_INPUT_BYTES = 96 * 1024 * 1024
MAX_INPUT_IMAGES = 14
MAX_IMAGE_PIXELS = 36_000_000
MAX_DECODE_BYTES = 192 * 1024 * 1024
MAX_JSON_BYTES = 44 * 1024 * 1024
MAX_PROBE_BYTES = 1024 * 1024
TOTAL_TIMEOUT_MS = 180_000
MINIMAX_TIMEOUT_MS = 600_000
MAX_MINIMAX_REQUEST_BYTES = 64 * 1024 * 1024
PROBE_TIMEOUT_MS = 30_000
IDLE_TIMEOUT_MS = 30_000
_POOL = QThreadPool()
_POOL.setMaxThreadCount(2)
_FORMATS = {"jpeg": ("image/jpeg", "jpg"), "jpg": ("image/jpeg", "jpg"),
            "png": ("image/png", "png"), "webp": ("image/webp", "webp"),
            "bmp": ("image/bmp", "bmp"), "gif": ("image/gif", "gif"),
            "tiff": ("image/tiff", "tiff"), "tif": ("image/tiff", "tiff")}
_SEEDREAM4 = {"doubao-seedream-4-0-250828", "doubao-seedream-4-0-260415",
              "doubao-seedream-4-0-20260415"}
_SEEDEDIT = "doubao-seededit-3-0-i2i-250628"
_RATIOS = {"1:1": 1., "4:3": 4 / 3, "3:4": 3 / 4,
           "16:9": 16 / 9, "9:16": 9 / 16}


class _SafeError(Exception):
    pass


@dataclass(frozen=True)
class GeneratedImage:
    data: bytes = field(repr=False)
    mime_type: str
    extension: str
    width: int
    height: int


def build_prompt(mode: str, user_prompt: str, style_prompt: str) -> str:
    if mode not in ("beautify", "reference", "text2img"):
        raise ValueError("图片模式无效。")
    if not isinstance(user_prompt, str) or not isinstance(style_prompt, str):
        raise ValueError("图片提示内容无效。")
    instruction = ("以第一张图片为原图进行美化，保留主体特征、构图和原意。" if mode == "beautify"
                   else "以第一张图片为主参考图，结合其他参考图片创作新图。" if mode == "reference"
                   else "根据文字描述创作图片。")
    return "\n\n".join(part for part in (instruction, style_prompt.strip(), user_prompt.strip()) if part)


def openai_base_endpoint(endpoint: str) -> str:
    """Return the BASE_URL part of an OpenAI-compatible endpoint (no trailing slash).

    A bare host such as https://relay.example.com gets the conventional /v1 prefix.
    """
    value = endpoint.rstrip("/")
    for suffix in ("/images/generations", "/images/edits"):
        if value.endswith(suffix):
            # An explicit full endpoint is honoured verbatim; do not insert /v1.
            return value[:-len(suffix)].rstrip("/")
    parsed = urlsplit(value)
    if parsed.path in ("", "/"):
        value = urlunsplit((parsed.scheme, parsed.netloc, "/v1", "", ""))
    return value.rstrip("/")


def openai_images_endpoint(endpoint: str) -> str:
    return openai_base_endpoint(endpoint) + "/images/generations"


def openai_edits_endpoint(endpoint: str) -> str:
    return openai_base_endpoint(endpoint) + "/images/edits"


def _validate_url(value: str, allow_loopback_http: bool):
    if (not isinstance(value, str) or not value or len(value) > 8192
            or any(ord(c) < 33 for c in value) or "\\" in value):
        raise _SafeError("API或图片地址无效。")
    try:
        parsed = urlsplit(value)
        loopback = parsed.hostname == "localhost"
        if parsed.hostname and not loopback:
            try:
                loopback = ipaddress.ip_address(parsed.hostname).is_loopback
            except ValueError:
                pass
        permitted = parsed.scheme == "https" or (allow_loopback_http and loopback and parsed.scheme == "http")
        if (not permitted or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.fragment or parsed.port == 0
                or not QUrl(value).isValid()):
            raise ValueError
        return parsed
    except ValueError:
        raise _SafeError("API或图片地址须为有效的HTTPS地址。") from None


def _inspect_image(data: bytes, cancelled: threading.Event) -> GeneratedImage:
    if cancelled.is_set():
        raise _SafeError("已取消。")
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise _SafeError("图片文件过大或为空。")
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setDecideFormatFromContent(True)
    reader.setAutoTransform(True)
    size = reader.size()
    width, height = size.width(), size.height()
    if (width < 1 or height < 1 or width * height > MAX_IMAGE_PIXELS
            or width * height * 8 > MAX_DECODE_BYTES):
        raise _SafeError("图片尺寸超过安全限制或无法识别。")
    fmt = bytes(reader.format()).decode("ascii", errors="ignore").lower()
    if fmt not in _FORMATS:
        raise _SafeError("图片格式暂不支持。")
    image = reader.read()
    if cancelled.is_set():
        raise _SafeError("已取消。")
    if image.isNull() or image.sizeInBytes() > MAX_DECODE_BYTES:
        raise _SafeError("图片内容损坏或超过安全限制。")
    mime, extension = _FORMATS[fmt]
    return GeneratedImage(data, mime, extension, image.width(), image.height())


def _read_input(source, cancelled):
    if isinstance(source, bytes):
        return source
    if not isinstance(source, Path) or source.drive.startswith("\\\\"):
        raise _SafeError("参考图片须为本机文件。")
    info = source.lstat()
    if (not stat.S_ISREG(info.st_mode) or source.is_symlink()
            or getattr(info, "st_file_attributes", 0) & 0x400 or info.st_size > MAX_IMAGE_BYTES):
        raise _SafeError("参考图片文件无效或过大。")
    chunks = []
    length = 0
    with source.open("rb") as stream:
        while True:
            if cancelled.is_set():
                raise _SafeError("已取消。")
            chunk = stream.read(min(1024 * 1024, MAX_IMAGE_BYTES + 1 - length))
            if not chunk:
                break
            chunks.append(chunk)
            length += len(chunk)
            if length > MAX_IMAGE_BYTES:
                raise _SafeError("参考图片文件过大。")
    return b"".join(chunks)


def _seedream_size(width: int, height: int, ratio: str) -> str:
    aspect = width / height if ratio == "original" else _RATIOS[ratio]
    if not 1 / 16 <= aspect <= 16:
        raise _SafeError("原图比例超出该模型支持范围。")
    out_width = max(16, round(math.sqrt(2048 * 2048 * aspect) / 8) * 8)
    out_height = max(16, round(out_width / aspect / 8) * 8)
    if not 1280 * 720 <= out_width * out_height <= 4096 * 4096:
        raise _SafeError("输出图片尺寸无效。")
    return f"{out_width}x{out_height}"


def _prepare_payload(parameters, cancelled):
    # Keep the original four-parameter preparation seam for existing callers/tests.
    return _prepare_reference_payload("volcengine", parameters, cancelled)


def _prepare_provider_payload(provider, parameters, cancelled):
    if provider == "openai_compat":
        return (_prepare_openai_edit_payload(parameters, cancelled)
                if parameters[2] else _prepare_text_payload(parameters, cancelled))
    if provider == "volcengine":
        return _prepare_payload(parameters, cancelled)
    return _prepare_reference_payload(provider, parameters, cancelled)


def _openai_edit_size(primary, ratio):
    if ratio != "original":
        return TEXT_IMAGE_SIZES[ratio]
    aspect = primary.width / primary.height
    if aspect > 1.1:
        return "2048x1536"
    if aspect < 0.9:
        return "1536x2048"
    return "2048x2048"


def _prepare_openai_edit_payload(parameters, cancelled):
    """OpenAI-compatible edits: multipart upload, preserving provider bounds."""
    model, prompt, images, ratio = parameters
    if (not isinstance(model, str) or not model.strip() or len(model) > 256
            or any(ord(c) < 33 for c in model)):
        raise _SafeError("图片模型无效。")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 24000 or "\x00" in prompt:
        raise _SafeError("请填写有效的图片提示。")
    if not isinstance(images, (list, tuple)) or not 1 <= len(images) <= MAX_INPUT_IMAGES:
        raise _SafeError("参考图片须为1至14张。")
    if ratio not in TEXT_IMAGE_SIZES:
        raise _SafeError("图片比例无效。")
    limits = reference_limits("openai_compat", model)
    if len(images) > limits["max_images"]:
        raise _SafeError(f"该模型最多支持{limits['max_images']}张参考图片。")
    prepared = []
    total = 0
    primary = None
    for source in images:
        if cancelled.is_set():
            raise _SafeError("已取消。")
        data = _read_input(source, cancelled)
        total += len(data)
        if total > MAX_INPUT_BYTES:
            raise _SafeError("参考图片总大小超过限制。")
        inspected = _inspect_image(data, cancelled)
        if inspected.extension not in ("png", "jpg", "webp"):
            raise _SafeError("该平台参考图片仅支持PNG、JPEG或WEBP。")
        primary = primary or inspected
        prepared.append((inspected, data))
    if cancelled.is_set():
        raise _SafeError("已取消。")
    boundary = "----DraftBox" + secrets.token_hex(16)
    body = QByteArray()

    def add_field(name, value):
        body.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode("ascii"))
        body.append(value.encode("utf-8"))
        body.append(b"\r\n")

    add_field("model", model.strip())
    add_field("prompt", prompt)
    add_field("n", "1")
    add_field("size", _openai_edit_size(primary, ratio))
    field = "image" if len(prepared) == 1 else "image[]"
    for index, (inspected, data) in enumerate(prepared, 1):
        if cancelled.is_set():
            raise _SafeError("已取消。")
        body.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; '
                    f'filename="image{index}.{inspected.extension}"\r\n'
                    f'Content-Type: {inspected.mime_type}\r\n\r\n'.encode("ascii"))
        for offset in range(0, len(data), 1024 * 1024):
            if cancelled.is_set():
                raise _SafeError("已取消。")
            body.append(data[offset:offset + 1024 * 1024])
        body.append(b"\r\n")
    body.append(f"--{boundary}--\r\n".encode("ascii"))
    return body, boundary


def _prepare_text_payload(parameters, cancelled):
    """OpenAI-compatible text-to-image: no source or reference images are sent."""
    model, prompt, images, ratio = parameters
    if (not isinstance(model, str) or not model.strip() or len(model) > 256
            or any(ord(c) < 33 for c in model)):
        raise _SafeError("图片模型无效。")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 24000 or "\x00" in prompt:
        raise _SafeError("请填写有效的图片提示。")
    if images:
        raise _SafeError("该平台仅支持文生图。")
    if ratio not in TEXT_IMAGE_SIZES:
        raise _SafeError("图片比例无效。")
    if cancelled.is_set():
        raise _SafeError("已取消。")
    payload = {"model": model.strip(), "prompt": prompt, "n": 1,
               "size": TEXT_IMAGE_SIZES[ratio]}
    return QByteArray(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _prepare_reference_payload(provider, parameters, cancelled):
    model, prompt, images, ratio = parameters
    if (not isinstance(model, str) or not model.strip() or len(model) > 256
            or any(ord(c) < 33 for c in model)):
        raise _SafeError("图片模型无效。")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 24000 or "\x00" in prompt:
        raise _SafeError("请填写有效的图片提示。")
    if not images or len(images) > MAX_INPUT_IMAGES:
        raise _SafeError("参考图片须为1至14张。")
    if ratio != "original" and ratio not in _RATIOS:
        raise _SafeError("图片比例无效。")
    try:
        limits = reference_limits(provider, model)
    except ValueError as exc:
        raise _SafeError(str(exc)) from None
    if len(images) > limits["max_images"]:
        raise _SafeError(f"该模型最多支持{limits['max_images']}张参考图片。")
    if limits["original_ratio_only"] and ratio != "original":
        raise _SafeError("该模型仅支持跟随原图比例。")
    encoded = []
    total = 0
    primary = None
    for source in images:
        if cancelled.is_set():
            raise _SafeError("已取消。")
        data = _read_input(source, cancelled)
        total += len(data)
        if total > MAX_INPUT_BYTES:
            raise _SafeError("参考图片总大小超过限制。")
        inspected = _inspect_image(data, cancelled)
        if inspected.width <= 14 or inspected.height <= 14 or not 1 / 16 <= inspected.width / inspected.height <= 16:
            raise _SafeError("参考图片尺寸或比例不受该模型支持。")
        if provider == "minimax" and (not 128 <= inspected.width <= 8192
                or not 128 <= inspected.height <= 8192
                or not 1 / 4 <= inspected.width / inspected.height <= 4):
            raise _SafeError("MiniMax参考图片须为128至8192像素且长宽比不超过4:1。")
        if provider == "minimax" and inspected.extension not in ("jpg", "png", "webp"):
            raise _SafeError("MiniMax参考图片仅支持JPEG、PNG或WEBP。")
        primary = primary or inspected
        # Chunking prevents a long Base64 call from holding the interpreter during close.
        blocks = []
        for offset in range(0, len(data), 3 * 256 * 1024):
            if cancelled.is_set():
                raise _SafeError("已取消。")
            blocks.append(base64.b64encode(data[offset:offset + 3 * 256 * 1024]))
        encoded.append("data:" + inspected.mime_type + ";base64," + b"".join(blocks).decode("ascii"))
    payload = {"model": model, "prompt": prompt}
    if provider == "volcengine":
        payload.update(response_format="b64_json", watermark=False,
                       size="adaptive" if model == _SEEDEDIT and ratio == 'original'
                       else _seedream_size(primary.width, primary.height, ratio))
    elif provider == "minimax":
        aspect = primary.width / primary.height if ratio == "original" else _RATIOS[ratio]
        if not 1 / 3 <= aspect <= 3:
            raise _SafeError("MiniMax输出比例须在1:3至3:1之间，请选择其他比例。")
        payload.update(response_format="url", n=1,
                       size=_seedream_size(primary.width, primary.height, ratio))
    elif provider == "siliconflow" and ratio != "original":
        # Never silently ignore the user's explicit ratio. The service decides
        # whether the configured model accepts image_size.
        payload['image_size'] = _seedream_size(primary.width, primary.height, ratio)
    if provider == "volcengine" and model in _SEEDREAM4:
        payload.update(size=_seedream_size(primary.width, primary.height, ratio),
                       sequential_image_generation="disabled", stream=False)
    if cancelled.is_set():
        raise _SafeError("已取消。")
    # Base64 uses only JSON-safe ASCII. Append bounded chunks rather than asking
    # Python's JSON encoder to hold the interpreter over a 100MB string.
    body = QByteArray(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")[:-1])
    if provider == "minimax":
        body.append(b',"images":[')
    elif provider == "volcengine":
        body.append(b',"image":' + (b'[' if len(encoded) > 1 else b''))
    for index, value in enumerate(encoded):
        if provider == "siliconflow":
            name = "image" if index == 0 else f"image{index + 1}"
            body.append(f',"{name}":'.encode("ascii"))
        elif index:
            body.append(b',')
        if provider == "minimax":
            body.append(b'{"image_url":')
        body.append(b'"')
        for offset in range(0, len(value), 1024 * 1024):
            if cancelled.is_set():
                raise _SafeError("已取消。")
            body.append(value[offset:offset + 1024 * 1024].encode("ascii"))
        body.append(b'"')
        if provider == "minimax":
            body.append(b'}')
    body.append((b']' if provider == "minimax" or (provider == "volcengine" and len(encoded) > 1) else b'') + b'}')
    if provider == "minimax" and body.size() > MAX_MINIMAX_REQUEST_BYTES:
        # Count the final UTF-8 JSON, including Base64, field wrappers and prompt.
        raise _SafeError("MiniMax完整请求超过64MiB限制，请减少参考图片或文件大小。")
    return body


def _response_error(document):
    """Extract structured error fields, never raw HTML or whole responses."""
    if not isinstance(document, dict):
        return document if isinstance(document, str) and len(document) <= 65536 else ''
    error = document.get('error')
    source = error if isinstance(error, dict) else document
    base = document.get('base_resp')
    if isinstance(base, dict) and base.get('status_code'):
        source = {'message': base.get('status_msg'), 'code': base.get('status_code')}
    message = error if isinstance(error, str) else source.get('message', source.get('detail'))
    code = source.get('code')
    values = [str(code)] if isinstance(code, (str, int)) and not isinstance(code, bool) else []
    if isinstance(message, str):
        values.append(message)
    if any(len(value) > 65536 for value in values):
        return '平台返回的错误详情过长。'
    return '：'.join(values)


def _public_error(message, secret):
    # Redact before truncation so a long reflected key cannot leak a prefix.
    if secret:
        values = {secret}
        # Invalid caller input must still terminate safely, including surrogates.
        if len(secret) <= 8192 and all(33 <= ord(c) <= 126 for c in secret):
            for encoder in (base64.b64encode, base64.urlsafe_b64encode):
                encoded = encoder(secret.encode('ascii')).decode('ascii')
                values.update((encoded, encoded.rstrip('=')))
        for _ in range(3):
            for value in sorted(values, key=len, reverse=True):
                message = message.replace(value, '[已隐藏]')
            # Normalize partial/mixed-case percent encoding, including the common
            # quote() form that preserves '/'. Raw secrets are hidden first.
            decoded = unquote(message)
            if decoded == message:
                break
            message = decoded
        for value in sorted(values, key=len, reverse=True):
            message = message.replace(value, '[已隐藏]')
    message = ''.join(' ' if unicodedata.category(c).startswith('C') else c for c in message)
    return ' '.join(message.split()).replace('<', '‹').replace('>', '›')[:500]


def _parse_response(raw, is_probe, cancelled, provider="volcengine"):
    if cancelled.is_set():
        raise _SafeError("已取消。")
    try:
        document = json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        raise _SafeError("服务返回了无效的JSON。") from None
    collection = "images" if provider == "siliconflow" and not is_probe else "data"
    if isinstance(document, dict):
        base = document.get('base_resp')
        code = document.get('code')
        business_error = (bool(document.get('error')) or
                          isinstance(base, dict) and base.get('status_code') not in (None, 0, '0') or
                          code not in (None, 0, '0', 200, '200', 'OK', 'ok', 'success', 'SUCCESS'))
        if business_error or not isinstance(document.get(collection), list):
            detail = _response_error(document)
            if detail or business_error:
                raise _SafeError('平台返回：' + (detail or '服务返回失败状态。'))
    if not isinstance(document, dict) or not isinstance(document.get(collection), list):
        raise _SafeError("服务返回内容不完整。")
    items = document[collection]
    if is_probe:
        if len(items) > 4096 or any(not isinstance(item, dict) or not isinstance(item.get("id"), str)
                or not item["id"] or len(item["id"]) > 256 or any(ord(c) < 32 for c in item["id"])
                for item in items):
            raise _SafeError("模型列表无效，鉴权未确认。")
        return {"authenticated": True, "models": [item["id"] for item in items]}
    if len(items) != 1 or not isinstance(items[0], dict):
        if not items:
            detail = _response_error(document)
            if detail:
                raise _SafeError('平台返回：' + detail)
        raise _SafeError("服务未返回单张图片。")
    item = items[0]
    if item.get('error'):
        detail = _response_error({'error': item['error']})
        if detail:
            raise _SafeError('平台返回：' + detail)
    if "b64_json" in item:
        value = item["b64_json"]
        if not isinstance(value, str) or len(value) > (MAX_IMAGE_BYTES + 2) // 3 * 4:
            raise _SafeError("返回图片超过安全限制。")
        try:
            data = base64.b64decode(value, validate=True)
        except (ValueError, TypeError):
            raise _SafeError("服务返回了无效的图片编码。") from None
        return _inspect_image(data, cancelled)
    if isinstance(item.get("url"), str):
        return item["url"]
    raise _SafeError("服务未返回图片内容。")


class _TaskSignals(QObject):
    completed = Signal(object, str)


class _Task(QRunnable):
    def __init__(self, function, cancelled):
        super().__init__()
        self.signals = _TaskSignals()
        self.function = function
        self.cancelled = cancelled

    def run(self):
        try:
            result = self.function(self.cancelled)
            error = ""
        except _SafeError as exc:
            result, error = None, str(exc)
        except Exception:
            result, error = None, "图片处理失败，请检查图片或设置。"
        if not self.cancelled.is_set():
            self.signals.completed.emit(result, error)
        self.function = None


class Operation(QObject):
    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, client, kind, endpoint, api_key, parameters=None, provider="volcengine"):
        super().__init__(client)
        # Qt already makes the client own this child. A Python child -> parent
        # strong reference can release the last parent reference while Qt is
        # handling this child's DeferredDelete, reentering QObject destruction.
        self._client = weakref.proxy(client)
        self._kind, self._endpoint, self._key = kind, endpoint, api_key
        self._provider = provider
        self._secret = api_key if isinstance(api_key, str) else ""
        self._parameters = parameters
        self._terminal = False
        self._cancelled = threading.Event()
        event = self._cancelled
        self.destroyed.connect(lambda: event.set())
        self._reply = None
        self._buffer = bytearray()
        self._limit = MAX_PROBE_BYTES if kind == "probe" else MAX_JSON_BYTES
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
                raise _SafeError("图片服务已关闭。")
            if not isinstance(self._provider, str) or self._provider not in ALL_PROVIDER_DEFAULTS:
                raise _SafeError("该平台尚无已接入的参考图模型。")
            parsed = _validate_url(self._endpoint, self._client._allow_loopback_http)
            if (not isinstance(self._key, str) or not self._key or len(self._key) > 8192
                    or any(ord(c) < 33 or ord(c) > 126 for c in self._key)):
                raise _SafeError("请先在AI设置中配置有效的API密钥。")
            timeout = MINIMAX_TIMEOUT_MS if self._provider == "minimax" else TOTAL_TIMEOUT_MS
            self._timer.start(PROBE_TIMEOUT_MS if self._kind == "probe" else timeout)
            if self._kind == "probe":
                if parsed.query:
                    raise _SafeError("该地址不支持无生成检测，鉴权未确认。")
                if self._provider == "openai_compat":
                    base = urlsplit(openai_base_endpoint(self._endpoint))
                    url = urlunsplit((base.scheme, base.netloc, base.path.rstrip("/") + "/models", "", ""))
                    self._send(url, "GET", authenticated=True)
                    return
                suffixes = (("/images/edits", "/images/generations") if self._provider == "minimax"
                            else ("/images/generations",))
                suffix = next((ending for ending in suffixes if parsed.path.endswith(ending)), None)
                if suffix is None:
                    raise _SafeError("该地址不支持无生成检测，鉴权未确认。")
                path = parsed.path[:-len(suffix)] + "/models"
                url = urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))
                self._send(url, "GET", authenticated=True)
            else:
                parameters = self._parameters
                provider = self._provider
                self._parameters = None
                self._work(lambda event: _prepare_provider_payload(provider, parameters, event), self._prepared)
        except _SafeError as exc:
            self._finish(error=str(exc))

    def _work(self, function, callback):
        if self._terminal:
            return
        task = _Task(function, self._cancelled)
        task.signals.completed.connect(callback)
        self._task = task
        _POOL.start(task)

    @Slot(object, str)
    def _prepared(self, payload, error):
        if self._terminal:
            return
        if error:
            self._finish(error=error)
        elif isinstance(payload, tuple):
            body, boundary = payload
            self._send(openai_edits_endpoint(self._endpoint), "POST", body, authenticated=True,
                       content_type="multipart/form-data; boundary=" + boundary)
        else:
            url = (openai_images_endpoint(self._endpoint)
                   if self._provider == "openai_compat" else self._endpoint)
            self._send(url, "POST", payload, authenticated=True)

    def _send(self, url, method, payload=None, *, authenticated=False,
              content_type="application/json"):
        if self._terminal:
            return
        try:
            _validate_url(url, self._client._allow_loopback_http)
        except _SafeError as exc:
            self._finish(error=str(exc))
            return
        request = QNetworkRequest(QUrl(url))
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setAttribute(QNetworkRequest.Attribute.CacheLoadControlAttribute, QNetworkRequest.CacheLoadControl.AlwaysNetwork)
        request.setAttribute(QNetworkRequest.Attribute.CacheSaveControlAttribute, False)
        for attribute in (QNetworkRequest.Attribute.CookieLoadControlAttribute,
                          QNetworkRequest.Attribute.CookieSaveControlAttribute,
                          QNetworkRequest.Attribute.AuthenticationReuseAttribute):
            request.setAttribute(attribute, QNetworkRequest.LoadControl.Manual)
        if authenticated and method == "POST":
            transfer_timeout = MINIMAX_TIMEOUT_MS if self._provider == "minimax" else TOTAL_TIMEOUT_MS
        else:
            transfer_timeout = IDLE_TIMEOUT_MS
        request.setTransferTimeout(transfer_timeout)
        request.setDecompressedSafetyCheckThreshold(1024 * 1024)
        request.setRawHeader(b"Accept-Encoding", b"identity")
        if authenticated:
            request.setRawHeader(b"Authorization", b"Bearer " + self._key.encode("ascii"))
            if method == "POST" and self._provider == "siliconflow":
                request.setRawHeader(b"X-Enable-Watermark", b"0")
        self._key = ""
        manager = self._client._manager if authenticated else self._client._download_manager
        self._buffer = bytearray()
        if method == "POST":
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, content_type)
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
            if (self._kind == "probe" and self._provider == "openai_compat"
                    and status in (404, 405)):
                self._finish(result={"authenticated": False, "models": [],
                                     "note": "服务可达，该平台未提供模型列表接口，鉴权未确认。"})
                return
            message = ({401: "API密钥无效或已失效。", 403: "API权限不足。",
                        404: "服务地址不存在或不支持检测，鉴权未确认。",
                        405: "该服务不支持此操作，鉴权未确认。", 429: "请求受限，请稍后手动重试。"}.get(status)
                       or ("服务要求重定向，连接已停止。" if 300 <= status < 400 else f"服务请求失败（HTTP {status}）。"))
            if self._kind != 'download' and status >= 400 and len(self._buffer) <= 65536:
                try:
                    detail = _response_error(json.loads(self._buffer))
                except (ValueError, TypeError, RecursionError):
                    detail = ''
                if detail:
                    message += ' 平台返回：' + detail
            self._finish(error=message)
            return
        if reply.error() != QNetworkReply.NetworkError.NoError or not isinstance(status, int):
            error_code = reply.error()
            if error_code == QNetworkReply.NetworkError.TimeoutError:
                message = "请求超时，请稍后手动重试。"
            elif error_code == QNetworkReply.NetworkError.OperationCanceledError:
                message = "请求超时或被中止，请稍后重试。"
            elif error_code == QNetworkReply.NetworkError.HostNotFoundError:
                message = "无法解析服务地址，请检查网络或服务地址。"
            elif error_code == QNetworkReply.NetworkError.ConnectionRefusedError:
                message = "服务拒绝连接，请检查网络或服务地址。"
            elif error_code == QNetworkReply.NetworkError.RemoteHostClosedError:
                message = "服务提前关闭连接，请稍后重试。"
            else:
                message = "网络连接失败，请检查网络或服务地址。"
            self._finish(error=message)
            return
        raw, self._buffer = self._buffer, bytearray()
        self._reply = None
        reply.deleteLater()
        if self._kind == "download":
            self._work(lambda event: _inspect_image(bytes(raw), event), self._decoded)
        else:
            is_probe = self._kind == "probe"
            provider = self._provider
            self._work(lambda event: _parse_response(raw, is_probe, event, provider), self._decoded)

    @Slot(object, str)
    def _decoded(self, result, error):
        if self._terminal:
            return
        if error:
            if (self._kind == "probe" and self._provider == "openai_compat"
                    and any(marker in error for marker in ("无效的JSON", "内容不完整", "模型列表无效"))):
                self._finish(result={"authenticated": False, "models": [],
                                     "note": "服务可达，该平台未提供模型列表接口，鉴权未确认。"})
                return
            self._finish(error=error)
        elif isinstance(result, str):
            if self._secret and self._secret in result:
                self._finish(error="返回图片地址无效。")
                return
            self._kind = "download"
            self._limit = MAX_IMAGE_BYTES
            self._send(result, "GET", authenticated=False)
        else:
            if (isinstance(result, GeneratedImage) and self._secret
                    and self._secret.encode("utf-8") in result.data):
                self._finish(error="服务返回的图片内容无效。")
                return
            if (isinstance(result, dict) and self._secret
                    and any(self._secret in model for model in result.get("models", []))):
                self._finish(error="模型列表无效，鉴权未确认。")
                return
            self._finish(result=result)

    def _finish(self, *, result=None, error=""):
        if self._terminal:
            return
        error = _public_error(error, self._secret)
        self._terminal = True
        self._cancelled.set()
        self._key, self._secret, self._parameters = "", "", None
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


class ImageClient(QObject):
    def __init__(self, parent=None, *, allow_loopback_http=False):
        super().__init__(parent)
        self._allow_loopback_http = bool(allow_loopback_http)
        self._manager = QNetworkAccessManager(self)
        # This manager never sees Authorization, cookies or provider auth caches.
        self._download_manager = QNetworkAccessManager(self)
        self._operations = set()
        self._closed = False

    def generate(self, *, endpoint: str, api_key: str, model: str, prompt: str,
                 images: list[bytes | Path], ratio="original", provider="volcengine") -> Operation:
        # No file IO, decoding, Base64 or JSON on the caller's event thread.
        frozen = tuple(images) if isinstance(images, (list, tuple)) else ()
        return self._operation("generate", endpoint, api_key, (model, prompt, frozen, ratio), provider)

    def probe(self, *, endpoint: str, api_key: str, provider="volcengine") -> Operation:
        return self._operation("probe", endpoint, api_key, provider=provider)

    def _operation(self, kind, endpoint, api_key, parameters=None, provider="volcengine"):
        operation = Operation(self, kind, endpoint, api_key, parameters, provider)
        self._operations.add(operation)
        return operation

    def shutdown(self):
        self._closed = True
        for operation in tuple(self._operations):
            operation.cancel()
        self._manager.clearAccessCache()
        self._download_manager.clearAccessCache()
