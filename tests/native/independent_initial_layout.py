"""Capture initial layout in an actual event loop, without forced reflow."""
import json
import os
from pathlib import Path
import sys
import time

os.environ['QT_QPA_PLATFORM']='offscreen'
PROJECT=Path(__file__).resolve().parents[2]
ROOT=Path(__file__).parent/('independent-initial-layout-'+time.strftime('%Y%m%d-%H%M%S'))
ROOT.mkdir()
sys.path.insert(0,str(PROJECT/'src/native'))
from PySide6 import QtCore,QtGui,QtWidgets,QtTest
from storage import Storage
from ui import NativeWindow
APP=QtWidgets.QApplication([])
APP.setQuitOnLastWindowClosed(False)
assert QtGui.QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyh.ttc')>=0
APP.setFont(QtGui.QFont('Microsoft YaHei',10))
RESULT={'root':str(ROOT),'cases':[]}
windows=[]
CASES=[(False,1280,820),(True,1280,820),(True,1920,1080),(True,700,740),(True,540,740)]
case_index=0


def begin():
    global case_index
    filled,width,height=CASES[case_index]
    s=Storage(ROOT/(('filled' if filled else 'empty')+f'-{width}-db'))
    if filled:
        state=s.state;p=state['categories'][0]['pages'][0]
        p['text']=[{'id':f't{n}','text':f'第{n+1}张完整中文正文','created':100+n} for n in range(2)]
        p['media']=[{'id':f'm{n}','kind':'document','name':f'合成{n}.txt','title':f'文档{n}',
          'ext':'txt','type':'text/plain','size':3,'created':n} for n in range(6)]
        s.save(state,{f'm{n}':b'abc' for n in range(6)})
    w=NativeWindow(s,test_mode=True)
    w.resize(width,height)
    windows.append(w)
    w.show()
    def capture():
        cards=w.text_cards[:2]+w.media_cards
        info={'case':('filled' if filled else 'empty')+f'-{width}','window':[w.width(),w.height()],
          'viewport':w.scroll.viewport().width(),'canvas':w.canvas.width(),'columns':w.grid_columns,
          'cards':[[c.x(),c.y(),c.width(),c.height()] for c in cards],
          'paste_width':w.media_paste.width(),'expected_desktop_unit':(w.scroll.viewport().width()-40-12*7)//8,
          'hscroll':w.scroll.horizontalScrollBar().maximum(),
          'startup_layout_valid':w.width()==width and w.scroll.horizontalScrollBar().maximum()==0 and all(c.x()>=0 and c.x()+c.width()<=w.canvas.width() for c in cards)}
        if width>=1150:
            info['startup_layout_valid'] &= all(c.width()==info['expected_desktop_unit'] for c in cards)
            if filled:info['startup_layout_valid'] &= len({c.y() for c in cards})==1
        else:
            info['startup_layout_valid'] &= len({c.y() for c in w.media_cards})>1
        w.grab().save(str(ROOT/(info['case']+'-initial.png')))
        if filled and width==1280:
            category=w.current_category()
            original_name=category['name']
            row=w.category_scroll.findChild(QtWidgets.QFrame,'categoryActive')
            edit=next(b for b in row.findChildren(QtWidgets.QPushButton) if b.accessibleName()=='编辑 '+original_name)
            QtTest.QTest.mouseClick(edit,QtCore.Qt.MouseButton.LeftButton)
            field=row.findChild(QtWidgets.QLineEdit)
            field.setText('取消后不得提交')
            QtTest.QTest.keyClick(field,QtCore.Qt.Key.Key_Escape)
            info['category_escape_preserved_name']=category['name']==original_name
            info['startup_layout_valid'] &= info['category_escape_preserved_name']
        # Comparison only after the untouched startup capture is complete.
        w.reflow()
        QtCore.QTimer.singleShot(100,lambda:comparison(info))
    def comparison(info):
        global case_index
        info['after_explicit_reflow_widths']=[c.width() for c in w.text_cards[:2]+w.media_cards]
        RESULT['cases'].append(info)
        w.close();s.close()
        case_index+=1
        if case_index<len(CASES):QtCore.QTimer.singleShot(0,begin)
        else:
            (ROOT/'result.json').write_text(json.dumps(RESULT,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps(RESULT,ensure_ascii=False),flush=True)
            APP.exit(0 if all(c['startup_layout_valid'] for c in RESULT['cases']) else 1)
    QtCore.QTimer.singleShot(500,capture)


QtCore.QTimer.singleShot(0,begin)
raise SystemExit(APP.exec())
