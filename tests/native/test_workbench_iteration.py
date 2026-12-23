"""Approved workbench interaction contracts using fresh synthetic storage."""
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src/native'))
from PySide6 import QtCore, QtGui, QtWidgets, QtTest
from storage import Storage
from ui import NativeWindow
from test_ai_integration import APP, settle, png

EVIDENCE = Path(__file__).parent / 'ui-iteration-evidence' / 'workbench'


class WorkbenchIteration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='draftbox-ui-iteration-')
        self.root = Path(self.temp.name)
        self.store = Storage(self.root / 'data')
        self.window = NativeWindow(self.store, test_mode=True)
        self.window.resize(1440, 900)
        self.window.show()
        settle()
        EVIDENCE.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        for dialog in list(reversed(self.window._dialogs)):
            dialog.reject()
        self.window.close()
        settle(lambda: self.window._job is None and not self.window.isVisible())
        self.store.close()
        self.temp.cleanup()

    def seed_text(self, count):
        self.window.current_page()['text'] = [
            {'id': f'note-{i}', 'text': f'第{i + 1}条文字\n' + '完整正文，保留长文与空行。' * 25, 'created': i + 1}
            for i in range(count)
        ]
        self.window._text_expanded.clear()
        self.window.render_cards()
        settle()

    def test_empty_and_folded_expanded_all_notes_retained(self):
        self.assertEqual(self.window.current_page()['text'], [])
        self.assertEqual(self.window.text_cards[-1].editor.toPlainText(), '')
        self.assertEqual(self.window.text_cards[-1].editor.placeholderText(), '输入或粘贴文字…')
        self.window.grab().save(str(EVIDENCE / 'empty-1440.png'))
        self.seed_text(11)
        before = deepcopy(self.window.current_page()['text'])
        self.assertEqual(self.window.text_columns, 5)
        self.assertEqual(sum(card.isVisible() for card in self.window.text_cards), 10)
        self.assertTrue(self.window.text_cards[-1].isVisible())
        self.assertFalse(self.window.text_cards[9].isVisible())
        self.window.grab().save(str(EVIDENCE / 'folded-1440.png'))
        QtTest.QTest.mouseClick(self.window.text_toggle, QtCore.Qt.MouseButton.LeftButton)
        settle()
        self.assertTrue(all(card.isVisible() for card in self.window.text_cards))
        self.assertEqual(self.window.current_page()['text'], before)
        self.window.grab().save(str(EVIDENCE / 'expanded-1440.png'))
        self.window.save_now()
        self.assertEqual(self.store.state['categories'][0]['pages'][0]['text'], before)

    def test_folded_new_note_auto_expands_and_keeps_input_undo(self):
        for count in (10, 11, 20):
            self.seed_text(count)
            editor = self.window.text_cards[-1].editor
            editor.setFocus()
            settle()
            event = QtGui.QInputMethodEvent()
            event.setCommitString('连续中文输入')
            APP.sendEvent(editor, event)
            settle()
            card = next(c for c in self.window.text_cards if c.editor is editor)
            self.assertTrue(card.isVisible())
            self.assertIs(APP.focusWidget(), editor)
            self.assertEqual(len(self.window.current_page()['text']), count + 1)
            self.assertTrue(self.window._text_expanded[self.window.current_page()['id']])
            editor.insertPlainText('继续')
            editor.undo()
            editor.redo()
            self.assertEqual(editor.toPlainText(), '连续中文输入继续')
            self.assertEqual(self.window.current_page()['text'][-1]['text'], '连续中文输入继续')
            self.assertEqual(len(self.window.current_page()['text']), count + 1)
            self.assertIsNone(self.window.text_cards[-1].model)

    def test_modal_cancel_escape_backdrop_and_save_are_transactional(self):
        self.seed_text(20)
        self.window.toggle_text()
        settle()
        self.window.scroll.verticalScrollBar().setValue(120)
        old_position = self.window.scroll.verticalScrollBar().value()
        model = self.window.current_page()['text'][0]
        before = deepcopy(model)
        for mode in ('cancel', 'escape', 'backdrop'):
            dialog = self.window.preview_text(self.window.current_page(), model)
            settle()
            dialog.text_editor.setPlainText('不保存的草稿')
            self.assertEqual(model, before)
            if mode == 'escape':
                QtTest.QTest.keyClick(dialog, QtCore.Qt.Key.Key_Escape)
            elif mode == 'backdrop':
                QtTest.QTest.mouseClick(dialog, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(4, 4))
            else:
                dialog.reject()
            settle()
            self.assertEqual(model, before)
            self.assertEqual(self.window.scroll.verticalScrollBar().value(), old_position)
        dialog = self.window.preview_text(self.window.current_page(), model)
        settle()
        whole = '保存后的长文🙂\n\n' + '完整保留，常态只展示四行。' * 100
        dialog.text_editor.setPlainText(whole)
        QtTest.QTest.mouseClick(dialog.save_button, QtCore.Qt.MouseButton.LeftButton)
        settle()
        self.assertEqual(model['id'], before['id'])
        self.assertEqual(model['text'], whole)
        self.assertEqual(self.store.state['categories'][0]['pages'][0]['text'][0]['text'], whole)
        self.assertEqual(self.window.text_cards[0].editor.toPlainText(), whole)
        dialog = self.window.preview_text(self.window.current_page(), model)
        settle()
        self.assertEqual(dialog.text_editor.toPlainText(), whole)
        self.window.grab().save(str(EVIDENCE / 'text-editor-background.png'))
        dialog.grab().save(str(EVIDENCE / 'text-editor-1440.png'))
        dialog.reject()

    def test_many_assets_one_content_scroll_and_fixed_title_bar(self):
        self.seed_text(8)
        for index in range(30):
            self.window.add_blob(png('#D4D8DD'), f'素材-{index}.png', 'image/png')
        settle()
        originals = [m['id'] for m in self.window.current_page()['media']]
        self.assertFalse(hasattr(self.window, 'toolbar'))
        for width, height in ((1440, 900), (1280, 820), (1920, 1080), (700, 540), (540, 460)):
            self.window.resize(width, height)
            settle()
            self.window.reflow()
            for _ in range(5):
                APP.processEvents()
            self.assertEqual(len(self.window.media_cards), 30)
            self.assertFalse(self.window.canvas.findChildren(QtWidgets.QScrollArea))
            if width == 1440:
                self.assertEqual((self.window.text_columns, self.window.media_columns), (5, 5))
                self.assertEqual(self.window.text_cards[0].width(), self.window.media_cards[0].width())
                self.assertEqual(self.window.text_cards[0].height(), self.window.media_cards[0].height())
            title_geometry = self.window.title_bar.geometry()
            self.window.scroll.verticalScrollBar().setValue(self.window.scroll.verticalScrollBar().maximum())
            for _ in range(5):
                APP.processEvents()
            self.assertEqual(self.window.title_bar.geometry(), title_geometry)
            self.assertEqual(self.window.title_bar.geometry().top(), 0)
            self.assertLessEqual(self.window.media_paste.mapTo(self.window.scroll.viewport(), QtCore.QPoint(0, self.window.media_paste.height())).y(), self.window.scroll.viewport().height())
            for card in self.window.text_cards + self.window.media_cards + [self.window.media_paste]:
                if not card.isHidden():
                    right = card.mapTo(self.window.canvas, QtCore.QPoint(card.width(), 0)).x()
                    self.assertLessEqual(right, self.window.canvas.width())
            self.assertEqual([m['id'] for m in self.window.current_page()['media']], originals)
            self.window.scroll.verticalScrollBar().setValue(0)
            self.window.grab().save(str(EVIDENCE / f'populated-{width}.png'))

    def test_page_navigation_retains_input_widget_cursor_and_undo(self):
        editor = self.window.text_cards[-1].editor
        editor.setFocus()
        editor.insertPlainText('保留正在整理的文字')
        settle()
        card_id = editor.card.model['id']
        cursor_position = editor.textCursor().position()
        self.assertTrue(editor.document().isUndoAvailable())
        first = self.window.current_page()['id']
        other = self.window.current_category()['pages'][1]['id']
        self.window.select_page(other)
        settle()
        self.window.select_page(first)
        settle()
        returned = next(c.editor for c in self.window.text_cards if c.model and c.model['id'] == card_id)
        self.assertIs(returned, editor)
        self.assertEqual(returned.textCursor().position(), cursor_position)
        self.assertTrue(returned.document().isUndoAvailable())
        self.assertEqual(returned.toPlainText(), '保留正在整理的文字')

    def test_navigation_failed_active_selection_keeps_current_view(self):
        before = deepcopy(self.window.state)
        editor = self.window.text_cards[-1].editor
        next_page = self.window.current_category()['pages'][1]['id']
        with patch.object(self.window, 'save_now', side_effect=[False]):
            self.window.select_page(next_page)
        self.assertEqual(self.window.state, before)
        self.assertIs(self.window.text_cards[-1].editor, editor)
        next_category = self.window.state['categories'][1]['id']
        with patch.object(self.window, 'save_now', side_effect=[True, False]):
            self.window.select_category(next_category)
        self.assertEqual(self.window.state, before)
        self.assertIs(self.window.text_cards[-1].editor, editor)

    def test_settings_buttons_do_not_paste_or_drop_into_background(self):
        before = deepcopy(self.window.state)
        settings = self.window.show_settings('ai')
        settle()
        APP.clipboard().setText('synthetic-sensitive-setting-value')
        settings.back_button.setFocus()
        QtTest.QTest.keyClick(settings.back_button, QtCore.Qt.Key.Key_V, QtCore.Qt.KeyboardModifier.ControlModifier)
        mime = QtCore.QMimeData()
        image = QtGui.QImage(32, 32, QtGui.QImage.Format.Format_RGB32)
        image.fill(QtGui.QColor('#D4D8DD'))
        mime.setImageData(image)
        enter = QtGui.QDragEnterEvent(QtCore.QPoint(20, 20), QtCore.Qt.DropAction.CopyAction, mime,
                                     QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier)
        APP.sendEvent(self.window, enter)
        drop = QtGui.QDropEvent(QtCore.QPointF(20, 20), QtCore.Qt.DropAction.CopyAction, mime,
                               QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier)
        APP.sendEvent(self.window, drop)
        settle()
        self.window.save_now()
        self.assertEqual(self.window.state, before)
        self.assertEqual(self.store.state, before)
        self.assertFalse(enter.isAccepted())
        self.assertFalse(drop.isAccepted())
        settings.reject()

    def test_toolbar_text_paste_focuses_new_note_then_returns_to_summary(self):
        editor = self.window.text_cards[-1].editor
        text = '\n'.join(f'第{i}行完整文字' for i in range(16))
        APP.clipboard().setText(text)
        self.window.copy_button.setFocus()
        QtTest.QTest.keyClick(self.window.copy_button, QtCore.Qt.Key.Key_V, QtCore.Qt.KeyboardModifier.ControlModifier)
        settle()
        self.assertIs(APP.focusWidget(), editor)
        self.assertEqual(editor.toPlainText(), text)
        self.window.copy_button.setFocus()
        settle()
        self.assertTrue(editor.isReadOnly())
        QtTest.QTest.keyClicks(editor, 'should-not-edit')
        self.assertEqual(editor.toPlainText(), text)
        self.assertEqual(self.window.current_page()['text'][0]['text'], text)


if __name__ == '__main__':
    unittest.main()
