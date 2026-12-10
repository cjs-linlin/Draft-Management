"""Physical baseline consumption and real Qt settings/keyboard regression."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import test_ai_integration as fixture
from ui_baseline import load_tokens
from ui_controls import CheckBox, RadioButton

PROJECT = Path(__file__).resolve().parents[2]
SOURCE = PROJECT / 'src/native'
EVIDENCE = PROJECT / 'output/ui-kit-adoption'


class KitFiles(unittest.TestCase):
    def test_runtime_reads_shipped_tokens_and_rejects_drift(self):
        with tempfile.TemporaryDirectory(prefix='draftbox-kit-') as directory:
            root = Path(directory)
            shutil.copytree(SOURCE / 'ui-kit', root / 'ui-kit')
            for name in ('ui_baseline.py', 'theme.py', 'theme-spec.json', 'theme-override.css', 'ui-kit.css'):
                shutil.copy2(SOURCE/name, root/name)
            tokens = root/'ui-kit/tokens.css'
            tokens.write_text(tokens.read_text(encoding='utf-8').replace('--bg-island:#FFFFFF', '--bg-island:#FDFDFD'), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '摘要不一致'):
                load_tokens(root)
            spec = json.loads((root/'theme-spec.json').read_text(encoding='utf-8'))
            next(item for item in spec['files'] if item['path']=='ui-kit/tokens.css')['sha256'] = hashlib.sha256(tokens.read_bytes()).hexdigest()
            (root/'theme-spec.json').write_text(json.dumps(spec), encoding='utf-8')
            self.assertEqual(load_tokens(root)['--bg-island'], '#FDFDFD')
            # Actual adapter import in an isolated process must consume that value.
            code = "import theme; assert 'background:#FDFDFD' in theme.STYLE; print(theme.TOKENS['db-surface'])"
            result = subprocess.run([sys.executable,'-X','utf8','-c',code],cwd=root,capture_output=True,text=True,check=True)
            self.assertIn('#FDFDFD', result.stdout)

    def test_packager_requires_and_includes_every_baseline_dependency(self):
        spec = importlib.util.spec_from_file_location('kit_installer', PROJECT/'build/install-native.py')
        installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installer)
        files = {file.relative_to(SOURCE).as_posix() for file in installer.validate_source(SOURCE)}
        self.assertTrue(installer.UI_KIT_FILES <= files)
        with tempfile.TemporaryDirectory(prefix='draftbox-kit-incomplete-') as directory:
            root = Path(directory)/'native'
            shutil.copytree(SOURCE, root, ignore=shutil.ignore_patterns('__pycache__'))
            (root/'ui-kit/components.css').unlink()
            with self.assertRaisesRegex(RuntimeError, '缺少 ui-kit/components.css'):
                installer.validate_source(root)


class KitSettings(unittest.TestCase):
    setUp = fixture.AIIntegration.setUp
    tearDown = fixture.AIIntegration.tearDown

    def test_tabs_preserve_control_geometry_and_are_scroll_reachable(self):
        EVIDENCE.mkdir(parents=True,exist_ok=True)
        fixture.QtGui.QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyhbd.ttc')
        metrics=[]
        for width,height in ((1440,900),(540,460)):
            self.window.resize(width,height);fixture.settle()
            dialog=self.window.show_settings();fixture.settle()
            for name,controls in {
                'storage':(dialog.root_path,dialog.export_path,dialog.absolute_paths,dialog.grouped),
                'ai':(dialog.api_key,dialog.endpoint,dialog.model,dialog.refinement_model,dialog.ratio,dialog.beautify_save),
                'styles':(dialog.style_name,dialog.style_editor,dialog.style_list,dialog.add_style_button),
                'general':(dialog.always_on_top,dialog.naming,dialog.cleanup_button),
            }.items():
                dialog.navigation[name].click();fixture.settle()
                nav=dialog.navigation[name]
                self.assertFalse(nav.icon().isNull())
                self.assertEqual(nav.iconSize(),fixture.QtCore.QSize(16,16))
                self.assertEqual(nav.height(),40)
                for control in controls:
                    dialog._ensure_visible(control);fixture.settle()
                    viewport=dialog.content_scroll.viewport()
                    rect=fixture.QtCore.QRect(control.mapTo(viewport,fixture.QtCore.QPoint()),control.size())
                    self.assertTrue(viewport.rect().intersects(rect),(name,rect,viewport.rect()))
                    if control.height() <= viewport.height():
                        self.assertTrue(viewport.rect().contains(rect),(name,rect,viewport.rect()))
                    if isinstance(control,(fixture.QtWidgets.QLineEdit,fixture.QtWidgets.QComboBox,CheckBox)):
                        self.assertEqual(control.height(),36,(name,type(control).__name__,control.height()))
                    metrics.append({'window':[width,height],'tab':name,'class':type(control).__name__,'name':control.objectName(),'size':[control.width(),control.height()]})
                for button in (dialog.save_button,dialog.cancel_button,dialog.back_button):
                    rect=fixture.QtCore.QRect(button.mapTo(dialog,fixture.QtCore.QPoint()),button.size())
                    self.assertTrue(dialog.rect().contains(rect))
                dialog.content_scroll.verticalScrollBar().setValue(0);fixture.settle()
                self.assertTrue(self.window.grab().save(str(EVIDENCE/f'{name}-{width}.png')))
            dialog.reject();fixture.settle()
        (EVIDENCE/'metrics.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2),encoding='utf-8')

    def test_custom_checks_segment_keys_and_cancel_do_not_commit(self):
        from theme import STYLE
        dialog=self.window.show_settings('general');fixture.settle()
        self.assertTrue(all(isinstance(control,CheckBox) for control in dialog.findChildren(fixture.QtWidgets.QCheckBox)))
        original=self.window.settings_store.snapshot()
        dialog.always_on_top.setFocus()
        fixture.QtTest.QTest.keyClick(dialog.always_on_top,fixture.QtCore.Qt.Key.Key_Space)
        self.assertNotEqual(dialog.always_on_top.isChecked(),original['always_on_top'])
        dialog.navigation['ai'].click();fixture.settle()
        first=dialog.beautify_save.buttons[0]
        first.setFocus();fixture.QtTest.QTest.keyClick(first,fixture.QtCore.Qt.Key.Key_Right)
        self.assertEqual(dialog.beautify_save.currentData(),'overwrite')
        dialog.reject();fixture.settle()
        self.assertEqual(self.window.settings_store.snapshot(),original)
        panel=fixture.QtWidgets.QWidget();panel.setStyleSheet(STYLE)
        layout=fixture.QtWidgets.QVBoxLayout(panel)
        a,b=RadioButton('全部项目'),RadioButton('当前项目')
        for control in (a,b):layout.addWidget(control)
        panel.show();a.setChecked(True);b.click()
        self.assertTrue(b.isChecked());self.assertFalse(a.isChecked())
        panel.close()


if __name__=='__main__':
    unittest.main()
