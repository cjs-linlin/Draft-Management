"""Post-fix independent import guard and actual QApplication.exec close checks."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import traceback
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM']='offscreen'
PROJECT=Path(__file__).resolve().parents[2]
ROOT=Path(__file__).parent/('independent-incremental-'+time.strftime('%Y%m%d-%H%M%S'))
ROOT.mkdir()
sys.path.insert(0,str(PROJECT/'src/native'))
from PySide6 import QtGui,QtCore,QtWidgets,QtTest
from storage import Storage
from ui import NativeWindow
APP=QtWidgets.QApplication([]);APP.setQuitOnLastWindowClosed(False)
assert APP.platformName()=='offscreen'
assert QtGui.QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyh.ttc')>=0
APP.setFont(QtGui.QFont('Microsoft YaHei',10))
RESULT={'root':str(ROOT),'results':[]}


def settle(predicate=lambda:True,seconds=8):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        APP.processEvents()
        APP.sendPostedEvents(None,QtCore.QEvent.Type.DeferredDelete)
        time.sleep(.015)
        if predicate():return
    raise AssertionError('bounded wait timed out')


def check(name,fn):
    try:RESULT['results'].append({'name':name,'status':'passed','detail':fn()})
    except Exception as exc:RESULT['results'].append({'name':name,'status':'failed','error':str(exc),'traceback':traceback.format_exc()})
    (ROOT/'result.json').write_text(json.dumps(RESULT,ensure_ascii=False,indent=2),encoding='utf-8')
    print(RESULT['results'][-1]['status'],name,flush=True)


def real_entry_closes():
    s=Storage(ROOT/'bound-entry-db')
    state=s.state;p=state['categories'][0]['pages'][0]
    p['text']=[{'id':'close-t1','text':'原生exec关闭重开正文','created':1000},{'id':'close-t2','text':'第二卡\n\n保留','created':1001}]
    additions={}
    for n in range(6):
        data=(PROJECT/'tests/v5/sample.mp4').read_bytes()
        key=f'close-m{n}'
        p['media'].append({'id':key,'kind':'video','name':f'合成{n}.mp4','title':f'视频{n}','ext':'mp4','type':'video/mp4','size':len(data),'created':2000+n})
        additions[key]=data
    s.save(state,additions)
    bound=ROOT/'bound-entry-folder';bound.mkdir();s.bind(bound)
    expected=s.describe();binding=s.binding;s.close()
    runs=[]
    for n in range(2):
        output=ROOT/f'actual-entry-{n}.json'
        start=time.monotonic()
        child=subprocess.run([sys.executable,'-X','utf8',str(PROJECT/'src/native/app.pyw'),'--smoke-test','--data-dir',str(ROOT/'bound-entry-db'),'--output',str(output)],
          capture_output=True,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW)
        elapsed=time.monotonic()-start
        (ROOT/f'actual-entry-{n}.stderr').write_bytes(child.stderr)
        assert child.returncode==0,(child.returncode,child.stderr.decode('utf-8',errors='replace'))
        smoke=json.loads(output.read_text(encoding='utf-8'))
        assert smoke['data']==expected and smoke['browser_modules']==[]
        reopened=Storage(ROOT/'bound-entry-db')
        assert reopened.state==state and reopened.binding==binding and reopened.describe()==expected
        current=reopened.page_directory(state['categories'][0]['id'],p['id'])
        assert (current/'文字.txt').is_file()
        assert len(list((current/'素材').glob('*.mp4')))==6
        reopened.close()
        runs.append({'exit':child.returncode,'seconds':round(elapsed,3),'state_binding_hash_preserved':True})
    RESULT['actual_entry']=runs
    return {'method':'unmodified app.pyw --smoke-test using QApplication.exec','runs':runs,'six_media_nine_pages':True}


check('actual-entry-bound-normal-exit-and-reopen',real_entry_closes)


def import_guard():
    source=Storage(ROOT/'import-source')
    expected=source.state
    expected['categories'][0]['pages'][0]['text']=[{'id':'new-imported-text','text':'真正导入正文','created':777}]
    source.save(expected)
    package=ROOT/'import.zip';source.export_backup(package);source.close()
    s=Storage(ROOT/'import-target');w=NativeWindow(s,test_mode=True);w.show();settle()
    before=s.describe()
    importing=threading.Event();release=threading.Event()
    original=s.import_package
    def held_import(path):
        importing.set()
        assert release.wait(6),'test release timeout'
        return original(path)
    with patch.object(QtWidgets.QFileDialog,'getOpenFileName',return_value=(str(package),'ZIP')):
        with patch.object(s,'import_package',side_effect=held_import):
            w.import_package()
            settle(importing.is_set)
            assert w._importing and not w.centralWidget().isEnabled() and not w.save_timer.isActive()
            editor=w.text_cards[-1].editor
            before_input=editor.toPlainText()
            QtTest.QTest.keyClicks(editor,'should not write')
            settle()
            assert editor.toPlainText()==before_input
            assert not w.save_now() and s.describe()==before
            w.schedule_save();assert not w.save_timer.isActive()
            assert not w.close() and w.isVisible()
            release.set()
            settle(lambda:not w._importing and w._job is None and not w.isVisible())
    assert s.state==expected and w.state==expected and w.centralWidget().isEnabled()
    assert w._last_saved_hash==w._state_hash()
    s.close()
    s=Storage(ROOT/'import-target');assert s.state==expected;s.close()
    return {'disabled_input':True,'save_timer_stopped':True,'save_rejected':True,'close_waited_for_import':True,'adopted_only_committed_state':True,'reopen':True}


check('inflight-import-blocks-input-save-and-close',import_guard)


def existing_draft_rejected():
    s=Storage(ROOT/'existing-target');w=NativeWindow(s,test_mode=True);w.show();settle()
    w.text_cards[-1].editor.setPlainText('未提交用户草稿')
    original=w._state_hash()
    with patch.object(QtWidgets.QFileDialog,'getOpenFileName',side_effect=AssertionError('must not open file chooser')):
        w.import_package()
    assert not w._importing and w._job is None and w._state_hash()==original
    assert '已有内容' in w.toast.text()
    w.show_settings();settle()
    menu=next(m for m in w.findChildren(QtWidgets.QMenu) if m.isVisible())
    labels=[a.text() for a in menu.actions()]
    assert '导入迁移包' not in labels and '导出备份' in labels
    menu.close();w.close();settle(lambda:not w.isVisible());s.close()
    return {'unsaved_draft_blocks_import':True,'settings_actions':labels}


check('existing-draft-import-refused-and-menu-scope',existing_draft_rejected)
RESULT['source_sha256']={str(p.relative_to(PROJECT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [PROJECT/'src/native/ui.py',PROJECT/'src/native/app.pyw',PROJECT/'src/native/migration.py',PROJECT/'src/native/legacy_export.js',PROJECT/'build/install-native.py',PROJECT/'build/rollback-native.py']}
(ROOT/'result.json').write_text(json.dumps(RESULT,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'root':str(ROOT),'failed':[r['name'] for r in RESULT['results'] if r['status']=='failed']},ensure_ascii=False),flush=True)
sys.exit(1 if any(r['status']=='failed' for r in RESULT['results']) else 0)
