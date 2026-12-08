"""Supplementary independent native checks, all writes under tests/native."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM']='offscreen'
PROJECT=Path(__file__).resolve().parents[2]
ROOT=Path(__file__).parent/('independent-resilience-'+time.strftime('%Y%m%d-%H%M%S'))
ROOT.mkdir()
sys.path.insert(0,str(PROJECT/'src/native'))
from PySide6 import QtCore,QtGui,QtWidgets,QtTest
from storage import Storage,StorageError
from ui import NativeWindow
APP=QtWidgets.QApplication([])
APP.setQuitOnLastWindowClosed(False)
assert APP.platformName()=='offscreen'
assert QtGui.QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyh.ttc')>=0
APP.setFont(QtGui.QFont('Microsoft YaHei',10))
RESULT={'root':str(ROOT),'platform':APP.platformName(),'results':[]}


def settle(predicate=lambda:True,seconds=5):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        APP.processEvents()
        QtTest.QTest.qWait(15)
        if predicate():return
    raise AssertionError('bounded offscreen wait timed out')


def check(name,fn):
    try: RESULT['results'].append({'name':name,'status':'passed','detail':fn()})
    except Exception as exc: RESULT['results'].append({'name':name,'status':'failed','error':str(exc),'traceback':traceback.format_exc()})
    (ROOT/'result.json').write_text(json.dumps(RESULT,ensure_ascii=False,indent=2),encoding='utf-8')
    print(RESULT['results'][-1]['status'],name,flush=True)


def scrolling():
    store=Storage(ROOT/'scroll-db')
    state=store.state
    p=state['categories'][0]['pages'][0]
    p['text']=[{'id':'long-text','text':'\n'.join(f'长正文第{n}行' for n in range(160)),'created':100}]
    p['media']=[{'id':f'scroll-doc-{n}','kind':'document','name':f'合成{n}.txt','title':f'文档{n}',
      'ext':'txt','type':'text/plain','size':3,'created':n} for n in range(9)]
    store.save(state,{f'scroll-doc-{n}':b'abc' for n in range(9)})
    w=NativeWindow(store,test_mode=True)
    w.resize(540,740)
    w.show()
    for _ in range(3):settle();w.reflow()
    e=w.text_cards[0].editor
    e.setFocus()
    QtTest.QTest.keyClick(e,QtCore.Qt.Key.Key_End,QtCore.Qt.KeyboardModifier.ControlModifier)
    settle()
    caret=e.cursorRect()
    info={'editor_scroll':[e.verticalScrollBar().value(),e.verticalScrollBar().maximum()],
      'caret':[caret.top(),caret.bottom()],'editor_viewport':e.viewport().height()}
    assert e.textCursor().atEnd() and e.verticalScrollBar().value()>0,info
    assert 0<=caret.top()<e.viewport().height(),info
    bar=w.scroll.verticalScrollBar()
    bar.setValue(bar.maximum())
    settle()
    pos=w.media_paste.mapTo(w.scroll.viewport(),QtCore.QPoint(0,0))
    info.update(outer_scroll=[bar.value(),bar.maximum()],paste=[pos.y(),w.media_paste.height()],viewport=w.scroll.viewport().height())
    assert bar.maximum()>0 and pos.y()>=0 and pos.y()+w.media_paste.height()<=w.scroll.viewport().height(),info
    assert w.grab().save(str(ROOT/'scroll-bottom.png'))
    w.close();settle(lambda:not w.isVisible());store.close()
    return info


check('hidden-scroll-text-and-last-media-access',scrolling)


def failed_save():
    store=Storage(ROOT/'save-fail-db')
    before=store.state
    before_revision=store.revision
    w=NativeWindow(store,test_mode=True);w.show();settle()
    e=w.text_cards[-1].editor
    e.setPlainText('失败期间的未提交正文')
    with patch.object(store,'save',side_effect=OSError('independent injected disk unavailable')):
        assert not w.save_now()
        assert w._save_error and store.state==before and store.revision==before_revision
        assert not w.close() and w.isVisible()
        assert '保存失败' in w.toast.text()
    assert w.save_now()
    after=deepcopy(w.state)
    w.close();settle(lambda:not w.isVisible());store.close()
    store=Storage(ROOT/'save-fail-db')
    assert store.state==after
    store.close()
    return {'failure_injected_at':'Storage.save','last_committed_state_unchanged':True,'close_blocked_until_save':True,'retry_reopen_preserved':True}


check('failed-local-save-blocks-close-and-recovers',failed_save)


def offline():
    store=Storage(ROOT/'offline-db')
    state=store.state
    state['categories'][0]['pages'][0]['text']=[{'id':'offline-text','text':'已保存','created':100}]
    store.save(state)
    target=ROOT/'bound';target.mkdir();store.bind(target);store.sync()
    binding=store.binding
    moved=ROOT/'offline-bound'
    target.rename(moved)
    state['categories'][0]['pages'][0]['text'][0]['text']='离线后新编辑'
    store.save(state)
    failed=False
    try:store.sync()
    except StorageError:failed=True
    assert failed and store.binding==binding and store.state==state
    store.close()
    store=Storage(ROOT/'offline-db')
    assert store.binding==binding and store.state==state
    moved.rename(target)
    store.sync()
    current=store.page_directory(state['categories'][0]['id'],state['categories'][0]['pages'][0]['id'])
    assert '离线后新编辑' in (current/'文字.txt').read_text(encoding='utf-8-sig')
    store.close()
    return {'real_isolated_folder_offline':True,'binding_preserved_after_restart':True,'local_edit_preserved':True,'mirror_recovers':True}


check('offline-folder-local-save-and-restart-recovery',offline)


def two_instances():
    # Preload imports in process 2, then run the unmodified normal app.pyw entry.
    # This allows process 2 to reach the actual lock while process 1's 200ms
    # smoke window is alive. No QApplication, timer or lock is replaced.
    data=ROOT/'single-instance-db'
    ready=ROOT/'runner-ready'
    go=ROOT/'runner-go'
    output1=ROOT/'first-smoke.json'
    output2=ROOT/'second-smoke.json'
    runner=ROOT/'preloaded-second.py'
    runner.write_text('import sys,time,runpy\nfrom pathlib import Path\n'
      +f'sys.path.insert(0,{str(PROJECT/"src/native")!r})\n'
      +'from PySide6 import QtCore,QtGui,QtNetwork,QtWidgets\nimport storage,ui,windows_integration\n'
      +f'Path({str(ready)!r}).write_text("ready")\n'
      +f'while not Path({str(go)!r}).exists(): time.sleep(.001)\n'
      +f'sys.argv=[{str(PROJECT/"src/native/app.pyw")!r},"--smoke-test","--data-dir",{str(data)!r},"--output",{str(output2)!r}]\n'
      +f'runpy.run_path({str(PROJECT/"src/native/app.pyw")!r},run_name="__main__")\n',encoding='utf-8')
    second=subprocess.Popen([sys.executable,'-X','utf8',str(runner)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    first=None
    try:
        end=time.monotonic()+10
        while not ready.exists() and time.monotonic()<end: time.sleep(.01)
        assert ready.exists(),'preload timeout'
        first=subprocess.Popen([sys.executable,'-X','utf8',str(PROJECT/'src/native/app.pyw'),'--smoke-test','--data-dir',str(data),'--output',str(output1)],
          stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
        end=time.monotonic()+10
        while not output1.exists() and time.monotonic()<end: time.sleep(.001)
        assert output1.exists() and first.poll() is None,'first window not alive at second startup'
        go.write_text('go')
        out2,err2=second.communicate(timeout=10)
        out1,err1=first.communicate(timeout=10)
        (ROOT/'single-instance-stderr.txt').write_bytes(err1+b'\n'+err2)
        assert first.returncode==0 and second.returncode==0,(first.returncode,second.returncode)
        assert not output2.exists(),'second instance reached window construction'
        result=json.loads(output1.read_text(encoding='utf-8'))
        assert result['window_title']=='草稿箱' and result['browser_modules']==[]
        return {'first_exit':first.returncode,'second_exit':second.returncode,'second_activated_existing_instance':True,'second_window_not_constructed':True}
    finally:
        # Only these two explicit isolated fixture children may be terminated.
        for child in (first,second):
            if child is not None and child.poll() is None:child.terminate();child.wait(timeout=5)


check('two-actual-native-entry-processes-single-instance',two_instances)
print(json.dumps({'root':str(ROOT),'failed':[r['name'] for r in RESULT['results'] if r['status']=='failed']},ensure_ascii=False),flush=True)
sys.exit(1 if any(r['status']=='failed' for r in RESULT['results']) else 0)
