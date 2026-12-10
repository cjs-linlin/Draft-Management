"""New preview initialization never resets existing preview work."""
from copy import deepcopy
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / 'src/native'))
from storage import Storage


class PreviewLauncher(unittest.TestCase):
    def test_seed_and_reopen_keep_subsequent_edits_and_assets(self):
        prepare = runpy.run_path(str(PROJECT / 'build/run-ui-preview.pyw'))['prepare_preview']
        with tempfile.TemporaryDirectory(prefix='draftbox-ui-preview-test-') as folder:
            data = Path(folder) / 'data'
            prepare(data)
            store = Storage(data)
            try:
                state = deepcopy(store.state)
                page = state['categories'][0]['pages'][0]
                self.assertEqual((len(page['text']), len(page['media'])), (8, 9))
                page['text'][0]['text'] = '预览用户后续修改'
                store.save(state)
                before = deepcopy(store.state)
                assets = {m['id']: store.asset_path(m['id']).read_bytes() for m in page['media']}
            finally:
                store.close()
            prepare(data)
            store = Storage(data)
            try:
                self.assertEqual(store.state, before)
                self.assertFalse((data / 'app-settings.json').exists())
                for key, raw in assets.items():
                    self.assertEqual(store.asset_path(key).read_bytes(), raw)
            finally:
                store.close()


if __name__ == '__main__':
    unittest.main()
