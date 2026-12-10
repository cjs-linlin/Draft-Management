"""Developer's native UI integration checks; only offscreen synthetic data."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT/'src/native'))
from PySide6 import QtCore, QtGui, QtWidgets, QtTest
from storage import Storage
from ui import NativeWindow, now_ms, uid

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
QtGui.QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyh.ttc')
APP.setFont(QtGui.QFont('Microsoft YaHei', 10))
EVIDENCE = Path(__file__).parent/'evidence'
EVIDENCE.mkdir(exist_ok=True)


def settle(predicate=lambda:True, timeout=30):
    end = time.monotonic()+timeout
    while time.monotonic()<end:
        APP.processEvents()
        if predicate():
            return
        # Let Python worker threads reacquire the GIL between filesystem calls.
        # QtTest.qWait holds it on this PySide build and starves the sync worker.
        time.sleep(.01)
    raise AssertionError('native UI did not settle')


class NativeUIFlow(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='draftbox-ui-',dir=Path(__file__).parent)
        self.root = Path(self.temp.name)
        self.store = Storage(self.root/'db')
        self.state = deepcopy(self.store.state)
        page = self.state['categories'][0]['pages'][0]
        page['text'] = [{'id':uid(),'text':'选题草稿\n保留空行\n\n第二段','created':now_ms()},{'id':uid(),'text':'拍摄提纲','created':now_ms()}]
        self.store.save(self.state)
        self.bound = self.root/'绑定目录'
        self.bound.mkdir()
        self.store.bind(self.bound)
        self.window = NativeWindow(self.store,test_mode=True)
        self.window.show()
        settle()
        self.images = []
        for i in range(5):
            path = self.root/f'图片{i+1}.png'
            image = QtGui.QImage(480,320,QtGui.QImage.Format.Format_RGB32)
            image.fill(QtGui.QColor(['#c2d2e9','#dfc4ab','#adcbc2','#d1b9cc','#bcc6b0'][i]))
            self.assertTrue(image.save(str(path)))
            self.images.append(path)
        self.window.add_files(self.images+[PROJECT/'tests/v5/sample.mp4'])
        settle(lambda:self.window._job is None)

    def tearDown(self):
        for dialog in list(self.window._dialogs):
            dialog.reject()
        self.window.close()
        settle(lambda:not self.window.isVisible() and self.window._job is None)
        self.store.close()
        self.temp.cleanup()

    def test_desktop_narrow_and_copy_folder(self):
        for width,height in [(1280,820),(1920,1080),(1000,720),(700,740),(540,740)]:
            self.window.resize(width,height)
            settle()
            self.window.reflow()
            for _ in range(5):APP.processEvents()
            cards=self.window.text_cards[:2]+self.window.media_cards
            if width>=1150:
                self.assertEqual(self.window.text_columns,4)
                self.assertEqual(self.window.media_columns,5)
                text_bottom=self.window.text_section.mapTo(self.window.canvas,QtCore.QPoint(0,self.window.text_section.height())).y()
                media_top=self.window.media_section.mapTo(self.window.canvas,QtCore.QPoint()).y()
                self.assertGreater(media_top,text_bottom)
            for card in cards:
                if not card.isHidden():
                    self.assertLessEqual(card.mapTo(self.window.canvas,QtCore.QPoint(card.width(),0)).x(),self.window.canvas.width())
            for control in (self.window.open_button,self.window.copy_folder_button,self.window.copy_button):
                rect=control.rect()
                right=control.mapTo(self.window,rect.bottomRight()).x()
                self.assertLess(right,self.window.width())
            self.assertEqual(self.window.scroll.verticalScrollBarPolicy(),QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.assertTrue(self.window.grab().save(str(EVIDENCE/f'native-{width}.png')))
        path=self.window.copy_current_folder()
        self.assertEqual(Path(APP.clipboard().text()),path)
        self.assertEqual(path,self.window.open_current_folder())
        self.assertTrue(path.is_dir())
        old=path
        new_number=len(self.window.current_category()['pages'])+1
        self.window.new_page()
        other=self.window.copy_current_folder()
        self.assertNotEqual(old,other)
        self.assertEqual(other.name,'第'+str(new_number)+'页')

    def test_edit_preview_rename_delete_and_reopen(self):
        model=self.window.current_page()['text'][0]
        dialog=self.window.preview_text(self.window.current_page(),model)
        editor=dialog.text_editor
        editor.moveCursor(QtGui.QTextCursor.MoveOperation.Start)
        QtTest.QTest.keyClicks(editor,'native ')
        dialog.save_button.click();settle()
        self.assertTrue(self.store.state['categories'][0]['pages'][0]['text'][0]['text'].startswith('native '))
        card=self.window.media_cards[0]
        card.name.setText('拍摄参考')
        card.rename()
        self.window.save_now()
        self.assertEqual(self.window.current_page()['media'][0]['title'],'拍摄参考')
        self.window.preview_media(self.window.current_page(),self.window.current_page()['media'][0])
        settle()
        self.assertTrue(self.window._dialogs[-1].isVisible())
        QtTest.QTest.keyClick(self.window._dialogs[-1],QtCore.Qt.Key.Key_Escape)
        settle()
        self.assertFalse(self.window._dialogs)
        original=len(self.window.current_page()['media'])
        dialog=self.window.delete_media(self.window.current_page(),self.window.current_page()['media'][0])
        dialog.reject()
        settle()
        self.assertEqual(len(self.window.current_page()['media']),original)
        dialog=self.window.delete_media(self.window.current_page(),self.window.current_page()['media'][0])
        dialog.accept()
        settle()
        self.assertEqual(len(self.window.current_page()['media']),original-1)
        self.window.save_now()
        self.assertEqual(self.store.describe()['media_count'],original-1)
        self.window.close()
        settle(lambda:not self.window.isVisible() and self.window._job is None)
        self.store.close()
        self.store=Storage(self.root/'db')
        self.assertEqual(Path(self.store.binding['path']),self.bound)
        self.assertTrue(self.store.state['categories'][0]['pages'][0]['text'][0]['text'].startswith('native '))
        self.window=NativeWindow(self.store,test_mode=True)
        self.window.show()
        settle()


if __name__=='__main__':
    unittest.main()
