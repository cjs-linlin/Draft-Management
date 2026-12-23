"""Offscreen pure-Mock checks for unified workbench cards and visual layering."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / 'src' / 'native'))
from PySide6 import QtCore, QtGui, QtWidgets, QtTest

from test_ai_integration import APP, settle
from storage import Storage
import theme
from theme import STYLE
from ui import NativeWindow
from ui_baseline import token


def white_png(width=220, height=160, color='#FFFFFF'):
    image = QtGui.QImage(width, height, QtGui.QImage.Format.Format_RGB32)
    image.fill(QtGui.QColor(color))
    raw = QtCore.QByteArray()
    stream = QtCore.QBuffer(raw)
    stream.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(stream, 'PNG')
    return bytes(raw)


def color_of(image, widget, window, x, y):
    point = widget.mapTo(window, QtCore.QPoint(int(x), int(y)))
    return image.pixelColor(point.x(), point.y())


def near_color(color, target, tolerance=12):
    return (abs(color.red() - target.red()) <= tolerance
            and abs(color.green() - target.green()) <= tolerance
            and abs(color.blue() - target.blue()) <= tolerance)


class WorkbenchCardsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='workbench-cards-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = Storage(self.root / 'data')
        self.window = NativeWindow(self.store, test_mode=True)
        self.window.resize(1280, 900)
        self.window.show()
        settle()
        QtTest.QTest.mouseMove(self.window, QtCore.QPoint(2, 2))
        APP.processEvents()

    def tearDown(self):
        for dialog in list(self.window._dialogs):
            dialog.reject()
        self.window.close()
        settle(lambda: self.window._job is None and not self.window.isVisible())
        self.store.close()

    def test_unified_grid_columns_card_sizes_and_column_alignment(self):
        page = self.window.current_page()
        page['text'] = [
            {'id': 'note-1', 'text': '第一条正文预览\n第二行内容', 'created': 1},
            {'id': 'note-2', 'text': '第二条正文预览', 'created': 2},
        ]
        self.window.render_cards()
        self.window.add_blob(white_png(), 'white.png', 'image/png')
        self.window.add_blob(white_png(120, 200, '#E5E7EB'), 'tall.png', 'image/png')
        settle()
        cases = ((1440, 900, 5), (1280, 820, 5), (1000, 720, 4), (700, 740, 2), (540, 740, 1))
        for width, height, expected_columns in cases:
            self.window.resize(width, height)
            settle()
            self.window.reflow()
            for _ in range(5):
                APP.processEvents()
            self.assertEqual((self.window.text_columns, self.window.media_columns,
                              self.window.grid_columns),
                             (expected_columns, expected_columns, expected_columns), width)
            visible_text = [card for card in self.window.text_cards if not card.isHidden()]
            media = self.window.media_cards + [self.window.media_paste]
            self.assertTrue(visible_text)
            card_width = media[0].width()
            card_height = round(card_width * 0.62) + 34
            for card in visible_text + media:
                self.assertEqual(card.width(), card_width, (width, card.objectName()))
                self.assertEqual(card.height(), card_height, (width, card.objectName()))
            for index in range(min(expected_columns, len(visible_text), len(media))):
                text_x = visible_text[index].mapTo(self.window, QtCore.QPoint()).x()
                media_x = media[index].mapTo(self.window, QtCore.QPoint()).x()
                self.assertEqual(text_x, media_x, (width, index))
                start_x = self.window.text_section.mapTo(self.window, QtCore.QPoint()).x()
                self.assertEqual(text_x, start_x + index * (card_width + 16), (width, index))

    def test_text_card_keeps_multiline_preview_and_expand_action(self):
        text = '多行文字预览第一段，内容会自动换行到卡片宽度。\n第二段保持空行与正文比例。'
        self.window.current_page()['text'] = [{'id': 'note-1', 'text': text, 'created': 1}]
        self.window.render_cards()
        settle()
        card = self.window.text_cards[0]
        self.assertTrue(card.editor.isReadOnly())
        self.assertEqual(card.editor.lineWrapMode(), QtWidgets.QTextEdit.LineWrapMode.WidgetWidth)
        self.assertEqual(card.editor.toPlainText(), text)
        self.assertEqual(card.layout().contentsMargins().left(), 12)
        self.assertEqual(card.layout().contentsMargins().top(), 12)
        self.assertEqual(card.layout().contentsMargins().right(), 12)
        self.assertEqual(card.layout().contentsMargins().bottom(), 10)
        self.assertIsNotNone(card.action)
        self.assertEqual(card.action.accessibleName(), '展开文字卡片')
        self.assertTrue(card.action.isVisible())
        action_rect = QtCore.QRect(card.action.mapTo(card, QtCore.QPoint()), card.action.size())
        self.assertTrue(card.rect().contains(action_rect), action_rect)
        self.assertEqual(self.window.text_cards[-1].editor.placeholderText(), '输入或粘贴文字…')
        card.action.click()
        settle(lambda: bool(self.window._dialogs))
        dialog = self.window._dialogs[-1]
        self.assertEqual(dialog.text_editor.toPlainText(), text)
        dialog.reject()
        settle()

    def test_surface_layers_borders_preview_divider_and_placeholders(self):
        image = self.window.grab().toImage()
        workspace = self.window.findChild(QtWidgets.QFrame, 'workspace')
        self.assertEqual(color_of(image, workspace, self.window,
                                 workspace.width() - 10, workspace.height() - 10).name(), '#f3f4f6')
        empty = self.window.text_cards[-1]
        paste = self.window.media_paste
        self.assertEqual(empty.objectName(), 'textEmpty')
        self.assertEqual(color_of(image, empty, self.window,
                                 empty.width() // 2, empty.height() // 2).name(), '#f8fafc')
        self.assertEqual(color_of(image, paste, self.window,
                                 8, paste.height() // 2).name(), '#f8fafc')
        dashed = QtGui.QColor(token('placeholder-border'))
        self.assertTrue(any(near_color(image.pixelColor(empty.mapTo(self.window, QtCore.QPoint(x, 0)).x(),
                                                        empty.mapTo(self.window, QtCore.QPoint(x, 0)).y()),
                                       dashed)
                            for x in range(20, empty.width() - 20)))
        self.assertTrue(any(near_color(color_of(image, paste, self.window, x, y), dashed)
                            for y in range(0, 3) for x in range(20, paste.width() - 20)))
        # Content text card: white surface, 1px solid border.
        self.window.current_page()['text'] = [{'id': 'note-1', 'text': '正文', 'created': 1}]
        self.window.render_cards()
        settle()
        image = self.window.grab().toImage()
        text_card = self.window.text_cards[0]
        self.assertEqual(text_card.objectName(), 'textCard')
        self.assertEqual(color_of(image, text_card, self.window,
                                 text_card.width() - 18, 16).name(), '#ffffff')
        self.assertEqual(color_of(image, text_card, self.window,
                                 0, text_card.height() // 2).name(), '#d8dce3')
        # Image card: white surface/footer, solid border and #F8F9FB preview background.
        self.window.add_blob(white_png(), 'white.png', 'image/png')
        card = self.window.media_cards[0]
        settle(lambda: not card.preview.image.isNull())
        image = self.window.grab().toImage()
        self.assertEqual(color_of(image, card, self.window,
                                 0, card.height() // 2).name(), '#d8dce3')
        card.preview.set_image(QtGui.QPixmap())
        APP.processEvents()
        placeholder = self.window.grab().toImage()
        self.assertEqual(color_of(placeholder, card.preview, self.window,
                                 card.preview.width() // 2, 14).name(), '#f8f9fb')
        footer = card.findChild(QtWidgets.QWidget, 'assetFooter')
        self.assertIsNotNone(footer)
        self.assertEqual(footer.height(), 32)
        self.assertEqual(color_of(image, footer, self.window,
                                 footer.width() // 2, 0).name(), '#eceef2')
        self.assertEqual(color_of(image, footer, self.window,
                                 footer.width() - 40, footer.height() - 5).name(), '#ffffff')

    def test_card_hover_deepens_border_then_restores(self):
        self.window.current_page()['text'] = [{'id': 'note-1', 'text': '正文', 'created': 1}]
        self.window.render_cards()
        self.window.add_blob(white_png(), 'white.png', 'image/png')
        settle()
        for card in (self.window.text_cards[0], self.window.media_cards[0]):
            self.assertEqual(color_of(self.window.grab().toImage(), card, self.window,
                                      0, card.height() // 2).name(), '#d8dce3')
            card.setAttribute(QtCore.Qt.WidgetAttribute.WA_UnderMouse, True)
            card.update()
            APP.processEvents()
            self.assertEqual(color_of(self.window.grab().toImage(), card, self.window,
                                      0, card.height() // 2).name(), '#8c95a6', card.objectName())
            card.setAttribute(QtCore.Qt.WidgetAttribute.WA_UnderMouse, False)
            card.update()
            APP.processEvents()
            self.assertEqual(color_of(self.window.grab().toImage(), card, self.window,
                                      0, card.height() // 2).name(), '#d8dce3', card.objectName())

    def test_three_full_rows_fit_common_fullscreen_heights_and_compact_spacing(self):
        self.window.current_page()['text'] = [{'id': 'note-1', 'text': '正文', 'created': 1}]
        self.window.render_cards()
        for index in range(9):
            self.window.add_blob(white_png(), f'fit-{index}.png', 'image/png')
        settle()
        for width, height in ((1280, 800), (1440, 900), (1920, 900)):
            self.window.resize(width, height)
            settle()
            self.window.reflow()
            for _ in range(5):
                APP.processEvents()
            self.assertEqual(self.window.text_columns, 5, (width, height))
            media = self.window.media_cards + [self.window.media_paste]
            self.assertEqual(len(media), 10, (width, height))
            viewport = self.window.scroll.viewport()
            for card in self.window.text_cards + media:
                self.assertFalse(card.isHidden())
                bottom = card.mapTo(viewport, QtCore.QPoint(0, card.height())).y()
                self.assertLessEqual(bottom, viewport.height(), (width, height, card.objectName()))
            self.assertEqual(self.window.scroll.verticalScrollBar().maximum(), 0, (width, height))
            self.assertEqual(self.window.text_section.y()
                             - self.window.text_heading.y() - self.window.text_heading.height(), 8)
            self.assertEqual(self.window.section_divider.y()
                             - self.window.text_section.y() - self.window.text_section.height(), 10)
            self.assertEqual(self.window.section_divider.height(), 1)
            self.assertEqual(self.window.section_divider.width(), self.window.media_heading.width())
            self.assertEqual(self.window.media_heading.y()
                             - self.window.section_divider.y() - self.window.section_divider.height(), 10)
            self.assertEqual(self.window.media_section.y()
                             - self.window.media_heading.y() - self.window.media_heading.height(), 8)
            self.assertEqual(self.window.media_section.height(), media[0].height() * 2 + 12)
            self.assertEqual(self.window.media_grid.horizontalSpacing(), 16)
            self.assertEqual(self.window.media_grid.verticalSpacing(), 12)
            self.assertEqual(media[0].height(), round(media[0].width() * 0.62) + 34)

    def test_new_colors_come_from_override_tokens_and_match_theme_spec(self):
        expected = {
            'workbench-bg': '#F3F4F6', 'card-border': '#D8DCE3',
            'card-border-hover': '#8C95A6', 'preview-bg': '#F8F9FB',
            'card-divider': '#ECEEF2', 'placeholder-bg': '#F8FAFC',
            'placeholder-border': '#C5CBD6', 'line-soft': '#E5E7EB',
        }
        for name, value in expected.items():
            self.assertEqual(token(name).upper(), value)
        self.assertIn('QFrame#titleBottomBorder {background:#E5E7EB;border:0;}', STYLE)
        self.assertIn('QFrame#sectionDivider {background:#E5E7EB;border:0;}', STYLE)
        self.assertIn('QPushButton#toolbarAction {border:1px solid #E5E7EB;', STYLE)
        self.assertIn('QPushButton#primary[titlePill="true"] {border-radius:16px;', STYLE)
        self.assertIn('QFrame#textCard,QFrame#mediaCard {border:1px solid #D8DCE3', STYLE)
        self.assertIn('QFrame#textCard:hover,QFrame#mediaCard:hover {border-color:#8C95A6;', STYLE)
        self.assertIn('QPushButton#preview {background:#F8F9FB;', STYLE)
        self.assertIn('border-top:1px solid #ECEEF2;', STYLE)
        self.assertIn('QFrame#textEmpty {border:0;border-radius:12px;background:#F8FAFC;}', STYLE)
        self.assertIn('QPushButton#paste {background:#F8FAFC;', STYLE)
        spec = json.loads((PROJECT / 'src/native/theme-spec.json').read_text(encoding='utf-8'))
        override = next(item for item in spec['files'] if item['path'] == 'theme-override.css')
        self.assertEqual(override['sha256'],
                         hashlib.sha256((PROJECT / 'src/native/theme-override.css').read_bytes()).hexdigest())


if __name__ == '__main__':
    unittest.main()
