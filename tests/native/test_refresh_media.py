"""Offscreen pure-Mock checks for refresh-from-素材 and external file safety."""
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / 'src' / 'native'))
from PySide6 import QtCore, QtTest

from test_ai_integration import APP, settle, png
import storage
from storage import DISK_MANIFEST, Storage, StorageError
from ui import NativeWindow


class RefreshFromMaterialsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='refresh-media-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = Storage(self.root / 'data')
        self.bound = self.root / 'bound'
        self.bound.mkdir()
        self.store.bind(self.bound)
        self.store.sync()
        self.category = self.store.state['categories'][0]
        self.page = self.category['pages'][0]

    def tearDown(self):
        self.store.close()

    def page_dir(self):
        return self.store.page_directory(self.category['id'], self.page['id'])

    def test_auto_sync_never_deletes_unregistered_external_files(self):
        # Page without media: external 素材 directory + file appear before refresh.
        page_dir = self.store.page_directory(self.category['id'], self.category['pages'][1]['id'])
        material = page_dir / '素材'
        material.mkdir()
        external = material / '外部新图.png'
        external.write_bytes(png('#336699'))
        state = self.store.state
        state['categories'][0]['pages'][1]['text'] = [{'id': 't-sync', 'text': '保存文字', 'created': 1}]
        self.store.save(state)
        self.store.sync()
        self.assertEqual(external.read_bytes(), png('#336699'))
        self.assertTrue(material.is_dir())
        self.store.sync()
        self.assertTrue(external.is_file())
        # Page with existing media: another external file must survive later syncs.
        self.store.create_generated(self.category['id'], self.page['id'], png('#AA3377'),
                                    {'mime_type': 'image/png', 'extension': 'png',
                                     'width': 480, 'height': 320})
        self.store.sync()
        page_dir = self.store.page_directory(self.category['id'], self.page['id'])
        extra = page_dir / '素材' / '人工放入.png'
        extra.write_bytes(png('#22AA55'))
        state = self.store.state
        state['categories'][0]['pages'][0]['text'] = [{'id': 't-sync-2', 'text': '再次保存', 'created': 2}]
        self.store.save(state)
        self.store.sync()
        self.assertEqual(extra.read_bytes(), png('#22AA55'))
        # Manifest ownership must not list the external file.
        manifest = __import__('json').loads((self.bound / '草稿箱文件' / DISK_MANIFEST).read_text(encoding='utf-8'))
        self.assertFalse(any(path.endswith('人工放入.png') or path.endswith('外部新图.png')
                             for path in manifest['files']))

    def test_absorb_imports_new_files_once_and_preserves_registered_and_manual_data(self):
        # One registered card first so its mirror file must be skipped.
        self.store.create_generated(self.category['id'], self.page['id'], png('#CC2222'),
                                    {'mime_type': 'image/png', 'extension': 'png',
                                     'width': 480, 'height': 320})
        self.store.sync()
        page_dir = self.store.page_directory(self.category['id'], self.page['id'])
        material = page_dir / '素材'
        registered = material / '01-AI 生图 1.png'
        self.assertTrue(registered.is_file())
        cover = material / 'cover.png'
        cover.write_bytes(png('#2244CC'))
        notes = material / 'notes.txt'
        notes.write_text('外部文字资料', encoding='utf-8')
        duplicate = material / 'copy.png'
        duplicate.write_bytes(png('#CC2222'))
        hidden = material / '.hidden.png'
        hidden.write_bytes(b'hidden')
        (material / 'sub').mkdir()
        (material / 'sub' / 'nested.png').write_bytes(png('#000000'))
        category_root = page_dir.parent
        manual_category_file = category_root / '人工便签.txt'
        manual_category_file.write_text('手动文件保留', encoding='utf-8')
        before_revision = self.store.revision

        result = self.store.absorb_page_media(self.category['id'], self.page['id'])
        self.assertEqual(self.store.revision, before_revision + 1)
        titles = [item['title'] for item in result['added']]
        self.assertEqual(titles, ['cover', 'notes'])
        self.assertEqual([item['kind'] for item in result['added']], ['image', 'document'])
        self.assertIn('01-AI 生图 1.png', result['skipped'])
        self.assertIn('copy.png', result['skipped'])
        self.assertTrue(registered.is_file())
        self.assertEqual(registered.read_bytes(), png('#CC2222'))
        # Original external files were absorbed into canonical mirror names.
        canonical_cover = material / '02-cover.png'
        canonical_notes = material / '03-notes.txt'
        self.assertTrue(canonical_cover.is_file())
        self.assertEqual(canonical_cover.read_bytes(), png('#2244CC'))
        self.assertTrue(canonical_notes.is_file())
        self.assertEqual(canonical_notes.read_text(encoding='utf-8'), '外部文字资料')
        self.assertFalse(cover.exists())
        self.assertFalse(notes.exists())
        # Skipped duplicate, hidden files, subdirs and unrelated manual files stay untouched.
        self.assertTrue(duplicate.is_file())
        self.assertTrue(hidden.is_file())
        self.assertTrue((material / 'sub' / 'nested.png').is_file())
        self.assertEqual(manual_category_file.read_text(encoding='utf-8'), '手动文件保留')
        media = self.store.state['categories'][0]['pages'][0]['media']
        self.assertEqual([card['title'] for card in media], ['AI 生图 1', 'cover', 'notes'])
        self.assertEqual(result['added'][0]['mirrored_path'], str(canonical_cover))
        # Second refresh finds nothing new and does not duplicate cards.
        again = self.store.absorb_page_media(self.category['id'], self.page['id'])
        self.assertEqual(again['added'], [])
        self.assertEqual(self.store.revision, before_revision + 1)
        self.assertEqual(len(self.store.state['categories'][0]['pages'][0]['media']), 3)
        # Text file and mirror remain consistent after another sync.
        self.store.sync()
        self.assertTrue((page_dir / '文字.txt').is_file())
        self.assertEqual((material / '02-cover.png').read_bytes(), png('#2244CC'))

    def test_no_new_files_returns_without_write_sync_or_hash(self):
        self.store.create_generated(self.category['id'], self.page['id'], png('#CC2222'),
                                    {'mime_type': 'image/png', 'extension': 'png',
                                     'width': 480, 'height': 320})
        self.store.sync()
        page_dir = self.store.page_directory(self.category['id'], self.page['id'])
        registered = page_dir / '素材' / '01-AI 生图 1.png'
        self.assertTrue(registered.is_file())
        before_revision = self.store.revision
        before_state = self.store.state
        with patch.object(self.store, '_ingest', side_effect=AssertionError('registered file was hashed')) as ingest, \
                patch.object(self.store, 'sync', side_effect=AssertionError('full sync was started')) as sync, \
                patch.object(storage, '_digest', side_effect=AssertionError('registered file was hashed')) as digest:
            result = self.store.absorb_page_media(self.category['id'], self.page['id'])
        self.assertEqual(result['added'], [])
        self.assertEqual(result['synced_revision'], self.store.revision)
        self.assertEqual(self.store.revision, before_revision)
        self.assertEqual(self.store.state, before_state)
        self.assertEqual(ingest.call_count, 0)
        self.assertEqual(sync.call_count, 0)
        self.assertEqual(digest.call_count, 0)

    def test_duplicate_external_file_uses_size_mtime_metadata_cache(self):
        self.store.create_generated(self.category['id'], self.page['id'], png('#CC2222'),
                                    {'mime_type': 'image/png', 'extension': 'png',
                                     'width': 480, 'height': 320})
        self.store.sync()
        material = self.store.page_directory(self.category['id'], self.page['id']) / '素材'
        duplicate = material / 'copy.png'
        duplicate.write_bytes(png('#CC2222'))
        first = self.store.absorb_page_media(self.category['id'], self.page['id'])
        self.assertEqual(first['added'], [])
        self.assertIn('copy.png', first['skipped'])
        with patch.object(self.store, '_ingest', side_effect=AssertionError('duplicate file was rehashed')) as ingest:
            second = self.store.absorb_page_media(self.category['id'], self.page['id'])
        self.assertEqual(second['added'], [])
        self.assertIn('copy.png', second['skipped'])
        self.assertEqual(ingest.call_count, 0)
        self.assertTrue(duplicate.is_file())

    def test_refresh_scans_only_current_page(self):
        other_page = self.category['pages'][1]
        material = self.store.page_directory(self.category['id'], other_page['id']) / '素材'
        material.mkdir()
        other = material / 'other-page.png'
        other.write_bytes(png('#33AA44'))
        current = self.store.page_directory(self.category['id'], self.page['id']) / '素材'
        current.mkdir()
        before_revision = self.store.revision
        result = self.store.absorb_page_media(self.category['id'], self.page['id'])
        self.assertEqual(result['added'], [])
        self.assertEqual(self.store.revision, before_revision)
        self.assertTrue(other.is_file())

    def test_absorb_uses_incremental_sync_and_copies_only_new_file(self):
        self.store.create_generated(self.category['id'], self.page['id'], png('#CC2222'),
                                    {'mime_type': 'image/png', 'extension': 'png',
                                     'width': 480, 'height': 320})
        self.store.sync()
        material = self.store.page_directory(self.category['id'], self.page['id']) / '素材'
        external = material / 'cover.png'
        external.write_bytes(png('#2244CC'))
        with patch.object(self.store, '_copy_asset', wraps=self.store._copy_asset) as copy, \
                patch.object(self.store, 'sync', side_effect=AssertionError('full sync was used')):
            result = self.store.absorb_page_media(self.category['id'], self.page['id'])
        self.assertEqual([item['title'] for item in result['added']], ['cover'])
        self.assertTrue(result['incremental'])
        self.assertEqual(copy.call_count, 1)
        self.assertEqual(self.store.revision, result['revision'])
        self.assertEqual((material / '02-cover.png').read_bytes(), png('#2244CC'))

    def test_external_target_name_conflict_aborts_without_overwriting(self):
        page_dir = self.store.page_directory(self.category['id'], self.page['id'])
        material = page_dir / '素材'
        material.mkdir()
        source = material / 'cover.png'
        source.write_bytes(png('#1188AA'))
        blocker = material / '01-cover.png'
        blocker.mkdir()
        (blocker / 'keep.txt').write_bytes(b'manual-blocker')
        before = self.store.state
        before_revision = self.store.revision
        with self.assertRaises(StorageError) as raised:
            self.store.absorb_page_media(self.category['id'], self.page['id'])
        self.assertIn('已被占用', str(raised.exception))
        self.assertEqual(self.store.revision, before_revision)
        self.assertEqual(self.store.state, before)
        self.assertEqual(source.read_bytes(), png('#1188AA'))
        self.assertEqual((blocker / 'keep.txt').read_bytes(), b'manual-blocker')

    def test_absorb_without_binding_reports_clear_error(self):
        temp = tempfile.TemporaryDirectory(prefix='refresh-unbound-')
        self.addCleanup(temp.cleanup)
        unbound = Storage(Path(temp.name) / 'data')
        self.addCleanup(unbound.close)
        page = unbound.state['categories'][0]
        with self.assertRaises(StorageError) as raised:
            unbound.absorb_page_media(page['id'], page['pages'][0]['id'])
        self.assertIn('请先设置保存目录', str(raised.exception))


class RefreshButtonTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='refresh-ui-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = Storage(self.root / 'data')
        self.bound = self.root / 'bound'
        self.bound.mkdir()
        self.store.bind(self.bound)
        self.store.sync()
        self.window = NativeWindow(self.store, test_mode=True)
        self.window.resize(1280, 900)
        self.window.show()
        settle()

    def tearDown(self):
        self.window.close()
        settle(lambda: self.window._job is None and not self.window._refreshing
               and not self.window.isVisible())
        self.store.close()

    def test_refresh_button_ingests_external_file_and_updates_grid(self):
        self.assertTrue(self.window.refresh_button.isVisible())
        self.assertEqual(self.window.refresh_button.text(), '刷新')
        category = self.window.current_category()
        page = self.window.current_page()
        page_dir = self.store.page_directory(category['id'], page['id'])
        material = page_dir / '素材'
        material.mkdir()
        external = material / 'dropped.png'
        external.write_bytes(png('#5599DD'))
        QtTest.QTest.mouseClick(self.window.refresh_button, QtCore.Qt.MouseButton.LeftButton)
        settle(lambda: not self.window._refreshing and len(self.window.media_cards) == 1)
        self.assertEqual(len(self.window.current_page()['media']), 1)
        card = self.window.current_page()['media'][0]
        self.assertEqual(card['title'], 'dropped')
        self.assertEqual(card['kind'], 'image')
        self.assertTrue((material / '01-dropped.png').is_file())
        self.assertFalse(external.exists())
        self.assertIn('已导入 1', self.window.toast.text())
        # A second click does nothing and keeps one card.
        QtTest.QTest.mouseClick(self.window.refresh_button, QtCore.Qt.MouseButton.LeftButton)
        settle(lambda: not self.window._refreshing)
        self.assertEqual(len(self.window.current_page()['media']), 1)
        self.assertEqual(len(self.window.media_cards), 1)

    def test_refresh_without_external_files_reports_no_new_assets(self):
        renders = []
        original_render = self.window.render_cards
        def counted_render():
            renders.append(1)
            original_render()
        self.window.render_cards = counted_render
        with patch.object(self.store, 'sync', side_effect=AssertionError('full sync was started')) as sync:
            QtTest.QTest.mouseClick(self.window.refresh_button, QtCore.Qt.MouseButton.LeftButton)
            settle(lambda: not self.window._refreshing)
        self.assertEqual(sync.call_count, 0)
        self.assertEqual(renders, [])
        self.assertEqual(len(self.window.current_page()['media']), 0)
        self.assertEqual(self.window.toast.text(), '没有发现新素材，已是最新。')
        self.assertEqual(self.window._synced_revision, self.store.revision)

    def test_refresh_runs_in_background_disables_button_and_ignores_reentry(self):
        category = self.window.current_category()
        page = self.window.current_page()
        material = self.store.page_directory(category['id'], page['id']) / '素材'
        material.mkdir()
        external = material / 'dropped.png'
        external.write_bytes(png('#5599DD'))
        started, release = threading.Event(), threading.Event()
        original = self.store.absorb_page_media
        def delayed(category_id, page_id):
            started.set()
            if not release.wait(10):
                raise TimeoutError('test refresh timeout')
            return original(category_id, page_id)
        with patch.object(self.store, 'absorb_page_media', side_effect=delayed) as absorb:
            QtTest.QTest.mouseClick(self.window.refresh_button, QtCore.Qt.MouseButton.LeftButton)
            settle(lambda: started.is_set())
            try:
                self.assertTrue(self.window._refreshing)
                self.assertFalse(self.window.refresh_button.isEnabled())
                self.assertEqual(self.window.refresh_button.toolTip(), '正在刷新当前页素材…')
                self.window.refresh_media()
                for _ in range(5):
                    APP.processEvents()
                self.assertEqual(absorb.call_count, 1)
            finally:
                release.set()
        settle(lambda: not self.window._refreshing)
        settle(lambda: len(self.window.media_cards) == 1)
        self.assertEqual(absorb.call_count, 1)
        self.assertTrue(self.window.refresh_button.isEnabled())
        self.assertEqual(self.window.refresh_button.toolTip(), '刷新当前页素材')
        self.assertEqual(self.window.current_page()['media'][0]['title'], 'dropped')
        self.assertTrue((material / '01-dropped.png').is_file())
        self.assertFalse(external.exists())
        self.assertIn('已导入 1', self.window.toast.text())


if __name__ == '__main__':
    unittest.main()
