"""Offscreen mock checks for asynchronous thumbnails and page switching."""
from copy import deepcopy
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / 'src' / 'native'))
from PySide6 import QtCore, QtGui

from test_ai_integration import APP, settle
import thumbnails
from thumbnails import (MemoryThumbnailCache, ThumbnailManager, bucket_for,
                        disk_cache_name, trim_disk_cache)
from storage import Storage, ValidationError
from ui import NativeWindow


def png_bytes(width, height, color):
    image = QtGui.QImage(width, height, QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor(color))
    raw = QtCore.QByteArray()
    stream = QtCore.QBuffer(raw)
    stream.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(stream, 'PNG')
    return bytes(raw)


def write_png(path, color='#3366cc', width=480, height=320):
    path = Path(path)
    path.write_bytes(png_bytes(width, height, color))
    return path


def source_for(path, sha=None, mtime_ns=None, size=None):
    path = Path(path)
    info = path.stat()
    return {
        'sha256': sha or hashlib.sha256(path.read_bytes()).hexdigest(),
        'size': info.st_size if size is None else size,
        'mtime_ns': info.st_mtime_ns if mtime_ns is None else mtime_ns,
        'path': path,
    }


class BucketAndMemoryTests(unittest.TestCase):
    def test_bucket_rounds_up_to_supported_sizes(self):
        self.assertEqual(bucket_for(0), 240)
        self.assertEqual(bucket_for(120), 240)
        self.assertEqual(bucket_for(240), 240)
        self.assertEqual(bucket_for(241), 360)
        self.assertEqual(bucket_for(700), 720)
        self.assertEqual(bucket_for(5000), 720)
        self.assertEqual(bucket_for('bad'), 240)

    def test_memory_cache_is_lru_with_item_and_byte_limits(self):
        cache = MemoryThumbnailCache(max_items=2, max_bytes=10_000_000)
        a = QtGui.QPixmap(10, 10)
        b = QtGui.QPixmap(10, 10)
        c = QtGui.QPixmap(10, 10)
        cache.put('a', a)
        cache.put('b', b)
        self.assertIs(cache.get('a'), a)
        cache.put('c', c)  # b is least recently used
        self.assertIsNone(cache.get('b'))
        self.assertIs(cache.get('a'), a)
        self.assertIs(cache.get('c'), c)
        self.assertEqual(len(cache), 2)
        tiny = MemoryThumbnailCache(max_items=10, max_bytes=10 * 10 * 4)
        tiny.put('a', QtGui.QPixmap(10, 10))
        self.assertEqual(len(tiny), 1)
        tiny.put('b', QtGui.QPixmap(10, 10))
        self.assertEqual(len(tiny), 1)
        self.assertIsNone(tiny.get('a'))
        self.assertLessEqual(tiny.bytes, 10 * 10 * 4)


class ThumbnailManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='thumbs-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cache_dir = self.root / 'thumbs'
        self.managers = []

    def tearDown(self):
        for manager in self.managers:
            manager.shutdown()

    def manager(self, **kwargs):
        manager = ThumbnailManager(cache_dir=kwargs.pop('cache_dir', self.cache_dir), **kwargs)
        self.managers.append(manager)
        return manager

    def wait_for(self, predicate, timeout=10):
        settle(predicate, timeout=timeout)

    def test_background_decode_scales_and_second_request_hits_memory(self):
        source_path = write_png(self.root / 'large.png', '#cc4422', 800, 600)
        source = source_for(source_path)
        manager = self.manager()
        received = []
        self.assertTrue(manager.request(generation=0, source=source, bucket=240,
                                        callback=received.append))
        self.wait_for(lambda: received)
        pixmap = received[0]
        self.assertEqual((pixmap.width(), pixmap.height()), (240, 180))
        stats = manager.stats()
        self.assertEqual((stats['decodes'], stats['memory_hits'], stats['delivered']), (1, 0, 1))
        on_disk = self.cache_dir / disk_cache_name(source, 240)
        self.assertTrue(on_disk.is_file(), 'decoded thumbnail is persisted to the disk cache')
        second = []
        self.assertTrue(manager.request(generation=0, source=source, bucket=240,
                                        callback=second.append))
        self.assertEqual(len(second), 1, 'memory hits are delivered synchronously')
        self.assertEqual(second[0].cacheKey(), pixmap.cacheKey())
        self.assertEqual(manager.stats()['memory_hits'], 1)
        self.assertEqual(manager.stats()['decodes'], 1)

    def test_disk_cache_survives_restart_and_signature_change_invalidates(self):
        source_path = write_png(self.root / 'photo.png', '#22aa66', 640, 480)
        source = source_for(source_path)
        first = self.manager()
        got = []
        first.request(generation=0, source=source, bucket=360, callback=got.append)
        self.wait_for(lambda: got)
        first.shutdown()
        second = self.manager()
        got2 = []
        second.request(generation=0, source=source, bucket=360, callback=got2.append)
        self.wait_for(lambda: got2)
        self.assertEqual((got2[0].width(), got2[0].height()), (360, 270))
        stats = second.stats()
        self.assertEqual((stats['disk_hits'], stats['decodes']), (1, 0))
        second.shutdown()
        # Same content hash, different mtime/size signature -> new cache key and decode.
        changed = dict(source, mtime_ns=source['mtime_ns'] + 1)
        third = self.manager()
        got3 = []
        third.request(generation=0, source=changed, bucket=360, callback=got3.append)
        self.wait_for(lambda: got3)
        self.assertEqual(third.stats()['decodes'], 1)
        self.assertEqual(third.stats()['disk_hits'], 0)
        self.assertTrue((self.cache_dir / disk_cache_name(source, 360)).is_file())
        self.assertTrue((self.cache_dir / disk_cache_name(changed, 360)).is_file())

    def test_generation_change_discards_stale_decodes_and_prevents_cross_image(self):
        a_path = write_png(self.root / 'a.png', '#ff0000', 640, 480)
        b_path = write_png(self.root / 'b.png', '#0000ff', 640, 480)
        source_a, source_b = source_for(a_path), source_for(b_path)
        real_decode = thumbnails._decode_scaled
        started = threading.Event()
        release = threading.Event()
        decoded_paths = []

        def controlled_decode(source_path, bucket, cancelled):
            decoded_paths.append(Path(source_path).name)
            if Path(source_path).name == 'a.png':
                started.set()
                release.wait(5)
            return real_decode(source_path, bucket, cancelled)

        manager = self.manager()
        a_calls, b_calls = [], []
        with patch.object(thumbnails, '_decode_scaled', side_effect=controlled_decode):
            manager.begin_generation(1)
            manager.request(generation=1, source=source_a, bucket=240, callback=a_calls.append)
            self.assertTrue(started.wait(5), 'first decode should start in the worker pool')
            manager.begin_generation(2)
            manager.request(generation=2, source=source_b, bucket=240, callback=b_calls.append)
            release.set()
            self.wait_for(lambda: b_calls)
            # Drain any queued stale completion.
            deadline = time.monotonic() + 0.3
            while time.monotonic() < deadline:
                APP.processEvents()
                time.sleep(0.01)
        self.assertEqual(a_calls, [], 'a decode from an abandoned page must be discarded')
        self.assertEqual(len(b_calls), 1)
        color = b_calls[0].toImage().pixelColor(b_calls[0].width() // 2, b_calls[0].height() // 2)
        self.assertGreater(color.blue(), 200)
        self.assertLess(color.red(), 40)
        self.assertEqual(manager.stats()['delivered'], 1)

    def test_stale_generation_request_is_rejected_and_shutdown_cancels(self):
        source = source_for(write_png(self.root / 's.png', '#33aa33'))
        manager = self.manager()
        manager.begin_generation(5)
        received = []
        self.assertFalse(manager.request(generation=4, source=source, bucket=240,
                                         callback=received.append))
        self.assertEqual(manager.stats()['inflight'], 0)
        manager.shutdown()
        self.assertFalse(manager.request(generation=5, source=source, bucket=240,
                                         callback=received.append))
        self.assertEqual(received, [])

    def test_missing_or_corrupt_source_does_not_crash(self):
        broken = self.root / 'broken.png'
        broken.write_bytes(b'not an image')
        source = source_for(broken)
        manager = self.manager()
        received = []
        self.assertTrue(manager.request(generation=0, source=source, bucket=240,
                                        callback=received.append))
        deadline = time.monotonic() + 0.5
        while time.monotonic() < deadline:
            APP.processEvents()
            time.sleep(0.01)
        self.assertEqual(received, [])
        self.assertEqual(manager.stats()['inflight'], 0)

    def test_trim_disk_cache_keeps_newest_and_ignores_unknown_files(self):
        directory = self.root / 'trim'
        directory.mkdir()
        files = []
        for index in range(4):
            name = f"{'a' * 64}-{index}-10-240.png"
            path = directory / name
            path.write_bytes(b'x' * 10)
            stamp = 1_000_000_000 + index * 1000
            os.utime(path, ns=(stamp, stamp))
            files.append(path)
        other = directory / 'notes.txt'
        other.write_text('keep', encoding='utf-8')
        trim_disk_cache(directory, max_files=2, max_bytes=10_000)
        self.assertFalse(files[0].exists())
        self.assertFalse(files[1].exists())
        self.assertTrue(files[2].exists())
        self.assertTrue(files[3].exists())
        self.assertTrue(other.exists())
        trim_disk_cache(directory, max_files=10, max_bytes=15)
        self.assertEqual([p.name for p in directory.iterdir() if p != other], [files[3].name])


class StorageThumbnailSourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='thumb-storage-')
        self.root = Path(self.temp.name)
        self.store = Storage(self.root / 'data')
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.store.close)

    def test_thumbnail_sources_batches_metadata_and_cache_dir_is_outside_data_mirror(self):
        red = png_bytes(64, 48, '#cc2222')
        blue = png_bytes(64, 48, '#2222cc')
        blobs = {'m-one': red, 'm-two': blue, 'm-doc': b'doc'}
        def media(key, kind, ext):
            return {'id': key, 'kind': kind, 'name': 'f.' + ext, 'title': '素材 ' + key,
                    'ext': ext, 'type': {'image': 'image/png', 'document': 'application/pdf'}[kind],
                    'size': len(blobs[key]), 'created': 1}
        state = {'version': 1, 'activeCategory': 'c', 'categories': [
            {'id': 'c', 'name': '分类', 'activePage': 'p', 'pages': [
                {'id': 'p', 'text': [], 'media': [media('m-one', 'image', 'png'),
                                                  media('m-two', 'image', 'png'),
                                                  media('m-doc', 'document', 'pdf')]}]}]}
        self.store.save(state, blobs)
        cache_dir = self.store.thumbnail_cache_dir
        self.assertEqual(cache_dir, self.store.data_dir / 'thumbs')
        self.assertTrue(cache_dir.is_dir())
        sources = self.store.thumbnail_sources(['m-one', 'm-two', 'unknown', 'm-one', ''])
        self.assertEqual(set(sources), {'m-one', 'm-two'})
        first = sources['m-one']
        self.assertEqual(first['sha256'], hashlib.sha256(red).hexdigest())
        self.assertEqual(first['size'], len(red))
        self.assertEqual(first['mtime_ns'], self.store.asset_path('m-one').stat().st_mtime_ns)
        self.assertEqual(first['path'], self.store.asset_path('m-one'))
        self.assertEqual(self.store.thumbnail_sources([]), {})
        with self.assertRaises(ValidationError):
            self.store.thumbnail_sources('m-one')
        # Writing a thumbnail never mirrors into the bound draft folder.
        (cache_dir / ('a' * 64 + '-1-2-240.png')).write_bytes(b'thumb')
        bound = self.root / 'bound'
        bound.mkdir()
        self.store.bind(bound)
        self.store.sync()
        self.assertFalse((bound / 'thumbs').exists())
        self.assertEqual(list(bound.rglob('thumbs')), [])
        self.assertTrue(self.store.thumbnail_cache_dir.is_dir())


class PageSwitchThumbnailTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='thumb-ui-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = Storage(self.root / 'data')
        self.window = NativeWindow(self.store, test_mode=True)
        self.window.show()
        settle()

    def tearDown(self):
        for dialog in list(self.window._dialogs):
            dialog.reject()
        self.window.close()
        settle(lambda: self.window._job is None and not self.window.isVisible())
        self.store.close()

    def test_cards_render_placeholder_immediately_then_fill_from_background(self):
        red = png_bytes(480, 320, '#cc2222')
        self.window.add_blob(red, 'red.png', 'image/png')
        card = self.window.media_cards[0]
        self.assertTrue(card.preview.image.isNull(), 'no synchronous decode on the GUI thread')
        self.assertIsNotNone(card.source)
        # Painting a placeholder must not fail or need the image.
        self.assertFalse(self.window.grab().isNull())
        settle(lambda: not card.preview.image.isNull())
        pixmap = card.preview.image
        self.assertLessEqual(max(pixmap.width(), pixmap.height()), thumbnails.THUMB_BUCKETS[-1])
        color = pixmap.toImage().pixelColor(pixmap.width() // 2, pixmap.height() // 2)
        self.assertGreater(color.red(), 180)
        self.assertLess(color.blue(), 60)
        on_disk = list(self.store.thumbnail_cache_dir.iterdir())
        self.assertTrue(any(p.suffix == '.png' for p in on_disk))

    def test_switching_back_uses_memory_cache_and_rapid_switching_keeps_pages_distinct(self):
        category = self.window.current_category()
        first_id = category['activePage']
        self.window.add_blob(png_bytes(480, 320, '#dd2222'), 'red.png', 'image/png')
        self.window.new_page()
        second_id = self.window.current_category()['activePage']
        self.window.add_blob(png_bytes(480, 320, '#2222dd'), 'blue.png', 'image/png')
        settle(lambda: all(not c.preview.image.isNull() for c in self.window.media_cards))
        # Warm first page into memory, then bounce rapidly without processing events.
        self.window.select_page(first_id)
        settle(lambda: all(not c.preview.image.isNull() for c in self.window.media_cards))
        for _ in range(5):
            self.window.select_page(second_id)
            self.window.select_page(first_id)
        self.window.select_page(second_id)
        cards = self.window.media_cards
        self.assertTrue(all(not c.preview.image.isNull() for c in cards),
                        'cached pages switch without waiting for background decodes')
        pixmap = cards[0].preview.image
        color = pixmap.toImage().pixelColor(pixmap.width() // 2, pixmap.height() // 2)
        self.assertGreater(color.blue(), 180)
        self.assertLess(color.red(), 80)
        self.assertEqual(len(self.window.current_page()['media']), 1)
        self.assertEqual(self.window.current_page()['media'][0]['name'], 'blue.png')

    def test_unseen_page_fills_after_switch_and_old_generation_is_discarded(self):
        first_id = self.window.current_category()['activePage']
        self.window.add_blob(png_bytes(480, 320, '#22aa22'), 'green.png', 'image/png')
        self.window.new_page()
        second_id = self.window.current_category()['activePage']
        self.window.add_blob(png_bytes(480, 320, '#dddd22'), 'yellow.png', 'image/png')
        # Clear memory so the final page must decode again.
        self.window.image_thumbs.memory.clear()
        self.window.select_page(first_id)
        card = self.window.media_cards[0]
        self.assertTrue(card.preview.image.isNull())
        self.window.select_page(second_id)  # abandon the first decode mid-flight
        settle(lambda: self.window.media_cards and not self.window.media_cards[0].preview.image.isNull())
        old_card = card
        try:
            self.assertTrue(old_card.preview.image.isNull() or old_card is not self.window.media_cards[0])
        except RuntimeError:
            pass
        pixmap = self.window.media_cards[0].preview.image
        color = pixmap.toImage().pixelColor(pixmap.width() // 2, pixmap.height() // 2)
        self.assertGreater(color.red(), 180)
        self.assertGreater(color.green(), 180)
        self.assertLess(color.blue(), 80)

    def test_select_page_writes_once_and_skips_same_page(self):
        first_id = self.window.current_category()['activePage']
        self.window.add_blob(png_bytes(64, 64, '#888888'), 'gray.png', 'image/png')
        self.window.new_page()
        second_id = self.window.current_category()['activePage']
        settle()
        with patch.object(self.store, 'save', wraps=self.store.save) as save:
            self.window.select_page(first_id)
            self.assertEqual(save.call_count, 1, 'page switch persists once')
            self.window.select_page(first_id)
            self.assertEqual(save.call_count, 1, 'same page switch does nothing')
            self.window.current_page()['text'].append({'id': 'pending-edit', 'text': '未落盘', 'created': 1})
            self.window.select_page(second_id)
            self.assertEqual(save.call_count, 2, 'pending edits and page switch share one write')
        self.assertEqual(self.window.current_category()['activePage'], second_id)
        self.assertEqual(self.store.state['categories'][0]['activePage'], second_id)

    def test_failed_page_switch_save_rolls_back(self):
        first_id = self.window.current_category()['activePage']
        self.window.new_page()
        second_id = self.window.current_category()['activePage']
        self.window.select_page(first_id)
        before = deepcopy(self.window.state)
        with patch.object(self.window, 'save_now', return_value=False):
            self.window.select_page(second_id)
        self.assertEqual(self.window.state, before)
        self.assertEqual(self.window.current_category()['activePage'], first_id)

    def test_close_shuts_down_image_thumbnail_pool(self):
        self.window.add_blob(png_bytes(64, 64, '#123456'), 'tiny.png', 'image/png')
        self.assertFalse(self.window.image_thumbs._closed)
        self.window.close()
        settle(lambda: not self.window.isVisible())
        self.assertTrue(self.window.image_thumbs._closed)


if __name__ == '__main__':
    unittest.main()
