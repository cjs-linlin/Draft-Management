"""Transactional native draft storage and a conservative legacy-folder mirror.

SQLite is authoritative. Immutable, content-addressed assets are completed before
their references are committed. Folder mirroring only consumes a committed
snapshot; slow copies never hold the database/state lock.
"""
from __future__ import annotations

from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from functools import wraps
import io
import json
import math
import mimetypes
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import tempfile
import threading
import time
import uuid
import zipfile


DISK_ROOT = "草稿箱文件"
DISK_MANIFEST = "草稿箱目录.json"
AI_INDEX = "目录说明.json"
DISK_FORMAT = "draftbox-files-v1"
PACKAGE_FORMAT = "draftbox-migration-v1"
BACKUP_FORMAT = "draftbox-native-backup-v2"
MAX_MANIFEST_BYTES = 64 * 1024 * 1024
MAX_ASSET_BYTES = 8 * 1024**3
MAX_TOTAL_BYTES = 32 * 1024**3
MAX_ENTRIES = 100_000
CHUNK = 1024 * 1024
ROOT_ID = re.compile(r"^[A-Za-z0-9-]{8,80}$")
HASH = re.compile(r"^[0-9a-f]{64}$")
_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)


class StorageError(RuntimeError):
    pass


class ValidationError(StorageError, ValueError):
    pass


def _json(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def _read_json(data: bytes):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValidationError("JSON 包含重复字段")
            result[key] = value
        return result
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=pairs,
                          parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValidationError("JSON 格式无效") from exc


def _number(value) -> bool:
    return (type(value) in (int, float) and math.isfinite(value)
            and 0 <= value <= 2**53 - 1)


def validate_state(state: dict) -> dict[str, dict]:
    """Validate without repairing identities, selection, ordering or card borders."""
    if not isinstance(state, dict) or type(state.get("version")) is not int or state["version"] != 1:
        raise ValidationError("不支持的草稿版本")
    categories = state.get("categories")
    if not isinstance(categories, list) or not categories:
        raise ValidationError("至少保留一个分类")
    identities, media = set(), {}

    def identity(item):
        value = item.get("id") if isinstance(item, dict) else None
        if not isinstance(value, str) or not value or len(value) > 256 or value in identities:
            raise ValidationError("草稿 ID 无效或重复")
        identities.add(value)
        if len(identities) > MAX_ENTRIES:
            raise ValidationError("草稿项目过多")
        return value

    category_ids = set()
    for category in categories:
        category_ids.add(identity(category))
        if not isinstance(category.get("name"), str) or not category["name"]:
            raise ValidationError("分类名称无效")
        pages = category.get("pages")
        if not isinstance(pages, list) or not pages:
            raise ValidationError("分类至少保留一个页面")
        page_ids = set()
        for page in pages:
            page_ids.add(identity(page))
            if not isinstance(page.get("text"), list) or not isinstance(page.get("media"), list):
                raise ValidationError("卡片列表无效")
            for card in page["text"]:
                identity(card)
                if not isinstance(card.get("text"), str) or not _number(card.get("created")):
                    raise ValidationError("文字卡片无效")
            for card in page["media"]:
                media_id = identity(card)
                if card.get("kind") not in ("image", "video", "document"):
                    raise ValidationError("素材类型无效")
                if any(not isinstance(card.get(key), str) or not card[key]
                       for key in ("name", "title", "ext", "type")):
                    raise ValidationError("素材名称、扩展名或 MIME 无效")
                if not re.fullmatch(r"[A-Za-z0-9]{1,16}", card["ext"]):
                    raise ValidationError("素材扩展名无效")
                if (type(card.get("size")) is not int or not 0 <= card["size"] <= MAX_ASSET_BYTES
                        or not _number(card.get("created"))):
                    raise ValidationError("素材大小或创建时间无效")
                media[media_id] = card
        if category.get("activePage") not in page_ids:
            raise ValidationError("当前页面不属于对应分类")
    if state.get("activeCategory") not in category_ids:
        raise ValidationError("当前分类不存在")
    try:
        if len(_json(state)) > MAX_MANIFEST_BYTES:
            raise ValidationError("草稿状态过大")
    except (TypeError, ValueError, RecursionError, UnicodeError) as exc:
        raise ValidationError("草稿无法完整序列化") from exc
    return media


def initial_state() -> dict:
    categories = []
    for number in range(1, 4):
        pages = [{"id": str(uuid.uuid4()), "text": [], "media": []} for _ in range(3)]
        categories.append({"id": str(uuid.uuid4()), "name": f"小标题 {number}",
                           "activePage": pages[0]["id"], "pages": pages})
    return {"version": 1, "activeCategory": categories[0]["id"], "categories": categories}


def safe_name(value: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(value or "未命名"))
    name = re.sub(r"^[. ]+|[. ]+$", "", name)[:100] or "未命名"
    return "_" + name if _RESERVED.match(name) else name


def asset_extension(name: str, mime_type: str) -> str:
    suffix = Path(name).suffix.lstrip(".").lower()
    if re.fullmatch(r"[a-z0-9]{1,16}", suffix):
        return suffix
    candidate = (mimetypes.guess_extension(mime_type) or "").lstrip(".")
    return candidate if re.fullmatch(r"[a-zA-Z0-9]{1,16}", candidate) else "bin"


def _linked(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _no_links(path: Path):
    for candidate in [path, *path.parents]:
        if _linked(candidate):
            raise StorageError("路径包含链接或重解析点：" + str(candidate))


def _absolute(path: Path | str) -> Path:
    value = Path(path).expanduser().absolute()
    _no_links(value)
    return value.resolve(strict=False)


def _digest(path: Path) -> tuple[str, int]:
    _no_links(path)
    sha, size = hashlib.sha256(), 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(CHUNK), b""):
            size += len(block)
            sha.update(block)
    return sha.hexdigest(), size


def _replace_file(source, target):
    # Windows indexers/antivirus can briefly lock a file just written; bounded retry.
    for attempt in range(6):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if os.name != "nt" or attempt == 5:
                raise
            time.sleep(0.02 * (attempt + 1))


def _publish(temporary: Path, target: Path, replace=True):
    _no_links(target)
    if replace:
        _replace_file(temporary, target)
    elif os.name == "nt":
        # Windows rename is exclusive; a file created since preflight is preserved.
        for attempt in range(6):
            try:
                os.rename(temporary, target)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.02 * (attempt + 1))
    else:
        os.link(temporary, target)
        temporary.unlink()


def _atomic_bytes(path: Path, data: bytes, replace=True):
    _no_links(path)
    temporary = path.with_name(".draftbox-" + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        _publish(temporary, path, replace=replace)
    finally:
        temporary.unlink(missing_ok=True)


def _disk_path_ok(value: str) -> bool:
    if value == AI_INDEX:
        return True
    return (isinstance(value, str)
            and bool(re.fullmatch(r"[0-9]{2,}-[^/]+/第[1-9][0-9]*页/(文字\.txt|素材/[^/]+)", value))
            and all(part not in ("", ".", "..") and not re.search(r'[\\:*?"<>|\x00-\x1f]', part)
                    and not part.endswith((".", " ")) and not _RESERVED.match(part)
                    for part in value.split("/")))


def _directory_ok(value: str) -> bool:
    return (isinstance(value, str)
            and bool(re.fullmatch(r"[0-9]{2,}-[^/]+(?:/第[1-9][0-9]*页(?:/素材)?)?", value))
            and _disk_path_ok(value + ("/文字.txt" if "/第" in value and not value.endswith("/素材")
                                      else "/第1页/文字.txt" if "/第" not in value else "/x.bin")))


def _prefixes(files):
    result = set()
    for value in files:
        parts = value.split("/")[:-1]
        while parts:
            result.add("/".join(parts))
            parts.pop()
    return result


def _asset_reader(method):
    @wraps(method)
    def guarded(self, *args, **kwargs):
        with self._asset_io_lock:
            self._check()
            return method(self, *args, **kwargs)
    return guarded


class _AssetLease:
    def __init__(self, store, sha, path):
        self.path = path
        self._store, self._sha = store, sha
        self._released = False

    def release(self):
        with self._store._lock:
            if not self._released:
                self._released = True
                count = self._store._pins[self._sha] - 1
                if count:
                    self._store._pins[self._sha] = count
                else:
                    del self._store._pins[self._sha]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.release()


class Storage:
    def __init__(self, data_dir: Path):
        self.data_dir = _absolute(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._save_lock = threading.Lock()
        self._sync_lock = threading.Lock()
        self._asset_io_lock = threading.RLock()
        self._folder_lock = threading.RLock()
        self._pins = {}
        self._verified_assets = {}
        self._material_skip_cache = {}
        self._closed = False
        self._assets_dir = self.data_dir / "assets"
        self._cache_dir = self.data_dir / "open-cache"
        self._thumbs_dir = self.data_dir / "thumbs"
        self._staging_dir = self.data_dir / "staging"
        self._recovery_dir = self.data_dir / "recovery"
        for folder in (self._assets_dir, self._cache_dir, self._thumbs_dir, self._staging_dir):
            _no_links(folder)
            folder.mkdir(exist_ok=True)
        db_path = self.data_dir / "draftbox.sqlite3"
        _no_links(db_path)
        self._db = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.execute("CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        self._db.execute("CREATE TABLE IF NOT EXISTS assets (id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, size INTEGER NOT NULL)")
        self._db.execute("CREATE TABLE IF NOT EXISTS asset_history (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        self._db.commit()
        values = dict(self._db.execute("SELECT key,value FROM kv"))
        self._storage_epoch = _read_json(values.get("storage_epoch", "0").encode())
        if type(self._storage_epoch) is not int or self._storage_epoch < 0:
            raise ValidationError("数据库恢复代次无效")
        if "state" not in values:
            self._state, self._revision, self._binding = initial_state(), 0, None
            self._binding_pending = False
            with self._db:
                self._put("state", self._state)
                self._put("revision", 0)
                self._put("binding", None)
        else:
            self._state = _read_json(values["state"].encode("utf-8"))
            validate_state(self._state)
            self._revision = _read_json(values.get("revision", "0").encode())
            self._binding = _read_json(values.get("binding", "null").encode())
            self._binding_pending = _read_json(values.get("binding_pending", "false").encode())
            if type(self._binding_pending) is not bool:
                raise ValidationError("数据库绑定准备状态无效")
            if type(self._revision) is not int or self._revision < 0:
                raise ValidationError("数据库修订号无效")
            if self._binding is not None:
                if (not isinstance(self._binding, dict) or set(self._binding) != {"path", "rootId"}
                        or not isinstance(self._binding["path"], str)
                        or not Path(self._binding["path"]).is_absolute()
                        or not isinstance(self._binding["rootId"], str)
                        or not ROOT_ID.fullmatch(self._binding["rootId"])):
                    raise ValidationError("数据库绑定信息无效")

    def _put(self, key, value):
        self._db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (key, _json(value).decode("utf-8")))

    def _check(self):
        if self._closed:
            raise StorageError("存储已关闭")

    @property
    def state(self):
        with self._lock:
            self._check()
            return deepcopy(self._state)

    @property
    def revision(self):
        with self._lock:
            return self._revision

    @property
    def storage_epoch(self):
        with self._lock:
            return self._storage_epoch

    @property
    def binding(self):
        with self._lock:
            return deepcopy(self._binding)

    def _asset(self, sha):
        if not isinstance(sha, str) or not HASH.fullmatch(sha):
            raise ValidationError("素材哈希无效")
        path = self._assets_dir / sha[:2] / (sha + ".bin")
        _no_links(path)
        return path

    @property
    def thumbnail_cache_dir(self):
        with self._lock:
            self._check()
        return self._thumbs_dir

    def thumbnail_sources(self, media_ids):
        """Batch lookup of asset paths and stat signatures for thumbnail decodes.

        Read-only, no hashing; missing or mismatched assets are simply omitted.
        """
        if not isinstance(media_ids, (list, tuple, set)):
            raise ValidationError("素材列表无效")
        unique = [item for item in dict.fromkeys(media_ids) if isinstance(item, str) and item]
        if not unique:
            return {}
        if len(unique) > 5000:
            raise ValidationError("素材列表过大")
        with self._lock:
            self._check()
            placeholders = ",".join("?" * len(unique))
            rows = self._db.execute(
                f"SELECT id,sha256,size FROM assets WHERE id IN ({placeholders})",
                unique).fetchall()
        result = {}
        for media_id, sha, size in rows:
            try:
                path = self._asset(sha)
                info = path.lstat()
            except (OSError, StorageError):
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_size != size:
                continue
            result[media_id] = {"sha256": sha, "size": size,
                                "mtime_ns": info.st_mtime_ns, "path": path}
        return result

    def _snapshot(self):
        with self._lock:
            self._check()
            live = validate_state(self._state)
            return (deepcopy(self._state), self._revision, deepcopy(self._binding),
                    {row[0]: {"sha256": row[1], "size": row[2]}
                     for row in self._db.execute("SELECT id,sha256,size FROM assets") if row[0] in live})

    def _ingest(self, source: Path | bytes, expected_size: int) -> dict:
        temporary = self._staging_dir / (uuid.uuid4().hex + ".asset")
        sha, size = hashlib.sha256(), 0
        try:
            if isinstance(source, bytes):
                stream = io.BytesIO(source)
            elif isinstance(source, (Path, str, os.PathLike)):
                source = _absolute(source)
                if not source.is_file():
                    raise StorageError("素材源文件不存在")
                stream = source.open("rb")
            else:
                raise ValidationError("素材必须是文件路径或字节")
            with stream, temporary.open("xb") as output:
                for block in iter(lambda: stream.read(CHUNK), b""):
                    size += len(block)
                    if size > expected_size or size > MAX_ASSET_BYTES:
                        raise ValidationError("素材大小与卡片不一致")
                    sha.update(block)
                    output.write(block)
                output.flush()
                os.fsync(output.fileno())
            if size != expected_size:
                raise ValidationError("素材大小与卡片不一致")
            digest = sha.hexdigest()
            target = self._asset(digest)
            target.parent.mkdir(exist_ok=True)
            if target.exists():
                info = target.stat()
                signature = (info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino)
                if (info.st_size != size
                        or (self._verified_assets.get((digest, size)) != signature
                            and _digest(target) != (digest, size))):
                    raise StorageError("已有素材损坏，已停止保存")
            else:
                _replace_file(temporary, target)
            info = target.stat()
            self._verified_assets[(digest, size)] = (info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino)
            return {"sha256": digest, "size": size}
        finally:
            temporary.unlink(missing_ok=True)

    def _verify_assets(self, cards, records, force_hash=True):
        checked = set()
        total = 0
        for media_id, card in cards.items():
            record = records.get(media_id)
            if record is None or record["size"] != card["size"]:
                raise ValidationError("素材缺失或大小不一致：" + media_id)
            total += record["size"]
            if total > MAX_TOTAL_BYTES:
                raise ValidationError("素材总容量过大")
            key = (record["sha256"], record["size"])
            if key not in checked:
                try:
                    path = self._asset(record["sha256"])
                    info = path.stat()
                    signature = (info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino)
                    if info.st_size != record["size"]:
                        raise StorageError("素材字节校验失败：" + media_id)
                    if force_hash or self._verified_assets.get(key) != signature:
                        if _digest(path) != key:
                            raise StorageError("素材字节校验失败：" + media_id)
                        self._verified_assets[key] = signature
                except FileNotFoundError as exc:
                    raise StorageError("素材文件缺失：" + media_id) from exc
                checked.add(key)

    def _commit(self, state, records, binding=..., require_empty=False, binding_pending=False,
                history=(), storage_epoch=None):
        with self._lock:
            self._check()
            if require_empty and (self._revision != 0 or self._binding is not None):
                raise StorageError("导入仅支持尚未使用的原生库")
            revision = self._revision + 1
            with self._db:
                for item in history:
                    encoded = _json(item).decode("utf-8")
                    previous = self._db.execute("SELECT payload FROM asset_history WHERE id=?",
                                                (item["history_id"],)).fetchone()
                    if previous is not None and previous[0] != encoded:
                        raise ValidationError("历史记录标识冲突")
                    self._db.execute("INSERT OR IGNORE INTO asset_history VALUES (?,?)",
                                     (item["history_id"], encoded))
                self._put("state", state)
                self._put("revision", revision)
                # This table maps current references only. History is a separate,
                # persistent protection set, never an accidental stale upsert.
                self._db.execute("DELETE FROM assets")
                for media_id, record in records.items():
                    self._db.execute("INSERT OR REPLACE INTO assets VALUES (?,?,?)",
                                     (media_id, record["sha256"], record["size"]))
                if binding is not ...:
                    self._put("binding", binding)
                    self._put("binding_pending", binding_pending)
                if storage_epoch is not None:
                    self._put("storage_epoch", storage_epoch)
            self._state, self._revision = deepcopy(state), revision
            if storage_epoch is not None:
                self._storage_epoch = storage_epoch
            if binding is not ...:
                self._binding = deepcopy(binding)
                self._binding_pending = binding_pending

    def save(self, state, additions=None):
        with self._lock:
            epoch = self._storage_epoch
        state = deepcopy(state)
        cards = validate_state(state)
        additions = {} if additions is None else additions
        if not isinstance(additions, dict) or not set(additions) <= cards.keys():
            raise ValidationError("新增素材未被草稿引用")
        with self._save_lock:
            with self._lock:
                if epoch != self._storage_epoch:
                    raise StorageError("草稿已恢复，请重新载入后保存")
            _, _, _, records = self._snapshot()
            for media_id, source in additions.items():
                records[media_id] = self._ingest(source, cards[media_id]["size"])
            self._verify_assets(cards, records, force_hash=False)
            self._commit(state, {key: records[key] for key in cards})

    def asset_path(self, media_id) -> Path:
        with self._lock:
            self._check()
            if media_id not in validate_state(self._state):
                raise StorageError("素材已删除")
            row = self._db.execute("SELECT sha256,size FROM assets WHERE id=?", (media_id,)).fetchone()
        if row is None:
            raise StorageError("素材不存在")
        path = self._asset(row[0])
        if not path.is_file() or path.stat().st_size != row[1]:
            raise StorageError("素材文件缺失或大小错误")
        return path

    @_asset_reader
    def materialize_asset(self, card) -> Path:
        state, _, _, records = self._snapshot()
        actual = validate_state(state).get(card.get("id"))
        if actual is None:
            raise StorageError("素材已删除")
        record = records[actual["id"]]
        self._verify_assets({actual["id"]: actual}, records)
        target = self._cache_dir / record["sha256"] / (safe_name(actual["title"])[:82] + "." + actual["ext"])
        _no_links(target)
        target.parent.mkdir(exist_ok=True)
        if target.exists() and _digest(target) == (record["sha256"], record["size"]):
            return target
        self._copy_asset(self._asset(record["sha256"]), target, record)
        return target

    def _target_card(self, category_id, page_id, media_id):
        for category in self._state["categories"]:
            if category["id"] == category_id:
                for page in category["pages"]:
                    if page["id"] == page_id:
                        for card in page["media"]:
                            if card["id"] == media_id and card["kind"] == "image":
                                return page, card
        raise StorageError("原图片或目标页已不存在")

    def capture_target(self, category_id, page_id, media_id):
        with self._lock:
            self._check()
            self._target_card(category_id, page_id, media_id)
            row = self._db.execute("SELECT sha256 FROM assets WHERE id=?", (media_id,)).fetchone()
            if row is None:
                raise StorageError("原图片缺少素材登记")
            return {"category_id": category_id, "page_id": page_id, "media_id": media_id,
                    "source_sha256": row[0], "storage_epoch": self._storage_epoch}

    def pin_asset(self, media_id):
        with self._asset_io_lock:
            with self._lock:
                self._check()
                card = deepcopy(validate_state(self._state).get(media_id))
                if card is None:
                    raise StorageError("素材已删除")
                row = self._db.execute("SELECT sha256,size FROM assets WHERE id=?", (media_id,)).fetchone()
                if row is None:
                    raise StorageError("素材不存在")
                self._pins[row[0]] = self._pins.get(row[0], 0) + 1
                lease = _AssetLease(self, row[0], self._asset(row[0]))
            try:
                self._verify_assets({media_id: card}, {media_id: {"sha256": row[0], "size": row[1]}})
                return lease
            except BaseException:
                lease.release()
                raise

    def apply_generated(self, target, data, metadata, action):
        if (action not in ("overwrite", "new") or not isinstance(data, bytes) or not data
                or len(data) > MAX_ASSET_BYTES or not isinstance(metadata, dict)):
            raise ValidationError("生成图片参数无效")
        if (not isinstance(metadata.get("mime_type"), str)
                or not metadata["mime_type"].startswith("image/")
                or not isinstance(metadata.get("extension"), str)
                or not re.fullmatch(r"[A-Za-z0-9]{1,16}", metadata["extension"])
                or any(type(metadata.get(key)) is not int or not 0 < metadata[key] <= 100_000
                       for key in ("width", "height"))):
            raise ValidationError("生成图片格式无效")
        if (not isinstance(target, dict) or set(target) != {
                "category_id", "page_id", "media_id", "source_sha256", "storage_epoch"}):
            raise ValidationError("生成目标无效")
        with self._save_lock:
            with self._lock:
                self._check()
                page, old = self._target_card(target["category_id"], target["page_id"], target["media_id"])
                row = self._db.execute("SELECT sha256,size FROM assets WHERE id=?", (old["id"],)).fetchone()
                if (target["storage_epoch"] != self._storage_epoch or row is None
                        or row[0] != target["source_sha256"]):
                    raise StorageError("原图片已变化，请重新打开图片")
                state = deepcopy(self._state)
                old = deepcopy(old)
                history = []
                if action == "overwrite":
                    history.append({"history_id": str(uuid.uuid4()), "category_id": target["category_id"],
                                    "page_id": target["page_id"], "media_id": old["id"],
                                    "card": old, "sha256": row[0], "size": row[1],
                                    "created_at": datetime.now(timezone.utc).isoformat()})
            self._verify_assets({old["id"]: old}, {old["id"]: {"sha256": row[0], "size": row[1]}})
            record = self._ingest(data, len(data))
            _, _, _, records = self._snapshot()
            new = deepcopy(old)
            new.update({"ext": metadata["extension"].lower(), "type": metadata["mime_type"],
                        "size": len(data), "width": metadata["width"], "height": metadata["height"]})
            if action == "new":
                new["id"] = str(uuid.uuid4())
                new["created"] = int(datetime.now(timezone.utc).timestamp() * 1000)
                new["title"] = old["title"] + " · AI"
            new["name"] = Path(old["name"]).stem + "." + new["ext"]
            for category in state["categories"]:
                if category["id"] == target["category_id"]:
                    for page in category["pages"]:
                        if page["id"] == target["page_id"]:
                            if action == "new":
                                page["media"].append(new)
                            else:
                                page["media"] = [new if c["id"] == old["id"] else c for c in page["media"]]
            cards = validate_state(state)
            records[new["id"]] = record
            self._verify_assets(cards, records, force_hash=False)
            self._commit(state, {key: records[key] for key in cards}, history=history)
            return {"state": self.state, "revision": self.revision, "media_id": new["id"],
                    "storage_epoch": self.storage_epoch}

    def create_generated(self, category_id, page_id, data, metadata):
        """Append a generated image as a new media card on the target page."""
        if (not isinstance(data, bytes) or not data
                or len(data) > MAX_ASSET_BYTES or not isinstance(metadata, dict)):
            raise ValidationError("生成图片参数无效")
        if (not isinstance(metadata.get("mime_type"), str)
                or not metadata["mime_type"].startswith("image/")
                or not isinstance(metadata.get("extension"), str)
                or not re.fullmatch(r"[A-Za-z0-9]{1,16}", metadata["extension"])
                or any(type(metadata.get(key)) is not int or not 0 < metadata[key] <= 100_000
                       for key in ("width", "height"))):
            raise ValidationError("生成图片格式无效")
        with self._save_lock:
            with self._lock:
                self._check()
                state = deepcopy(self._state)
            page = next((page for category in state["categories"] if category["id"] == category_id
                         for page in category["pages"] if page["id"] == page_id), None)
            if page is None:
                raise StorageError("目标页面已不存在")
            record = self._ingest(data, len(data))
            _, _, _, records = self._snapshot()
            number = 1
            while any(card.get("title") == f"AI 生图 {number}" for card in page["media"]):
                number += 1
            extension = metadata["extension"].lower()
            card = {"id": str(uuid.uuid4()), "name": f"AI-生图-{number}.{extension}",
                    "title": f"AI 生图 {number}", "kind": "image", "type": metadata["mime_type"],
                    "ext": extension, "size": len(data),
                    "created": int(datetime.now(timezone.utc).timestamp() * 1000),
                    "width": metadata["width"], "height": metadata["height"]}
            page["media"].append(card)
            cards = validate_state(state)
            records[card["id"]] = record
            self._verify_assets(cards, records, force_hash=False)
            self._commit(state, {key: records[key] for key in cards})
            return {"state": self.state, "revision": self.revision, "media_id": card["id"],
                    "storage_epoch": self.storage_epoch}

    @staticmethod
    def _page_location(state, category_id, page_id):
        for ci, category in enumerate(state["categories"]):
            if category["id"] == category_id:
                for pi, page in enumerate(category["pages"]):
                    if page["id"] == page_id:
                        return ci, pi, category, page
        raise ValidationError("目标页面不存在")

    def _asset_records(self, media_ids):
        ids = [media_id for media_id in media_ids if isinstance(media_id, str)]
        if not ids:
            return {}
        with self._lock:
            self._check()
            placeholders = ",".join("?" * len(ids))
            rows = self._db.execute(
                f"SELECT id,sha256,size FROM assets WHERE id IN ({placeholders})", ids).fetchall()
        return {row[0]: {"sha256": row[1], "size": row[2]} for row in rows}

    def _page_records(self, page):
        return self._asset_records([card.get("id") for card in page.get("media", [])])

    def absorb_page_media(self, category_id, page_id):
        """Import unregistered files dropped into the current page's 素材 folder.

        Scanning, metadata comparison and new-file hashing run without holding
        the save lock; only the final state mutation is transactional. Files
        already on their registered canonical paths and unchanged duplicate
        files identified by cached size/mtime skip content hashing. When no new
        file exists the method returns without writing SQLite or mirroring.
        """
        with self._lock:
            self._check()
            if self._binding is None:
                raise StorageError("请先设置保存目录")
            binding = deepcopy(self._binding)
            category_index = page_index = None
            category_name = None
            page_media = None
            for ci, category in enumerate(self._state["categories"]):
                if category["id"] == category_id:
                    for pi, candidate_page in enumerate(category["pages"]):
                        if candidate_page["id"] == page_id:
                            category_index, page_index = ci, pi
                            category_name = category["name"]
                            page_media = deepcopy(candidate_page.get("media", []))
            if page_media is None:
                raise ValidationError("目标页面不存在")
        base_rel = f"{category_index + 1:02d}-" + safe_name(category_name) + f"/第{page_index + 1}页"
        with self._folder_lock:
            root, manifest = self._bound_root(binding, check_paths=False)
            manifest_revision = manifest.get("revision")
        material_dir = root / Path(base_rel) / "素材"
        if not material_dir.exists():
            return {"added": [], "skipped": [], "revision": self.revision,
                    "synced_revision": manifest_revision}
        if _linked(material_dir) or not material_dir.is_dir():
            raise StorageError("素材目录无效")
        desired_cards = {}
        for index, card in enumerate(page_media):
            filename = (f"{index + 1:02d}-" + safe_name(card["title"])[:82] + "."
                        + safe_name(card["ext"])[:16])
            desired_cards[(base_rel + "/素材/" + filename).casefold()] = card
        page_records = self._asset_records([card.get("id") for card in page_media])
        existing_hashes = {
            (page_records[card["id"]]["sha256"], page_records[card["id"]]["size"])
            for card in page_media if card.get("id") in page_records}
        candidates, skipped = [], []
        for path in sorted(material_dir.iterdir(), key=lambda item: item.name.casefold()):
            name = path.name
            if name.startswith("."):
                continue
            try:
                if _linked(path):
                    continue
                info = path.lstat()
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            relative_key = (base_rel + "/素材/" + name).casefold()
            if relative_key in desired_cards:
                # Canonical mirror path is already registered; unchanged size
                # metadata confirms it without opening or hashing the file.
                expected = desired_cards[relative_key].get("size")
                if info.st_size != expected:
                    raise StorageError("已登记素材文件大小与记录不一致：" + name)
                skipped.append(name)
                continue
            cache_key = os.path.normcase(os.path.abspath(str(path)))
            signature = (info.st_size, info.st_mtime_ns)
            if self._material_skip_cache.get(cache_key) == signature:
                skipped.append(name)
                continue
            if info.st_size > MAX_ASSET_BYTES:
                raise ValidationError("素材文件过大：" + name)
            mime_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            kind = ("image" if mime_type.startswith("image/") else
                    "video" if mime_type.startswith("video/") else "document")
            ext = asset_extension(name, mime_type)
            record = self._ingest(path, info.st_size)
            digest_key = (record["sha256"], record["size"])
            if digest_key in existing_hashes:
                self._material_skip_cache[cache_key] = signature
                skipped.append(name)
                continue
            existing_hashes.add(digest_key)
            self._material_skip_cache.pop(cache_key, None)
            candidates.append({"source": path, "name": name, "signature": signature,
                               "record": record, "mime_type": mime_type, "kind": kind,
                               "ext": ext, "title": Path(name).stem.strip()})
        if not candidates:
            return {"added": [], "skipped": skipped, "revision": self.revision,
                    "synced_revision": manifest_revision}
        added_cards, new_records = [], {}
        use_incremental = False
        with self._save_lock:
            with self._lock:
                self._check()
                if self._binding != binding:
                    raise StorageError("保存目录已变化，请重试")
                state = deepcopy(self._state)
                pre_revision = self._revision
            category_index, page_index, category, page = self._page_location(state, category_id, page_id)
            base_rel = f"{category_index + 1:02d}-" + safe_name(category["name"]) + f"/第{page_index + 1}页"
            page_records = self._page_records(page)
            existing_hashes = {
                (page_records[card["id"]]["sha256"], page_records[card["id"]]["size"])
                for card in page.get("media", []) if card["id"] in page_records}
            for candidate in candidates:
                source = candidate["source"]
                try:
                    if _linked(source):
                        continue
                    info = source.lstat()
                except OSError:
                    continue
                if not stat.S_ISREG(info.st_mode):
                    continue
                if (info.st_size, info.st_mtime_ns) != candidate["signature"]:
                    raise StorageError("素材文件在刷新期间发生变化，请重试：" + candidate["name"])
                record = candidate["record"]
                digest_key = (record["sha256"], record["size"])
                if digest_key in existing_hashes:
                    self._material_skip_cache[os.path.normcase(os.path.abspath(str(source)))] = candidate["signature"]
                    skipped.append(candidate["name"])
                    continue
                title = candidate["title"]
                if not title:
                    label = {"image": "图片", "video": "视频", "document": "文档"}[candidate["kind"]]
                    title = label + " " + str(len(page["media"]) + 1)
                card = {"id": str(uuid.uuid4()), "name": candidate["name"], "title": title,
                        "kind": candidate["kind"], "type": candidate["mime_type"],
                        "ext": candidate["ext"], "size": record["size"],
                        "created": int(datetime.now(timezone.utc).timestamp() * 1000)}
                page["media"].append(card)
                existing_hashes.add(digest_key)
                new_records[card["id"]] = record
                index = len(page["media"]) - 1
                canonical_rel = (base_rel + "/素材/" + f"{index + 1:02d}-"
                                 + safe_name(title)[:82] + "." + safe_name(candidate["ext"])[:16])
                added_cards.append({"card": card, "source": source,
                                    "relative": canonical_rel, "record": record})
            if not added_cards:
                return {"added": [], "skipped": skipped, "revision": self.revision,
                        "synced_revision": manifest_revision}
            with self._folder_lock:
                root, manifest = self._bound_root(binding, check_paths=False)
                old_files = list(manifest.get("files", []))
                manifest_revision = manifest.get("revision")
            use_incremental = manifest_revision == pre_revision
            managed_before = {str(relative).casefold() for relative in old_files}
            source_norm = {os.path.normcase(os.path.abspath(str(item["source"])))
                           for item in added_cards}
            for item in added_cards:
                target = root / Path(item["relative"])
                if target.exists():
                    if item["relative"].casefold() in managed_before:
                        continue
                    if os.path.normcase(os.path.abspath(str(target))) in source_norm:
                        continue
                    raise StorageError("目标素材文件路径已被占用，未导入：" + item["relative"])
            cards_map = validate_state(state)
            with self._lock:
                self._check()
                all_records = {row[0]: {"sha256": row[1], "size": row[2]}
                               for row in self._db.execute("SELECT id,sha256,size FROM assets")}
            for media_id, record in new_records.items():
                all_records[media_id] = record
            live_ids = set(cards_map)
            records_live = {media_id: all_records[media_id] for media_id in live_ids}
            page_cards = {card["id"]: cards_map[card["id"]] for card in page["media"]}
            self._verify_assets(page_cards, records_live, force_hash=False)
            self._commit(state, records_live)
            commit_revision = self.revision

        moved = []
        added_info = []
        try:
            with self._folder_lock:
                root, manifest = self._bound_root(binding, check_paths=False)
                directories = set(manifest.get("directories", []))
                directories.update(_prefixes(manifest.get("files", [])))
                directories.add(base_rel)
                directories.add(base_rel + "/素材")
                self._write_manifest(root, binding["rootId"], manifest.get("files", []),
                                     directories, manifest.get("revision"), manifest.get("pending"))
            target_norm = {os.path.normcase(os.path.abspath(str(root / Path(item["relative"]))))
                           for item in added_cards}
            for item in added_cards:
                source = item["source"]
                if os.path.normcase(os.path.abspath(str(source))) in target_norm:
                    temporary = source.with_name(".draftbox-adopt-" + uuid.uuid4().hex + ".tmp")
                    _replace_file(source, temporary)
                    moved.append((source, temporary, item))
            sync_result = None
            if use_incremental:
                sync_result = self._sync_incremental_page(
                    binding, base_rel, added_cards, commit_revision)
            if sync_result is None:
                sync_result = self.sync()
            moved_by_source = {os.path.normcase(os.path.abspath(str(source))): temporary
                               for source, temporary, _ in moved}
            for item in added_cards:
                target = root / Path(item["relative"])
                expected = (item["record"]["sha256"], item["record"]["size"])
                if not target.is_file() or _digest(target) != expected:
                    raise StorageError("素材同步校验失败：" + str(target))
            for item in added_cards:
                source = item["source"]
                target = root / Path(item["relative"])
                key = os.path.normcase(os.path.abspath(str(source)))
                temporary = moved_by_source.get(key)
                if temporary is not None:
                    try:
                        temporary.unlink()
                    except OSError:
                        pass
                elif os.path.normcase(os.path.abspath(str(target))) != key:
                    try:
                        if (source.is_file() and not _linked(source)
                                and _digest(source) == (item["record"]["sha256"], item["record"]["size"])):
                            source.unlink()
                    except OSError:
                        pass
                added_info.append({
                    "media_id": item["card"]["id"], "title": item["card"]["title"],
                    "name": item["card"]["name"], "kind": item["card"]["kind"],
                    "size": item["card"]["size"], "ext": item["card"]["ext"],
                    "type": item["card"]["type"], "source_path": str(source),
                    "mirrored_path": str(target),
                })
            return {"added": added_info, "skipped": skipped, "revision": self.revision,
                    "synced_revision": sync_result.get("synced_revision", sync_result.get("revision")),
                    "incremental": bool(sync_result.get("incremental"))}
        except Exception:
            for source, temporary, _ in moved:
                try:
                    if temporary.exists() and not source.exists():
                        os.replace(temporary, source)
                except OSError:
                    pass
            raise

    def _sync_incremental_page(self, binding, base_rel, added_cards, expected_revision):
        """Mirror only the refreshed page, its index and manifest changes.

        Uses a fresh snapshot; if another write advanced the revision in the
        meantime returns None so the caller can fall back to a full sync.
        """
        with self._sync_lock, self._asset_io_lock:
            state, revision, current_binding, records = self._snapshot()
            if current_binding != binding or revision != expected_revision:
                return None
            validate_state(state)
            files, index = self._disk_snapshot(state, binding, records)
            page_prefix = base_rel + "/"
            page_prefix_cf = page_prefix.casefold()
            page_files = {relative: value for relative, value in files.items()
                          if relative.casefold().startswith(page_prefix_cf)}
            added_rels = {item["relative"] for item in added_cards}
            if not added_rels <= page_files.keys():
                return None
            changed = set(added_rels)
            text_rel = page_prefix + "文字.txt"
            if text_rel in page_files:
                changed.add(text_rel)
            changed.add(AI_INDEX)
            root, old_manifest = self._bound_root(binding, check_paths=False)
            old_files = list(old_manifest.get("files", []))
            recovered = set(old_files)
            for item in old_manifest.get("pending", []):
                target = self._child(root, item["path"])
                if target.exists():
                    if not target.is_file() or _digest(target) != (item["sha256"], item["size"]):
                        raise StorageError("待提交文件已被其他内容占用：" + item["path"])
                    recovered.add(item["path"])
            old_files = sorted(recovered)
            managed_before = {relative.casefold() for relative in old_files}
            directories = set(old_manifest.get("directories", [])) | _prefixes(old_files)
            directories.add(base_rel)
            directories.add(base_rel + "/素材")
            final_files = {relative for relative in old_files
                           if not relative.casefold().startswith(page_prefix_cf)}
            final_files |= page_files.keys()
            final_files.add(AI_INDEX)
            for relative in sorted(changed):
                target = self._child(root, relative)
                if target.exists():
                    if not target.is_file():
                        raise StorageError("文件被同名目录占用：" + relative)
                    if relative.casefold() not in managed_before:
                        raise StorageError("发现非草稿箱文件重名：" + relative)
            pending = []
            for relative in sorted(changed):
                if relative.casefold() in managed_before:
                    continue
                value = files[relative]
                record = ({"size": len(value), "sha256": hashlib.sha256(value).hexdigest()}
                          if isinstance(value, bytes) else value)
                pending.append({"path": relative, **record})
            owned = {directory.casefold() for directory in directories}
            for directory in sorted(_prefixes([*changed, *page_files.keys()]),
                                    key=lambda value: (value.count("/"), value)):
                self._ensure_directory(root, directory, owned)
                directories.add(directory)
            with self._folder_lock:
                root, latest = self._bound_root(binding, check_paths=False)
                directories |= set(latest.get("directories", []))
                self._write_manifest(root, binding["rootId"], old_files, directories,
                                     old_manifest.get("revision"), pending)
            for relative in sorted(changed):
                target = self._child(root, relative)
                value = files[relative]
                replace = relative.casefold() in managed_before
                if isinstance(value, bytes):
                    _atomic_bytes(target, value, replace=replace)
                else:
                    self._copy_asset(self._asset(value["sha256"]), target, value, replace=replace)
            final_list = sorted(final_files)
            with self._folder_lock:
                root, current = self._bound_root(binding, check_paths=False)
                concurrent = set(current.get("directories", [])) - directories
                directories |= concurrent
                self._write_manifest(root, binding["rootId"], final_list, directories, revision)
            desired = {relative.casefold() for relative in final_list}
            for relative in old_files:
                if (relative.casefold().startswith(page_prefix_cf)
                        and relative.casefold() not in desired):
                    target = self._child(root, relative)
                    if target.exists():
                        if not target.is_file():
                            raise StorageError("旧托管文件被目录占用")
                        target.unlink()
            with self._folder_lock:
                root, current = self._bound_root(binding, check_paths=False)
                concurrent = set(current.get("directories", [])) - directories
                retained = _prefixes(final_list) | concurrent
                for directory in sorted(directories - retained, key=lambda value: -value.count("/")):
                    candidate = self._child(root, directory)
                    if candidate.is_dir() and not any(candidate.iterdir()):
                        candidate.rmdir()
                self._write_manifest(root, binding["rootId"], final_list, retained, revision)
            return {"revision": revision, "synced_revision": revision, "files": len(final_list),
                    "storage_epoch": self.storage_epoch, "rootId": binding["rootId"],
                    "root": str(root), "index": index, "incremental": True}

    def _read_manifest(self, root: Path, check_paths=True):
        _no_links(root)
        if not root.is_dir():
            raise StorageError("绑定目录离线或已移动")
        path = self._child(root, DISK_MANIFEST)
        if not path.exists():
            if any(root.iterdir()):
                raise StorageError("「草稿箱文件」已有其他文件，需要先导入或另选目录")
            return None
        if not path.is_file() or path.stat().st_size > MAX_MANIFEST_BYTES:
            raise ValidationError("目录管理清单无效")
        manifest = _read_json(path.read_bytes())
        if (not isinstance(manifest, dict) or manifest.get("format") != DISK_FORMAT
                or not isinstance(manifest.get("rootId"), str)
                or not ROOT_ID.fullmatch(manifest["rootId"])
                or not isinstance(manifest.get("files"), list)
                or len(manifest["files"]) > MAX_ENTRIES
                or any(not _disk_path_ok(p) for p in manifest["files"])):
            raise ValidationError("目录管理清单格式不正确")
        if len({p.casefold() for p in manifest["files"]}) != len(manifest["files"]):
            raise ValidationError("目录管理清单存在重复路径")
        dirs = manifest.get("directories", [])
        if (not isinstance(dirs, list) or len(dirs) > MAX_ENTRIES
                or any(not _directory_ok(p) for p in dirs)
                or len({p.casefold() for p in dirs}) != len(dirs)):
            raise ValidationError("目录管理清单的目录无效")
        pending = manifest.get("pending", [])
        if not isinstance(pending, list) or len(pending) > MAX_ENTRIES:
            raise ValidationError("目录待提交清单无效")
        pending_names = set()
        for item in pending:
            if (not isinstance(item, dict) or not _disk_path_ok(item.get("path"))
                    or not isinstance(item.get("sha256"), str) or not HASH.fullmatch(item["sha256"])
                    or type(item.get("size")) is not int or not 0 <= item["size"] <= MAX_ASSET_BYTES
                    or item["path"].casefold() in pending_names):
                raise ValidationError("目录待提交项目无效")
            pending_names.add(item["path"].casefold())
        # Validate even stale entries before trusting ownership for overwrite/delete.
        if check_paths:
            for relative in [*manifest["files"], *dirs, *(item["path"] for item in pending)]:
                self._child(root, relative)
        return manifest

    def _child(self, root: Path, relative: str) -> Path:
        if (not isinstance(relative, str) or not relative or "\\" in relative or ":" in relative
                or any(x in ("", ".", "..") for x in relative.split("/"))
                or relative.startswith("/")):
            raise ValidationError("目录路径越界")
        current = root
        _no_links(root)
        for component in relative.split("/"):
            if current.exists():
                if not current.is_dir():
                    raise StorageError("路径被同名文件占用")
                if os.name == "nt":
                    current /= component
                else:
                    matches = [p for p in current.iterdir() if p.name.casefold() == component.casefold()]
                    if len(matches) > 1:
                        raise StorageError("存在 Windows 大小写重名路径")
                    current = matches[0] if matches else current / component
            else:
                current /= component
            _no_links(current)
        if not current.resolve(strict=False).is_relative_to(root.resolve()):
            raise ValidationError("目录路径越界")
        return current

    def _binding_candidate(self, path, expected_root_id, importing=False):
        selected = _absolute(path)
        if not selected.is_dir():
            raise StorageError("请选择存在的保存总目录")
        root = self._child(selected, DISK_ROOT)
        if self.data_dir.is_relative_to(root) or root.is_relative_to(self.data_dir):
            raise StorageError("保存目录不能包含应用主数据库")
        manifest = self._read_manifest(root) if root.exists() else None
        current = self.binding
        if expected_root_id is None and current and Path(current["path"]) == selected:
            expected_root_id = current["rootId"]
        if expected_root_id is not None and (not isinstance(expected_root_id, str) or not ROOT_ID.fullmatch(expected_root_id)):
            raise ValidationError("保存目录标识无效")
        if manifest:
            if expected_root_id != manifest["rootId"]:
                raise StorageError("已有草稿目录必须先核对标识并完整导入")
            if not importing and self.revision == 0 and manifest["files"]:
                raise StorageError("初始空草稿不能覆盖已有目录，请先完整导入")
            root_id = manifest["rootId"]
        else:
            if expected_root_id is not None:
                raise StorageError("所选目录缺少已核对的目录标识")
            root_id = str(uuid.uuid4())
        return {"path": str(selected), "rootId": root_id}, root, manifest

    def bind(self, path: Path, expected_root_id=None):
        with self._sync_lock, self._folder_lock:
            binding, root, manifest = self._binding_candidate(path, expected_root_id)
            if manifest is None:
                root.mkdir(exist_ok=True)
                self._write_manifest(root, binding["rootId"], [], [])
            with self._lock:
                self._check()
                with self._db:
                    self._put("binding", binding)
                    self._put("binding_pending", False)
                self._binding = binding
                self._binding_pending = False

    def unbind(self):
        with self._sync_lock, self._lock:
            self._check()
            with self._db:
                self._put("binding", None)
                self._put("binding_pending", False)
            self._binding = None
            self._binding_pending = False

    def _bound_root(self, binding, check_paths=True):
        if binding is None:
            raise StorageError("请先设置保存目录")
        if binding != self.binding:
            raise StorageError("保存目录已变化，请重试")
        selected = _absolute(binding["path"])
        if not selected.is_dir():
            raise StorageError("绑定目录离线或已移动，本地草稿已保留")
        root = self._child(selected, DISK_ROOT)
        with self._lock:
            pending = self._binding_pending and binding == self._binding
        if pending:
            # An import may record a new destination without touching it. Only a
            # later explicit folder action initializes that still-empty location.
            if not root.exists():
                root.mkdir()
            manifest = self._read_manifest(root, check_paths=check_paths)
            if manifest is None:
                self._write_manifest(root, binding["rootId"], [], [])
                manifest = self._read_manifest(root, check_paths=check_paths)
        else:
            manifest = self._read_manifest(root, check_paths=check_paths)
        if manifest is None or manifest["rootId"] != binding["rootId"]:
            raise StorageError("保存目录身份已改变，已停止同步")
        if pending:
            with self._lock:
                with self._db:
                    self._put("binding_pending", False)
                self._binding_pending = False
        return root, manifest

    def _write_manifest(self, root, root_id, files, directories, revision=None, pending=None):
        manifest = {"format": DISK_FORMAT, "rootId": root_id, "files": sorted(files),
                    "directories": sorted(directories), "updatedAt": datetime.now(timezone.utc).isoformat()}
        if revision is not None:
            manifest["revision"] = revision
        if pending:
            manifest["pending"] = pending
        _atomic_bytes(self._child(root, DISK_MANIFEST),
                      json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))

    def _ensure_directory(self, root, relative, owned):
        parts = relative.split("/")
        for length in range(1, len(parts) + 1):
            rel = "/".join(parts[:length])
            candidate = self._child(root, rel)
            if candidate.exists():
                if not candidate.is_dir():
                    raise StorageError("目录被同名文件占用：" + rel)
                if rel.casefold() not in owned and any(candidate.iterdir()):
                    raise StorageError("非草稿箱目录重名：" + rel)
            else:
                candidate.mkdir()
            owned.add(rel.casefold())
        return self._child(root, relative)

    def page_directory(self, category_id, page_id, create=True):
        with self._lock:
            state, _, binding, _ = self._snapshot()
            epoch = self._storage_epoch
        parts = None
        for ci, category in enumerate(state["categories"]):
            if category["id"] == category_id:
                for pi, page in enumerate(category["pages"]):
                    if page["id"] == page_id:
                        parts = [f"{ci + 1:02d}-" + safe_name(category["name"]), f"第{pi + 1}页"]
        if parts is None:
            raise ValidationError("页面不属于当前分类")
        with self._folder_lock:
            with self._lock:
                if epoch != self._storage_epoch:
                    raise StorageError("草稿已恢复，请重新打开目录")
            root, manifest = self._bound_root(binding, check_paths=False)
            relative = "/".join(parts)
            if create:
                directories = set(manifest.get("directories", [])) | _prefixes(manifest["files"])
                owned = {p.casefold() for p in directories}
                self._ensure_directory(root, relative, owned)
                directories.update((parts[0], relative))
                self._write_manifest(root, binding["rootId"], manifest["files"], directories,
                                     manifest.get("revision"), manifest.get("pending"))
            result = self._child(root, relative)
            if not result.is_dir():
                raise StorageError("当前页目录尚不存在")
            return result

    def index_path(self):
        binding = self.binding
        with self._folder_lock:
            root, _ = self._bound_root(binding, check_paths=False)
            return self._child(root, AI_INDEX)

    def _disk_snapshot(self, state, binding, records):
        root = Path(binding["path"]) / DISK_ROOT
        def absolute(relative):
            return str(root / Path(relative))
        index = {"format": "draftbox-ai-index", "version": 1,
                 "description": "本清单描述草稿箱管理的全部分类、页面及文件。relative_path 相对于本 JSON 所在目录，absolute_path 为用户填写总目录后生成的 Windows 路径。AI 须具有对应本地目录读取权限；请按路径读取原文件，不要根据文件名猜测内容。",
                 "root_path": str(root), "index_path": absolute(AI_INDEX),
                 "path_source": "user_provided", "categories": []}
        files = {}
        for ci, category in enumerate(state["categories"]):
            category_rel = f"{ci + 1:02d}-" + safe_name(category["name"])
            cat = {"title": category["name"], "relative_path": category_rel,
                   "absolute_path": absolute(category_rel), "pages": []}
            index["categories"].append(cat)
            for pi, page in enumerate(category["pages"]):
                base = category_rel + f"/第{pi + 1}页"
                text_path = base + "/文字.txt"
                item = {"page": pi + 1, "title": f"第{pi + 1}页", "relative_path": base,
                        "absolute_path": absolute(base),
                        "text_file": {"relative_path": text_path, "absolute_path": absolute(text_path)},
                        "text_cards": [{"number": i + 1, "title": f"文字 {i + 1}", "content": card["text"]}
                                       for i, card in enumerate(page["text"])], "assets": []}
                cat["pages"].append(item)
                files[text_path] = ("\ufeff" + "\r\n\r\n".join(c["text"] for c in page["text"])).encode("utf-8")
                for i, card in enumerate(page["media"]):
                    filename = f"{i + 1:02d}-" + safe_name(card["title"])[:82] + "." + safe_name(card["ext"])[:16]
                    rel = base + "/素材/" + filename
                    item["assets"].append({"number": i + 1, "title": card["title"], "kind": card["kind"],
                                           "filename": filename, "original_filename": card["name"],
                                           "mime_type": card["type"], "size_bytes": card["size"],
                                           "relative_path": rel, "absolute_path": absolute(rel), "available": True})
                    files[rel] = records[card["id"]]
        index["file_count"] = len(files)
        files[AI_INDEX] = json.dumps(index, ensure_ascii=False, indent=2).encode("utf-8")
        if len(files) != len({p.casefold() for p in files}) or any(not _disk_path_ok(p) for p in files):
            raise ValidationError("生成的磁盘路径无效或重复")
        return files, index

    def _copy_asset(self, source, target, record, replace=True):
        _no_links(target)
        temporary = target.with_name(".draftbox-" + uuid.uuid4().hex + ".tmp")
        sha, size = hashlib.sha256(), 0
        try:
            with source.open("rb") as stream, temporary.open("xb") as output:
                for block in iter(lambda: stream.read(CHUNK), b""):
                    sha.update(block)
                    size += len(block)
                    output.write(block)
                output.flush()
                os.fsync(output.fileno())
            if (sha.hexdigest(), size) != (record["sha256"], record["size"]):
                raise StorageError("素材复制校验失败")
            _publish(temporary, target, replace=replace)
        finally:
            temporary.unlink(missing_ok=True)

    def sync(self):
        with self._sync_lock, self._asset_io_lock:
            state, revision, binding, records = self._snapshot()
            cards = validate_state(state)
            # This streams bytes without holding the state lock.
            self._verify_assets(cards, records)
            if binding is None:
                raise StorageError("请先设置保存目录")
            files, index = self._disk_snapshot(state, binding, records)
            # Full path validation and recovery hashing may take time. Fast folder
            # actions can run concurrently; only manifest updates use their lock.
            root, old = self._bound_root(binding)
            if revision == 0 and (old["files"] or old.get("pending")):
                raise StorageError("初始空草稿不能覆盖已有目录")
            recovered = set(old["files"])
            for item in old.get("pending", []):
                target = self._child(root, item["path"])
                if target.exists():
                    if not target.is_file() or _digest(target) != (item["sha256"], item["size"]):
                        raise StorageError("待提交文件已被其他内容占用：" + item["path"])
                    recovered.add(item["path"])
            old["files"] = sorted(recovered)
            managed = {p.casefold() for p in old["files"]}
            directories = set(old.get("directories", [])) | _prefixes(old["files"])
            # All names are checked before the first data file is changed.
            for rel in files:
                target = self._child(root, rel)
                if target.exists() and rel.casefold() not in managed:
                    raise StorageError("发现非草稿箱文件重名：" + rel)
                if target.exists() and not target.is_file():
                    raise StorageError("文件被同名目录占用：" + rel)
            pending = []
            for relative, value in files.items():
                if relative.casefold() not in managed:
                    record = ({"size": len(value), "sha256": hashlib.sha256(value).hexdigest()}
                              if isinstance(value, bytes) else value)
                    pending.append({"path": relative, **record})
            with self._folder_lock:
                root, latest = self._bound_root(binding, check_paths=False)
                directories |= set(latest.get("directories", []))
                owned = {p.casefold() for p in directories}
                for directory in sorted(_prefixes(files), key=lambda p: (p.count("/"), p)):
                    self._ensure_directory(root, directory, owned)
                    directories.add(directory)
                # Directory ownership is available to the fast page action while
                # media copies run. Pending files are never trusted by name alone.
                self._write_manifest(root, binding["rootId"], old["files"], directories,
                                     old.get("revision"), pending)
            # Immutable content lets UI save/replace assets while an older revision mirrors.
            for relative, value in files.items():
                target = self._child(root, relative)
                if isinstance(value, bytes):
                    _atomic_bytes(target, value, replace=relative.casefold() in managed)
                else:
                    self._copy_asset(self._asset(value["sha256"]), target, value,
                                     replace=relative.casefold() in managed)
            with self._folder_lock:
                root, current = self._bound_root(binding, check_paths=False)
                concurrent_directories = set(current.get("directories", [])) - directories
                directories |= concurrent_directories
                # Record completed new files before removing any previously owned file.
                # Windows spelling-only renames have one physical path.
                union_by_case = {p.casefold(): p for p in old["files"]}
                union_by_case.update({p.casefold(): p for p in files})
                self._write_manifest(root, binding["rootId"], union_by_case.values(), directories)
            desired = {p.casefold() for p in files}
            for relative in old["files"]:
                if relative.casefold() not in desired:
                    target = self._child(root, relative)
                    if target.exists():
                        if not target.is_file():
                            raise StorageError("旧托管文件被目录占用")
                        target.unlink()
            with self._folder_lock:
                root, current = self._bound_root(binding, check_paths=False)
                concurrent_directories |= set(current.get("directories", [])) - directories
                retained_dirs = _prefixes(files) | concurrent_directories
                for directory in sorted(directories - retained_dirs, key=lambda p: -p.count("/")):
                    candidate = self._child(root, directory)
                    if candidate.is_dir() and not any(candidate.iterdir()):
                        candidate.rmdir()
                self._write_manifest(root, binding["rootId"], files, retained_dirs, revision)
            return {"revision": revision, "synced_revision": revision, "files": len(files),
                    "storage_epoch": self.storage_epoch,
                    "rootId": binding["rootId"], "root": str(root), "index": index}

    @_asset_reader
    def describe(self):
        state, revision, binding, records = self._snapshot()
        cards = validate_state(state)
        self._verify_assets(cards, records)
        pages = [page for category in state["categories"] for page in category["pages"]]
        return {"schema": "draftbox-native-description-v1", "revision": revision,
                "state_sha256": hashlib.sha256(_json(state)).hexdigest(),
                "categories": len(state["categories"]), "pages": len(pages),
                "text_cards": sum(len(p["text"]) for p in pages), "media_count": len(cards),
                "media_bytes": sum(c["size"] for c in cards.values()),
                "media": [{"id": key, "size": records[key]["size"], "sha256": records[key]["sha256"]}
                          for key in cards], "binding": binding}

    @_asset_reader
    def export_index(self, destination: Path):
        state, _, binding, records = self._snapshot()
        self._verify_assets(validate_state(state), records)
        # The legacy download also works before binding; absolute paths are null.
        files, index = self._disk_snapshot(state, binding or {"path": ""}, records)
        if binding is None:
            index["root_path"] = index["index_path"] = None
            index["path_source"] = "relative_only"
            for category in index["categories"]:
                category["absolute_path"] = None
                for page in category["pages"]:
                    page["absolute_path"] = page["text_file"]["absolute_path"] = None
                    for asset in page["assets"]:
                        asset["absolute_path"] = None
        target = _absolute(destination)
        if target.is_relative_to(self.data_dir):
            raise StorageError("目录说明不能覆盖应用主数据")
        target.parent.mkdir(parents=True, exist_ok=True)
        _atomic_bytes(target, json.dumps(index, ensure_ascii=False, indent=2).encode("utf-8"))
        return target

    @_asset_reader
    def description_text(self, include_absolute_paths=False, group_by_category=True):
        state, revision, binding, records = self._snapshot()
        self._verify_assets(validate_state(state), records)
        _, index = self._disk_snapshot(state, binding or {"path": ""}, records)
        if include_absolute_paths and binding is not None:
            with self._folder_lock:
                _, manifest = self._bound_root(binding, check_paths=False)
                if manifest.get("revision") != revision:
                    raise StorageError("保存目录尚未同步最新草稿")
        lines = ["# 草稿箱说明", ""]
        def heading(value):
            return str(value).replace("\r", " ").replace("\n", " ")
        def code(value):
            # Variable fences preserve names containing literal backticks.
            fence = "`" * (max([len(m.group()) for m in re.finditer(r"`+", value)] or [0]) + 1)
            return fence + " " + value + " " + fence
        for category in index["categories"]:
            if group_by_category:
                lines.extend(["## " + heading(category["title"]), ""])
            for page in category["pages"]:
                label = page["title"] if group_by_category else category["title"] + " / " + page["title"]
                lines.extend([("### " if group_by_category else "## ") + heading(label), ""])
                lines.extend(["文字文件：" + code(page["text_file"]["relative_path"]), ""])
                if include_absolute_paths and binding:
                    lines.extend(["绝对路径：" + code(page["text_file"]["absolute_path"]), ""])
                for card in page["text_cards"]:
                    lines.extend(["#### " + card["title"], "", card["content"], ""])
                for asset in page["assets"]:
                    lines.extend(["- " + heading(asset["title"]) + "：" + code(asset["relative_path"])])
                    if include_absolute_paths and binding:
                        lines.append("  绝对路径：" + code(asset["absolute_path"]))
                lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    def export_description(self, path, include_absolute_paths=False, group_by_category=True,
                           *, expected_revision=None, expected_epoch=None):
        # Render without the save lock. Publication is the commit point: reject
        # a changed snapshot before replacing an existing user output.
        with self._lock:
            self._check()
            revision=self._revision if expected_revision is None else expected_revision
            epoch=self._storage_epoch if expected_epoch is None else expected_epoch
            binding=deepcopy(self._binding)
        text = self.description_text(include_absolute_paths, group_by_category)
        target = _absolute(path)
        if target.is_relative_to(self.data_dir):
            raise StorageError("说明文档不能覆盖应用主数据")
        with self._save_lock:
            with self._lock:
                self._check()
                if (type(revision) is not int or type(epoch) is not int or
                        revision!=self._revision or epoch!=self._storage_epoch or binding!=self._binding):
                    raise StorageError('草稿已变化，未覆盖原说明文档')
            target.parent.mkdir(parents=True, exist_ok=True)
            _atomic_bytes(target, text.encode("utf-8"))
        return target

    def _history(self):
        with self._lock:
            self._check()
            return [_read_json(row[0].encode("utf-8")) for row in
                    self._db.execute("SELECT payload FROM asset_history ORDER BY id")]

    def _validate_history(self, item):
        fields = {"history_id", "category_id", "page_id", "media_id", "card", "sha256", "size", "created_at"}
        if (not isinstance(item, dict) or set(item) != fields
                or any(not isinstance(item[key], str) or not 0 < len(item[key]) <= 256
                       for key in ("history_id", "category_id", "page_id", "media_id", "created_at"))
                or not isinstance(item["sha256"], str) or not HASH.fullmatch(item["sha256"])
                or type(item["size"]) is not int or not 0 <= item["size"] <= MAX_ASSET_BYTES):
            raise ValidationError("历史记录无效")
        card = item["card"]
        test_state = {"version": 1, "activeCategory": item["category_id"], "categories": [
            {"id": item["category_id"], "name": "history", "activePage": item["page_id"], "pages": [
                {"id": item["page_id"], "text": [], "media": [card]}]}]}
        validate_state(test_state)
        if card["id"] != item["media_id"] or card["size"] != item["size"] or card["kind"] != "image":
            raise ValidationError("历史记录与旧卡片不一致")
        return item

    @_asset_reader
    def export_backup(self, path: Path):
        return self._write_backup(path)

    def _write_backup(self, path, private=False):
        # The caller holds asset_io for the complete snapshot/read lifetime.
        with self._lock:
            state, revision, binding, records = self._snapshot()
            history = self._history()
        cards = validate_state(state)
        self._verify_assets(cards, records)
        if (len(cards) + len(history) > MAX_ENTRIES
                or sum(records[key]["size"] for key in cards) + sum(h["size"] for h in history) > MAX_TOTAL_BYTES):
            raise ValidationError("备份素材数量或总容量过大")
        target = _absolute(path)
        if target.is_relative_to(self.data_dir):
            if not private or target.parent != self._recovery_dir or not re.fullmatch(r"before-restore-[0-9a-f]{32}\.zip", target.name):
                raise StorageError("备份不能覆盖应用主数据")
        elif private:
            raise StorageError("恢复前备份路径无效")
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(".draftbox-" + uuid.uuid4().hex + ".zip")
        media, exported_history = [], []
        try:
            with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
                def write_blob(record, number):
                    relative = f"assets/{number}.bin"
                    sha, size = hashlib.sha256(), 0
                    with self._asset(record["sha256"]).open("rb") as source, archive.open(relative, "w", force_zip64=True) as output:
                        for block in iter(lambda: source.read(CHUNK), b""):
                            output.write(block)
                            sha.update(block)
                            size += len(block)
                    if (sha.hexdigest(), size) != (record["sha256"], record["size"]):
                        raise StorageError("导出时素材校验失败")
                    return relative
                for key in cards:
                    record = records[key]
                    media.append({"id": key, "path": write_blob(record, len(media)), **record})
                for item in history:
                    self._validate_history(item)
                    exported_history.append({**item, "path": write_blob(item, len(media) + len(exported_history))})
                if len(media) + len(exported_history) > MAX_ENTRIES:
                    raise ValidationError("备份项目过多")
                info = {"format": BACKUP_FORMAT, "version": 2, "state": state, "media": media,
                        "history": exported_history,
                        "binding": {"name": Path(binding["path"]).name, "rootId": binding["rootId"]} if binding else None,
                        "native_revision": revision}
                encoded = _json(info)
                if len(encoded) > MAX_MANIFEST_BYTES:
                    raise ValidationError("备份清单过大")
                archive.writestr("manifest.json", encoded)
            with temporary.open("r+b") as stream:
                os.fsync(stream.fileno())
            _no_links(target)
            _replace_file(temporary, target)
            return target
        finally:
            temporary.unlink(missing_ok=True)

    @contextmanager
    def _validated_package(self, path):
        source = _absolute(path)
        if not source.is_file():
            raise StorageError("备份包不存在")
        if source.stat().st_size > MAX_TOTAL_BYTES + MAX_MANIFEST_BYTES + MAX_ENTRIES * 1024:
            raise ValidationError("备份包文件容量过大")
        staging = Path(tempfile.mkdtemp(prefix="import-", dir=self._staging_dir))
        try:
            try:
                with source.open("rb") as stream:
                    package_sha = hashlib.sha256()
                    for block in iter(lambda: stream.read(CHUNK), b""):
                        package_sha.update(block)
                    stream.seek(0)
                    with zipfile.ZipFile(stream, "r") as archive:
                        infos = archive.infolist()
                        names = [item.filename for item in infos]
                        if len(infos) > MAX_ENTRIES + 1 or len({n.casefold() for n in names}) != len(names):
                            raise ValidationError("备份包项目过多或重复路径")
                        for item in infos:
                            mode = (item.external_attr >> 16) & 0xFFFF
                            if (item.orig_filename != item.filename or item.is_dir() or stat.S_ISLNK(mode)
                                    or (mode and stat.S_IFMT(mode) not in (0, stat.S_IFREG)) or item.flag_bits & 1
                                    or (item.filename != "manifest.json" and not re.fullmatch(r"assets/[0-9]+\.bin", item.filename))):
                                raise ValidationError("备份包包含越界、链接或未支持项目")
                            limit = MAX_MANIFEST_BYTES if item.filename == "manifest.json" else MAX_ASSET_BYTES
                            if not 0 <= item.file_size <= limit:
                                raise ValidationError("备份包单项容量过大")
                        if sum(i.file_size for i in infos) > MAX_TOTAL_BYTES + MAX_MANIFEST_BYTES:
                            raise ValidationError("备份包总容量过大")
                        if "manifest.json" not in names:
                            raise ValidationError("备份包缺少清单")
                        manifest = _read_json(archive.read("manifest.json"))
                        if not isinstance(manifest, dict) or manifest.get("format") not in (PACKAGE_FORMAT, BACKUP_FORMAT):
                            raise ValidationError("备份包版本无效")
                        native = manifest["format"] == BACKUP_FORMAT
                        if native and (type(manifest.get("version")) is not int or manifest["version"] != 2):
                            raise ValidationError("原生备份包版本无效")
                        state = manifest.get("state")
                        cards = validate_state(state)
                        items = manifest.get("media")
                        history_items = manifest.get("history") if native else []
                        if not isinstance(items, list) or len(items) != len(cards) or not isinstance(history_items, list):
                            raise ValidationError("备份包素材登记数量不一致")
                        package_binding = manifest.get("binding")
                        if package_binding is not None and (not isinstance(package_binding, dict)
                                or not isinstance(package_binding.get("name"), str)
                                or (package_binding.get("rootId") is not None and (not isinstance(package_binding["rootId"], str)
                                    or not ROOT_ID.fullmatch(package_binding["rootId"])))):
                            raise ValidationError("备份包绑定信息无效")
                        records, staged, history, history_ids = {}, {}, [], set()
                        expected = {"manifest.json"}
                        expected_fold, name_set, total = {"manifest.json"}, set(names), 0
                        for number, item in enumerate(items + history_items):
                            if not isinstance(item, dict):
                                raise ValidationError("素材登记无效")
                            relative = item.get("path")
                            if (not isinstance(relative, str) or not re.fullmatch(r"assets/[0-9]+\.bin", relative)
                                    or relative.casefold() in expected_fold
                                    or type(item.get("size")) is not int or not 0 <= item["size"] <= MAX_ASSET_BYTES
                                    or not isinstance(item.get("sha256"), str) or not HASH.fullmatch(item["sha256"])):
                                raise ValidationError("素材登记路径、大小或哈希无效")
                            expected.add(relative)
                            expected_fold.add(relative.casefold())
                            total += item["size"]
                            if total > MAX_TOTAL_BYTES:
                                raise ValidationError("备份包素材总容量过大")
                            if number < len(items):
                                key = item.get("id")
                                if not isinstance(key, str) or key not in cards or key in records or item["size"] != cards[key]["size"]:
                                    raise ValidationError("素材登记 ID 或大小无效")
                                records[key] = {"sha256": item["sha256"], "size": item["size"]}
                            else:
                                entry = self._validate_history({k: v for k, v in item.items() if k != "path"})
                                if entry["history_id"] in history_ids:
                                    raise ValidationError("备份包历史记录重复")
                                history_ids.add(entry["history_id"])
                                history.append(entry)
                            if relative not in name_set or archive.getinfo(relative).file_size != item["size"]:
                                raise ValidationError("备份包素材缺失或大小不一致")
                            output_path = staging / (str(number) + ".bin")
                            sha, size = hashlib.sha256(), 0
                            with archive.open(relative, "r") as incoming, output_path.open("xb") as output:
                                for block in iter(lambda: incoming.read(CHUNK), b""):
                                    size += len(block)
                                    if size > item["size"]:
                                        raise ValidationError("解压素材超过登记大小")
                                    sha.update(block)
                                    output.write(block)
                                output.flush()
                                os.fsync(output.fileno())
                            if (sha.hexdigest(), size) != (item["sha256"], item["size"]):
                                raise ValidationError("素材 SHA-256 或大小不一致")
                            if item["sha256"] in staged and staged[item["sha256"]][1] != item["size"]:
                                raise ValidationError("同一素材哈希大小不一致")
                            staged[item["sha256"]] = (output_path, size)
                        if set(names) != expected or set(records) != set(cards):
                            raise ValidationError("备份包存在未登记项目或缺失引用")
                yield {"state": state, "records": records, "history": history, "staged": staged,
                       "binding": package_binding, "package_sha256": package_sha.hexdigest()}
            except (zipfile.BadZipFile, KeyError, EOFError, RuntimeError) as exc:
                if isinstance(exc, StorageError):
                    raise
                raise ValidationError("备份包损坏或无法读取") from exc
        finally:
            if not staging.resolve().is_relative_to(self._staging_dir.resolve()):
                raise StorageError("暂存路径越界，已停止清理")
            _no_links(staging)
            shutil.rmtree(staging)

    def _publish_package(self, package):
        for sha, (source, size) in package["staged"].items():
            if self._ingest(source, size) != {"sha256": sha, "size": size}:
                raise ValidationError("暂存素材在提交前发生变化")

    def import_package(self, path: Path, binding_path=None, expected_root_id=None):
        with self._save_lock, self._sync_lock, self._asset_io_lock, self._folder_lock:
            if self.revision != 0 or self.binding is not None:
                raise StorageError("导入仅支持尚未使用的原生库")
            with self._validated_package(path) as package:
                package_binding = package["binding"]
                binding, binding_pending = None, False
                if binding_path is not None:
                    if (expected_root_id is not None and package_binding and package_binding.get("rootId")
                            and expected_root_id != package_binding["rootId"]):
                        raise ValidationError("迁移包与所选目录标识不一致")
                    binding, _, disk_manifest = self._binding_candidate(binding_path, expected_root_id, importing=True)
                    binding_pending = disk_manifest is None
                elif expected_root_id is not None:
                    raise ValidationError("目录标识必须与明确目录路径一同使用")
                self._publish_package(package)
                self._commit(package["state"], package["records"], binding=binding, require_empty=True,
                             binding_pending=binding_pending, history=package["history"])
                result = self.describe()
                result.update({"verified": True, "package_sha256": package["package_sha256"]})
                return result

    @staticmethod
    def _check_cancel(cancel_token):
        if cancel_token is None:
            return
        if callable(cancel_token):
            cancelled = cancel_token()
        elif hasattr(cancel_token, "is_set"):
            cancelled = cancel_token.is_set()
        else:
            cancelled = getattr(cancel_token, "cancelled", False)
            if callable(cancelled):
                cancelled = cancelled()
        if cancelled:
            raise StorageError("恢复已取消")

    def restore_backup(self, path, expected_revision, cancel_token=None):
        self._check_cancel(cancel_token)
        with self._validated_package(path) as package:
            self._check_cancel(cancel_token)
            with self._save_lock, self._sync_lock, self._asset_io_lock, self._folder_lock:
                with self._lock:
                    self._check()
                    if type(expected_revision) is not int or self._revision != expected_revision:
                        raise StorageError("草稿已变化，请重新确认恢复")
                self._check_cancel(cancel_token)
                backup_path = self._recovery_dir / ("before-restore-" + uuid.uuid4().hex + ".zip")
                self._write_backup(backup_path, private=True)
                # Verify the durable recovery package before publishing any new blob.
                with self._validated_package(backup_path):
                    pass
                self._check_cancel(cancel_token)
                self._publish_package(package)
                self._check_cancel(cancel_token)
                # Cancellation has no effect after entering this atomic commit.
                self._commit(package["state"], package["records"], history=package["history"],
                             storage_epoch=self._storage_epoch + 1)
                return {"state": self.state, "revision": self.revision, "backup_path": str(backup_path),
                        "storage_epoch": self.storage_epoch}

    @staticmethod
    def _file_signature(info):
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink)

    def _cleanup_candidates(self):
        # Called only behind the maintenance barrier. Unknown files, staging and
        # recovery remain untouched. Remaining cache files protect source blobs.
        with self._lock:
            self._check()
            cards = validate_state(self._state)
            records = {r[0]: r[1] for r in self._db.execute("SELECT id,sha256 FROM assets")}
            protected = {records[key] for key in cards}
            protected.update(item["sha256"] for item in self._history())
            protected.update(self._pins)
            pinned = set(self._pins)
        candidates = []
        _no_links(self._cache_dir)
        for folder in self._cache_dir.iterdir():
            if HASH.fullmatch(folder.name) and not _linked(folder) and folder.is_dir():
                cached = list(folder.iterdir())
                if cached:
                    protected.add(folder.name)
                if folder.name in pinned:
                    continue
                for path in cached:
                    if (not re.fullmatch(r"[A-Za-z0-9]{1,16}", path.suffix[1:])
                            or not 0 < len(path.stem) <= 82 or safe_name(path.stem) != path.stem or _linked(path)):
                        continue
                    try:
                        info = path.lstat()
                        if (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                                and _digest(path) == (folder.name, info.st_size)
                                and self._file_signature(path.lstat()) == self._file_signature(info)):
                            candidates.append((path, self._file_signature(info)))
                    except (OSError, StorageError):
                        continue
        _no_links(self._assets_dir)
        for folder in self._assets_dir.iterdir():
            if not re.fullmatch(r"[0-9a-f]{2}", folder.name) or _linked(folder) or not folder.is_dir():
                continue
            for path in folder.iterdir():
                if not re.fullmatch(r"[0-9a-f]{64}\.bin", path.name):
                    continue
                sha = path.stem
                if sha[:2] != folder.name or sha in protected or _linked(path):
                    continue
                try:
                    info = path.lstat()
                    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                            or _digest(path) != (sha, info.st_size)
                            or self._file_signature(path.lstat()) != self._file_signature(info)):
                        continue
                    candidates.append((path, self._file_signature(info)))
                except (OSError, StorageError):
                    continue
        return candidates

    def cleanup_preview(self):
        with self._save_lock, self._sync_lock, self._asset_io_lock:
            candidates = self._cleanup_candidates()
            return {"count": len(candidates), "bytes": sum(sig[2] for _, sig in candidates),
                    "revision": self.revision}

    def _delete_candidate(self, path, signature):
        _no_links(path)
        if self._file_signature(path.lstat()) != signature:
            return False
        if os.name != "nt":
            # The product is Windows-only. Without an OS exclusive-delete handle
            # there is no proof that another process is not using this file.
            return False
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateFileW
        create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                           wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        create.restype = wintypes.HANDLE
        close = kernel.CloseHandle
        close.argtypes = [wintypes.HANDLE]
        disposition = kernel.SetFileInformationByHandle
        disposition.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
        disposition.restype = wintypes.BOOL
        # No sharing: open readers/writers in other processes make this fail.
        # Delete the verified object through its handle, never by a raced name.
        handle = create(str(path), 0x80000000 | 0x10000, 0, None, 3, 0x00200000, None)
        if handle == ctypes.c_void_p(-1).value:
            return False
        try:
            _no_links(path)
            if self._file_signature(path.lstat()) != signature:
                return False
            delete = wintypes.BOOL(True)
            return bool(disposition(handle, 4, ctypes.byref(delete), ctypes.sizeof(delete)))
        finally:
            close(handle)

    def cleanup_orphans(self, expected_revision):
        with self._save_lock, self._sync_lock, self._asset_io_lock:
            if type(expected_revision) is not int or expected_revision != self.revision:
                raise StorageError("草稿已变化，请重新预览清理")
            candidates = self._cleanup_candidates()
            count, size = 0, 0
            attempted = set()
            # Cache removal can release an orphan source SHA. Re-evaluate once;
            # a failed exclusive open leaves its cache and source protected.
            for pass_number in range(2):
                for path, signature in candidates:
                    if path in attempted:
                        continue
                    attempted.add(path)
                    try:
                        if self._delete_candidate(path, signature):
                            count += 1
                            size += signature[2]
                    except (OSError, StorageError):
                        continue
                if pass_number == 0:
                    candidates = self._cleanup_candidates()
            return {"count": count, "bytes": size, "revision": self.revision}

    def close(self):
        with self._save_lock, self._sync_lock, self._asset_io_lock, self._lock:
            if not self._closed:
                self._db.close()
                self._closed = True
