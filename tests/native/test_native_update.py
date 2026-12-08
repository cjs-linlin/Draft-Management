"""Program-only updates, using a synthetic current installation and data."""
from argparse import Namespace
import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(PROJECT/'src/native'))
from storage import Storage

spec=importlib.util.spec_from_file_location('ai_native_updater',PROJECT/'build/install-native.py')
updater=importlib.util.module_from_spec(spec);spec.loader.exec_module(updater)


@unittest.skipUnless(os.name=='nt','Windows native application')
class NativeUpdate(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='native-update-test-')
        self.root=Path(self.temp.name)
        self.source=self.root/'source';self.destination=self.root/'installed'
        for path in (self.source,self.destination):
            shutil.copytree(PROJECT/'src/native',path,ignore=shutil.ignore_patterns('__pycache__'))
        self.data=self.root/'data'
        store=Storage(self.data)
        state=store.state;state['categories'][0]['name']='迁移之后新增的草稿'
        store.save(state);store.close()
        (self.data/'app-settings.json').write_bytes(b'{"protected_api_key":"synthetic-encrypted-value"}')
        self.args=Namespace(source_dir=self.source,install_dir=self.destination,data_dir=self.data,
            pythonw=Path(sys.executable).with_name('pythonw.exe'),backup_dir=self.root/'backup',
            update=True,migration_report=None,no_launch=True)
        self.before=updater.data_fingerprints(self.data)
        self.old_program=(self.destination/'ui.py').read_bytes()

    def tearDown(self):self.temp.cleanup()

    def test_real_isolated_startup_update_preserves_every_data_byte(self):
        (self.source/'ui.py').write_bytes((self.source/'ui.py').read_bytes()+b'\n# synthetic update version\n')
        result=updater.install(self.args)
        self.assertEqual(result['status'],'updated')
        self.assertEqual(updater.data_fingerprints(self.data),self.before)
        self.assertEqual((self.destination/'ui.py').read_bytes(),(self.source/'ui.py').read_bytes())
        self.assertEqual((self.args.backup_dir/'previous-native/ui.py').read_bytes(),self.old_program)
        self.assertTrue((self.args.backup_dir/'runtime-check.json').is_file())

    def test_swap_failure_recovers_program_without_restoring_old_data(self):
        with self.assertRaisesRegex(RuntimeError,'更新失败'):
            updater.update_native(self.args,after_switch=lambda _:(_ for _ in ()).throw(OSError('simulated swap verification failure')))
        self.assertEqual((self.destination/'ui.py').read_bytes(),self.old_program)
        self.assertEqual(updater.data_fingerprints(self.data),self.before)

    def test_lock_held_rejects_update(self):
        from PySide6.QtCore import QLockFile
        lock=QLockFile(str(self.data/'instance.lock'));lock.setStaleLockTime(0)
        self.assertTrue(lock.tryLock(0))
        try:
            with self.assertRaisesRegex(RuntimeError,'正在使用|仍在运行'):
                updater.install(self.args)
        finally:lock.unlock()
        self.assertEqual(updater.data_fingerprints(self.data),self.before)
        self.assertFalse(self.args.backup_dir.exists())

    def test_incomplete_source_never_switches(self):
        (self.source/'ai_widgets.py').unlink()
        with self.assertRaisesRegex(RuntimeError,'不完整'):
            updater.install(self.args)
        self.assertEqual((self.destination/'ui.py').read_bytes(),self.old_program)
        self.assertEqual(updater.data_fingerprints(self.data),self.before)

    def test_copy_hash_mismatch_stops_before_switch(self):
        original=updater.shutil.copy2
        def corrupt(source,destination):
            result=original(source,destination)
            if Path(source).name=='ui.py':
                Path(destination).write_bytes(b'bad-copy')
            return result
        with patch.object(updater.shutil,'copy2',side_effect=corrupt):
            with self.assertRaisesRegex(RuntimeError,'更新失败'):
                updater.install(self.args)
        self.assertEqual((self.destination/'ui.py').read_bytes(),self.old_program)
        self.assertEqual(updater.data_fingerprints(self.data),self.before)


if __name__=='__main__':unittest.main()
