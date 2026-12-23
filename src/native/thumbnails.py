"""Asynchronous scaled image thumbnails for the media grid.

Decoding never runs on the GUI thread. Results are cached in a bounded memory
LRU (QPixmap, GUI thread) and an on-disk PNG cache under the app data dir.
Page switches call begin_generation() so stale decodes are discarded.
"""
from __future__ import annotations

from collections import OrderedDict
import os
from pathlib import Path
import re
import threading
import uuid

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal
from PySide6.QtGui import QImageReader, QPixmap

THUMB_BUCKETS = (240, 360, 540, 720)
MEMORY_MAX_ITEMS = 180
MEMORY_MAX_BYTES = 64 * 1024 * 1024
DISK_MAX_FILES = 2000
DISK_MAX_BYTES = 200 * 1024 * 1024
MAX_SOURCE_PIXELS = 200_000_000
_DISK_NAME = re.compile(r"^([0-9a-f]{64})-([0-9]+)-([0-9]+)-([0-9]+)\.png$")
_TRIM_LOCK = threading.Lock()


def bucket_for(pixel_size):
    """Smallest bucket whose longest side covers the requested display pixels."""
    try:
        target = int(pixel_size)
    except (TypeError, ValueError):
        target = 0
    for bucket in THUMB_BUCKETS:
        if target <= bucket:
            return bucket
    return THUMB_BUCKETS[-1]


def disk_cache_name(source, bucket):
    return f"{source['sha256']}-{int(source['mtime_ns'])}-{int(source['size'])}-{int(bucket)}.png"


class MemoryThumbnailCache:
    """Bounded LRU of QPixmap keyed by (sha256, bucket). GUI thread only."""

    def __init__(self, max_items=MEMORY_MAX_ITEMS, max_bytes=MEMORY_MAX_BYTES):
        self.max_items = int(max_items)
        self.max_bytes = int(max_bytes)
        self._items = OrderedDict()
        self._bytes = 0

    @staticmethod
    def _size_of(pixmap):
        if pixmap is None or pixmap.isNull():
            return 0
        return int(pixmap.width()) * int(pixmap.height()) * 4

    def get(self, key):
        pixmap = self._items.get(key)
        if pixmap is None:
            return None
        self._items.move_to_end(key)
        return pixmap

    def put(self, key, pixmap):
        if pixmap is None or pixmap.isNull():
            return
        self._items.pop(key, None)
        size = self._size_of(pixmap)
        if size > self.max_bytes:
            return
        self._items[key] = pixmap
        self._bytes += size
        self._items.move_to_end(key)
        while len(self._items) > self.max_items or self._bytes > self.max_bytes:
            _, evicted = self._items.popitem(last=False)
            self._bytes -= self._size_of(evicted)

    def clear(self):
        self._items.clear()
        self._bytes = 0

    def __len__(self):
        return len(self._items)

    @property
    def bytes(self):
        return self._bytes


def _decode_scaled(source_path, bucket, cancelled):
    if cancelled.is_set():
        return None
    try:
        reader = QImageReader(str(source_path))
        reader.setAutoTransform(True)
    except Exception:
        return None
    size = reader.size()
    if size.isValid() and size.width() > 0 and size.height() > 0:
        if size.width() * size.height() > MAX_SOURCE_PIXELS:
            return None
        reader.setScaledSize(size.scaled(bucket, bucket, Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if cancelled.is_set() or image.isNull():
        return None
    if image.width() > bucket or image.height() > bucket:
        image = image.scaled(bucket, bucket, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    return image


def _read_disk_thumbnail(path, bucket):
    try:
        if not path.is_file():
            return None
        reader = QImageReader(str(path))
        reader.setAutoTransform(False)
        image = reader.read()
        if image.isNull():
            return None
        if image.width() > bucket or image.height() > bucket:
            return None
        return image
    except OSError:
        return None


def _write_disk_thumbnail(path, image):
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(".tmp-" + uuid.uuid4().hex + ".png")
        if not image.save(str(temporary), "PNG"):
            return False
        os.replace(temporary, path)
        temporary = None
        return True
    except OSError:
        return False
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def trim_disk_cache(directory, max_files=DISK_MAX_FILES, max_bytes=DISK_MAX_BYTES):
    """Keep the newest valid thumbnail files within count/byte limits."""
    if directory is None:
        return
    with _TRIM_LOCK:
        try:
            entries = []
            for path in directory.iterdir():
                if not path.is_file() or not _DISK_NAME.match(path.name):
                    continue
                try:
                    info = path.lstat()
                except OSError:
                    continue
                entries.append((info.st_mtime_ns, info.st_size, path))
        except OSError:
            return
        total = sum(size for _, size, _ in entries)
        if len(entries) <= max_files and total <= max_bytes:
            return
        entries.sort(key=lambda item: item[0])
        count = len(entries)
        for _mtime, size, path in entries:
            if count <= max_files and total <= max_bytes:
                break
            try:
                path.unlink()
            except OSError:
                continue
            count -= 1
            total -= size


class _JobSignals(QObject):
    done = Signal(int, object, object, str)


class _ThumbnailJob(QRunnable):
    def __init__(self, generation, key, source, bucket, cache_dir):
        super().__init__()
        self.generation = generation
        self.key = key
        self.source = dict(source)
        self.bucket = bucket
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.cancelled = threading.Event()
        self.signals = _JobSignals()
        self.origin = ""

    def cancel(self):
        self.cancelled.set()

    def run(self):
        image = None
        origin = ""
        try:
            if self.cancelled.is_set():
                return
            target = None
            if self.cache_dir is not None:
                target = self.cache_dir / disk_cache_name(self.source, self.bucket)
                image = _read_disk_thumbnail(target, self.bucket)
                if image is not None:
                    origin = "disk"
            if self.cancelled.is_set():
                image = None
                return
            if image is None:
                image = _decode_scaled(self.source["path"], self.bucket, self.cancelled)
                if image is not None:
                    origin = "decode"
                    if target is not None and not self.cancelled.is_set():
                        if _write_disk_thumbnail(target, image):
                            trim_disk_cache(self.cache_dir)
            self.origin = origin
        except Exception:
            image = None
        finally:
            if self.cancelled.is_set():
                image = None
            try:
                self.signals.done.emit(self.generation, self.key, image, origin)
            except RuntimeError:
                pass


class ThumbnailManager(QObject):
    """GUI-thread coordinator: memory LRU, dedupe, cancellation, disk cache."""

    def __init__(self, parent=None, *, cache_dir=None, memory_items=MEMORY_MAX_ITEMS,
                 memory_bytes=MEMORY_MAX_BYTES, disk_files=DISK_MAX_FILES,
                 disk_bytes=DISK_MAX_BYTES, pool=None):
        super().__init__(parent)
        self._cache_dir = Path(cache_dir) if cache_dir is not None else None
        self._disk_limits = (int(disk_files), int(disk_bytes))
        self._memory = MemoryThumbnailCache(memory_items, memory_bytes)
        self._pool = pool if pool is not None else QThreadPool(self)
        if pool is None:
            self._pool.setMaxThreadCount(2)
        self._generation = 0
        self._inflight = {}
        self._jobs = {}
        self._job_info = {}
        self._closed = False
        self._stats = {"memory_hits": 0, "disk_hits": 0, "decodes": 0, "delivered": 0}

    @property
    def memory(self):
        return self._memory

    def stats(self):
        return dict(self._stats, memory_items=len(self._memory),
                    memory_bytes=self._memory.bytes, inflight=len(self._inflight))

    def begin_generation(self, generation):
        self._generation = int(generation)
        for key, entry in list(self._inflight.items()):
            entry["listeners"].clear()
            try:
                entry["job"].cancel()
            except RuntimeError:
                pass
        self._inflight.clear()

    def request(self, *, generation, source, bucket, callback):
        if self._closed or int(generation) != self._generation:
            return False
        if not isinstance(source, dict) or not source.get("sha256") or "path" not in source:
            return False
        key = (source["sha256"], int(bucket))
        cached = self._memory.get(key)
        if cached is not None:
            self._stats["memory_hits"] += 1
            self._stats["delivered"] += 1
            try:
                callback(cached)
            except RuntimeError:
                pass
            return True
        existing = self._inflight.get(key)
        if existing is not None:
            existing["listeners"].append((int(generation), callback))
            return True
        job = _ThumbnailJob(int(generation), key, source, int(bucket), self._cache_dir)
        job.signals.done.connect(self._finished)
        self._inflight[key] = {"job": job, "generation": int(generation),
                               "listeners": [(int(generation), callback)]}
        self._jobs[id(job)] = job
        self._job_info[id(job)] = (int(generation), key)
        self._pool.start(job)
        return True

    def _finished(self, generation, key, image, origin):
        entry = self._inflight.get(key)
        if entry is None or entry["generation"] != generation:
            # Stale decode from an earlier generation; release its references.
            for job_id, info in list(self._job_info.items()):
                if info == (generation, key):
                    self._job_info.pop(job_id, None)
                    self._jobs.pop(job_id, None)
            return
        self._inflight.pop(key, None)
        job_id = id(entry["job"])
        self._job_info.pop(job_id, None)
        self._jobs.pop(job_id, None)
        if generation != self._generation or self._closed:
            return
        if image is None or image.isNull():
            return
        if origin == "disk":
            self._stats["disk_hits"] += 1
        elif origin == "decode":
            self._stats["decodes"] += 1
        pixmap = QPixmap.fromImage(image)
        self._memory.put(key, pixmap)
        for gen, callback in entry["listeners"]:
            if gen != self._generation:
                continue
            self._stats["delivered"] += 1
            try:
                callback(pixmap)
            except RuntimeError:
                pass  # The card was destroyed while the decode was running.

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        self._generation += 1
        for entry in list(self._inflight.values()):
            entry["listeners"].clear()
            try:
                entry["job"].cancel()
            except RuntimeError:
                pass
        self._inflight.clear()
        self._pool.clear()
        self._jobs.clear()
        self._job_info.clear()
        self._pool.waitForDone(1500)
