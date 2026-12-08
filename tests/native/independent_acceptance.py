"""Independent synthetic acceptance. Never touches desktop/profile/real entries."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback
import zipfile

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
PROJECT = Path(__file__).resolve().parents[2]
BASE = Path(__file__).parent
ROOT = BASE / ('independent-run-' + time.strftime('%Y%m%d-%H%M%S'))
ROOT.mkdir()
sys.path.insert(0, str(PROJECT / 'src/native'))
from PySide6 import QtCore, QtGui, QtWidgets, QtTest
from PySide6.QtMultimedia import QMediaPlayer
from storage import Storage
from ui import NativeWindow, Modal
import windows_integration as integration

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
APP.setQuitOnLastWindowClosed(False)
assert APP.platformName() == 'offscreen'
assert QtGui.QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyh.ttc') >= 0
APP.setFont(QtGui.QFont('Microsoft YaHei', 10))
RESULT = {'root': str(ROOT), 'platform': APP.platformName(), 'qt': QtCore.qVersion(),
          'results': [], 'evidence': {}, 'limits': ['No real desktop input, Explorer, profile, clipboard, taskbar or IME test.']}


def settle(predicate=lambda: True, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        APP.processEvents()
        APP.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        # Release the GIL while Python QThread jobs perform filesystem calls.
        time.sleep(.015)
        if predicate():
            return
    raise AssertionError('offscreen condition timeout')


def check(name, function):
    start = time.monotonic()
    try:
        detail = function()
        RESULT['results'].append({'name': name, 'status': 'passed', 'seconds': round(time.monotonic()-start, 3), 'detail': detail})
    except Exception as exc:
        RESULT['results'].append({'name': name, 'status': 'failed', 'seconds': round(time.monotonic()-start, 3), 'error': str(exc), 'traceback': traceback.format_exc()})
    (ROOT/'result.json').write_text(json.dumps(RESULT, ensure_ascii=False, indent=2), encoding='utf-8')
    print(RESULT['results'][-1]['status'], name, flush=True)


def click(widget):
    QtTest.QTest.mouseClick(widget, QtCore.Qt.MouseButton.LeftButton)
    settle()


def find_button(parent, text=None, accessible=None):
    found = [w for w in parent.findChildren(QtWidgets.QPushButton)
             if (text is None or w.text() == text) and (accessible is None or w.accessibleName() == accessible) and w.isVisible()]
    assert len(found) == 1, [(w.text(), w.accessibleName()) for w in found]
    return found[0]


def fixture():
    store = Storage(ROOT/'ui-data')
    state = store.state
    page = state['categories'][0]['pages'][0]
    page['text'] = [{'id':'independent-text-one', 'text':'完整中文正文\n\n保留卡片空行', 'created':1000},
                    {'id':'independent-text-two', 'text':'第二张文字卡', 'created':1001}]
    paths = []
    for n in range(5):
        path = ROOT/f'合成图片{n}.png'
        im = QtGui.QImage(480, 320, QtGui.QImage.Format.Format_RGB32)
        im.fill(QtGui.QColor(['#aac7e2','#d8bce4','#9fcfc7','#d6c7a2','#bdc6da'][n]))
        painter = QtGui.QPainter(im)
        painter.setPen(QtGui.QColor('#26364c'))
        painter.setFont(QtGui.QFont('Microsoft YaHei', 22))
        painter.drawText(im.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, f'合成图片 {n+1}')
        painter.end()
        assert im.save(str(path))
        paths.append(path)
    store.save(state)
    bound = ROOT/'合成绑定目录'
    bound.mkdir()
    store.bind(bound)
    window = NativeWindow(store, test_mode=True)
    window.show()
    settle()
    window.add_files(paths + [PROJECT/'tests/v5/sample.mp4'])
    settle(lambda: window._job is None)
    return store, window


STORE, WINDOW = fixture()


def geometry(width, height):
    WINDOW.resize(width,height)
    for _ in range(3):
        settle()
        WINDOW.reflow()
    settle()
    cards = WINDOW.text_cards[:2] + WINDOW.media_cards
    mapped = [{'kind': 'text' if i<2 else 'media', 'x':w.x(), 'y':w.y(), 'w':w.width(), 'h':w.height()} for i,w in enumerate(cards)]
    path = ROOT/f'ui-{width}.png'
    assert WINDOW.grab().save(str(path))
    info = {'window':[WINDOW.width(),WINDOW.height()], 'canvas':[WINDOW.canvas.width(),WINDOW.canvas.height()],
            'viewport':[WINDOW.scroll.viewport().width(),WINDOW.scroll.viewport().height()], 'cards':mapped,
            'hscroll': WINDOW.scroll.horizontalScrollBar().maximum(), 'vscroll': WINDOW.scroll.verticalScrollBar().maximum(),
            'screenshot':str(path)}
    RESULT['evidence'][str(width)] = info
    assert WINDOW.width() == width
    assert WINDOW.scroll.horizontalScrollBar().maximum() == 0, info
    for control in (WINDOW.folder_button, WINDOW.open_button, WINDOW.copy_folder_button, WINDOW.copy_button):
        p = control.mapTo(WINDOW, control.rect().bottomRight())
        assert p.x() < width and p.y() < height, (control.text(), p.x(), p.y())
    for card in cards:
        assert card.x() >= 0 and card.x()+card.width() <= WINDOW.canvas.width(), info
    assert WINDOW.scroll.verticalScrollBarPolicy() == QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    if width >= 1150:
        assert len({w.y() for w in cards}) == 1, info
        assert max(w.width() for w in cards)-min(w.width() for w in cards) <= 1, info
    else:
        assert len({w.y() for w in WINDOW.media_cards}) > 1, info
    return info


for size in [(1280,820),(1920,1080),(700,740),(540,740)]:
    check('layout-'+str(size[0]), lambda size=size: geometry(*size))


def long_scroll():
    WINDOW.resize(540,740)
    settle()
    original = WINDOW.text_cards[0].editor.toPlainText()
    WINDOW.text_cards[0].editor.setPlainText('\n'.join(f'长文第{n}行' for n in range(160)))
    WINDOW.save_now()
    editor = WINDOW.text_cards[0].editor
    editor.setFocus()
    QtTest.QTest.keyClick(editor, QtCore.Qt.Key.Key_End, QtCore.Qt.KeyboardModifier.ControlModifier)
    settle()
    assert editor.verticalScrollBar().maximum() > 0
    # QTextEdit keeps an end margin; the final caret can be visible before max.
    assert editor.textCursor().atEnd()
    caret = editor.cursorRect()
    assert editor.verticalScrollBar().value() > 0
    assert 0 <= caret.top() < editor.viewport().height(), (caret.top(),editor.viewport().height())
    WINDOW.scroll.verticalScrollBar().setValue(WINDOW.scroll.verticalScrollBar().maximum())
    settle()
    p = WINDOW.media_paste.mapTo(WINDOW.scroll.viewport(), QtCore.QPoint(0,0))
    assert p.y() >= 0 and p.y()+WINDOW.media_paste.height() <= WINDOW.scroll.viewport().height(), (p.y(), WINDOW.media_paste.height(), WINDOW.scroll.viewport().height())
    assert WINDOW.grab().save(str(ROOT/'ui-540-bottom.png'))
    WINDOW.text_cards[0].editor.setPlainText(original)
    WINDOW.save_now()
    return {'editor_bottom':True,'paste_card_reachable':True,'outer_scroll':WINDOW.scroll.verticalScrollBar().maximum()}


check('hidden-scroll-keeps-content-accessible', long_scroll)


def copy_selection():
    WINDOW.resize(1280,820)
    settle()
    click(WINDOW.copy_folder_button)
    first = Path(APP.clipboard().text())
    expected = STORE.page_directory(WINDOW.current_category()['id'], WINDOW.current_page()['id'])
    assert first == expected and first.is_absolute() and first.is_dir()
    assert WINDOW.open_current_folder() == first  # test_mode prevents Explorer.
    click(find_button(WINDOW.tabs_canvas, accessible='第 2 页'))
    click(WINDOW.copy_folder_button)
    second = Path(APP.clipboard().text())
    assert first != second and second.name == '第2页'
    cid = WINDOW.state['categories'][1]['id']
    click(next(w for w in WINDOW.category_scroll.findChildren(QtWidgets.QPushButton) if w.text() == WINDOW.state['categories'][1]['name']))
    click(WINDOW.copy_folder_button)
    third = Path(APP.clipboard().text())
    assert WINDOW.current_category()['id'] == cid and third != second
    assert third == STORE.page_directory(cid, WINDOW.current_page()['id'])
    click(next(w for w in WINDOW.category_scroll.findChildren(QtWidgets.QPushButton) if w.text() == WINDOW.state['categories'][0]['name']))
    click(find_button(WINDOW.tabs_canvas, accessible='第 1 页'))
    return {'first':str(first),'second':str(second),'category2':str(third),'clipboard':'offscreen Qt platform only'}


check('copy-current-category-and-page', copy_selection)


def edit_and_category_page():
    editor = WINDOW.text_cards[0].editor
    editor.setFocus()
    QtTest.QTest.keyClick(editor, QtCore.Qt.Key.Key_Home, QtCore.Qt.KeyboardModifier.ControlModifier)
    QtTest.QTest.keyClicks(editor, 'independent ')
    settle(lambda: STORE.state['categories'][0]['pages'][0]['text'][0]['text'].startswith('independent '))
    click(find_button(WINDOW, accessible='新建分类'))
    dialog = WINDOW._dialogs[-1]
    field = dialog.findChild(QtWidgets.QLineEdit)
    field.setText('独立测试分类')
    click(find_button(dialog, text='新建'))
    assert WINDOW.current_category()['name'] == '独立测试分类'
    row = WINDOW.category_scroll.findChild(QtWidgets.QFrame,'categoryActive')
    click(find_button(row, accessible='编辑 独立测试分类'))
    field = row.findChild(QtWidgets.QLineEdit)
    field.setText('中文分类改名')
    QtTest.QTest.keyClick(field, QtCore.Qt.Key.Key_Return)
    settle()
    assert WINDOW.current_category()['name'] == '中文分类改名'
    before = len(WINDOW.current_category()['pages'])
    click(find_button(WINDOW.tabs_canvas, accessible='新增页面'))
    assert len(WINDOW.current_category()['pages']) == before+1
    click(find_button(WINDOW.tabs_canvas, accessible='删除当前页'))
    click(find_button(WINDOW._dialogs[-1], text='取消'))
    assert len(WINDOW.current_category()['pages']) == before+1
    click(find_button(WINDOW.tabs_canvas, accessible='删除当前页'))
    click(find_button(WINDOW._dialogs[-1], text='删除'))
    assert len(WINDOW.current_category()['pages']) == before
    category = WINDOW.current_category()
    WINDOW.delete_category(category)
    QtTest.QTest.keyClick(WINDOW._dialogs[-1], QtCore.Qt.Key.Key_Escape)
    settle()
    assert category in WINDOW.state['categories']
    WINDOW.delete_category(category)
    click(find_button(WINDOW._dialogs[-1], text='删除'))
    assert category not in WINDOW.state['categories']
    WINDOW.select_category(WINDOW.state['categories'][0]['id'])
    WINDOW.select_page(WINDOW.current_category()['pages'][0]['id'])
    return {'text_saved':True,'new_inline_rename_category':True,'new_page_delete_cancel_confirm':True,'category_escape_confirm':True}


check('edit-category-and-page', edit_and_category_page)


def media_ui():
    card = WINDOW.media_cards[0]
    click(card.edit)
    card.name.setText('独立测试改名')
    QtTest.QTest.keyClick(card.name, QtCore.Qt.Key.Key_Return)
    settle()
    WINDOW.save_now()
    assert WINDOW.current_page()['media'][0]['title'] == '独立测试改名'
    click(card.preview)
    dialog = WINDOW._dialogs[-1]
    assert dialog.isVisible()
    QtTest.QTest.mouseClick(dialog, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(2,2))
    settle()
    assert not WINDOW._dialogs
    n = len(WINDOW.current_page()['media'])
    click(WINDOW.media_cards[0].delete)
    click(find_button(WINDOW._dialogs[-1],text='取消'))
    assert len(WINDOW.current_page()['media']) == n
    click(WINDOW.media_cards[0].delete)
    click(find_button(WINDOW._dialogs[-1],text='删除'))
    assert len(WINDOW.current_page()['media']) == n-1
    video = next(w for w in WINDOW.media_cards if w.model['kind']=='video')
    click(video.preview)
    dialog = WINDOW._dialogs[-1]
    frames=[]
    dialog.video.videoSink().videoFrameChanged.connect(lambda frame: frames.append([frame.width(),frame.height()]) if frame.isValid() else None)
    settle(lambda: bool(frames), seconds=8)
    assert dialog.player.duration() > 0
    click(find_button(dialog,text='暂停'))
    assert dialog.player.playbackState() == QMediaPlayer.PlaybackState.PausedState
    slider = dialog.findChild(QtWidgets.QSlider)
    middle = dialog.player.duration()//2
    slider.sliderMoved.emit(middle)
    settle(lambda: abs(dialog.player.position()-middle)<300)
    screenshot = ROOT/'video-preview.png'
    assert dialog.grab().save(str(screenshot))
    QtTest.QTest.keyClick(dialog,QtCore.Qt.Key.Key_Escape)
    settle()
    assert not WINDOW._dialogs
    return {'rename':True,'image_backdrop_close':True,'delete_cancel_confirm':True,'video_frames':frames[:3],'video_seek':middle}


check('media-rename-preview-delete-video', media_ui)


def reopen():
    global STORE, WINDOW
    WINDOW.save_now()
    state = deepcopy(WINDOW.state)
    binding = STORE.binding
    assert WINDOW.close() or WINDOW._closing
    settle(lambda:not WINDOW.isVisible() and WINDOW._job is None, seconds=12)
    STORE.close()
    STORE = Storage(ROOT/'ui-data')
    assert STORE.state == state and STORE.binding == binding
    WINDOW = NativeWindow(STORE,test_mode=True)
    WINDOW.show()
    settle()
    assert WINDOW.state == state
    return {'state_identity_preserved':True,'binding_preserved':True}


check('close-and-reopen-persistence', reopen)


def migration_e2e():
    source = Storage(ROOT/'migration-source')
    state = source.state
    state['activeCategory'] = state['categories'][1]['id']
    state['categories'][0]['activePage'] = state['categories'][0]['pages'][1]['id']
    page = state['categories'][0]['pages'][0]
    page['text']=[{'id':'independent-migration-t1','text':'甲\n\n乙','created':1234},{'id':'independent-migration-t2','text':'分卡','created':5678}]
    blob = (PROJECT/'tests/v5/sample.mp4').read_bytes()
    page['media']=[{'id':'independent-migration-m1','kind':'video','name':'原名.mp4','title':'保留标题','ext':'mp4','type':'video/mp4','size':len(blob),'created':9999}]
    source.save(state, {'independent-migration-m1':blob})
    package=ROOT/'independent-complete.zip'
    source.export_backup(package)
    before_hash=hashlib.sha256(package.read_bytes()).hexdigest()
    source.close()
    target=Storage(ROOT/'migration-target')
    imported=target.import_package(package)
    assert imported['verified'] and target.state==state and target.binding is None
    assert target.asset_path('independent-migration-m1').read_bytes()==blob
    description=target.describe()
    target.close()
    target=Storage(ROOT/'migration-target')
    assert target.state==state and target.describe()==description
    target.close()
    assert hashlib.sha256(package.read_bytes()).hexdigest()==before_hash
    with zipfile.ZipFile(package) as z:
        content={n:z.read(n) for n in z.namelist()}
    manifest=json.loads(content['manifest.json'])
    manifest['state']['categories'][0]['pages'][0]['text'][1]['id']='independent-migration-t1'
    content['manifest.json']=json.dumps(manifest).encode()
    bad=ROOT/'independent-invalid.zip'
    with zipfile.ZipFile(bad,'w') as z:
        for n,data in content.items(): z.writestr(n,data)
    empty=Storage(ROOT/'migration-reject')
    before=empty.describe()
    rejected=False
    try: empty.import_package(bad)
    except (ValueError,RuntimeError): rejected=True
    assert rejected and empty.describe()==before
    assert not list((empty.data_dir/'staging').iterdir())
    empty.close()
    RESULT['migration']={'package':str(package),'description':description,'package_sha256':before_hash}
    return {'complete_state_bytes_reopen':True,'duplicate_id_atomic_rejection':True,'source_zip_unchanged':True}


check('storage-migration-end-to-end', migration_e2e)


def load_module(name, path):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


INSTALLER=load_module('independent_installer',PROJECT/'build/install-native.py')
ROLLBACK=load_module('independent_rollback',PROJECT/'build/rollback-native.py')


def install_full_source():
    package=Path(RESULT['migration']['package'])
    data=ROOT/'installed-data'
    target=Storage(data)
    target.import_package(package)
    description=target.describe()
    target.close()
    legacy=ROOT/'legacy/草稿箱.html'
    legacy.parent.mkdir()
    legacy.write_bytes((PROJECT/'src/index.html').read_bytes())
    # Current installation gate requires evidence that an exported legacy
    # entry remains frozen. Build all such evidence only in this fixture.
    token='independent-install-'+ROOT.name
    with zipfile.ZipFile(package) as archive:
        entries={name:archive.read(name) for name in archive.namelist()}
    manifest=json.loads(entries['manifest.json'])
    manifest['export']={'token':token}
    entries['manifest.json']=json.dumps(manifest,ensure_ascii=False).encode('utf-8')
    frozen_package=ROOT/'frozen-install-package.zip'
    with zipfile.ZipFile(frozen_package,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,content in entries.items():archive.writestr(name,content)
    package=frozen_package
    migration_module=load_module('independent_install_migration',PROJECT/'src/native/migration.py')
    original_backup=ROOT/'original-legacy.html'
    original_backup.write_bytes(legacy.read_bytes())
    legacy.write_bytes(migration_module.make_retired_html(legacy.read_text(encoding='utf-8'),token).encode('utf-8'))
    freeze=ROOT/'legacy-freeze.json'
    INSTALLER.write_json(freeze,{'schema':'draftbox-legacy-freeze-v1','token':token,
      'legacy_html':str(legacy),'original_backup':str(original_backup),
      'original_html_sha256':INSTALLER.digest(original_backup),'retired_html_sha256':INSTALLER.digest(legacy),
      'package_path':str(package),'package_sha256':INSTALLER.digest(package)})
    protocol=ROOT/'isolated-protocol.json'
    protocol.write_text('{"isolated":"unchanged"}',encoding='utf-8')
    shortcuts=ROOT/'isolated-shortcuts'
    original={}
    for name,path in integration.shortcut_paths(shortcuts).items():
        integration.write_shortcut(path,Path(sys.executable).with_name('pythonw.exe'),ROOT/'legacy.pyw',ROOT/'old-data',PROJECT/'src/native/app.ico')
        original[name]=path.read_bytes()
    report=ROOT/'isolated-migration-report.json'
    INSTALLER.write_json(report,{'schema':'draftbox-native-migration-report-v1','status':'verified','data_dir':str(data),
      'package_path':str(package),'package_sha256':INSTALLER.digest(package),'description':description,'cutover_ready':True,
      'source':{'token':token,'html_sha256':INSTALLER.digest(original_backup),'backup':str(original_backup),
        'frozen':True,'export_succeeded':True,'retired_html_sha256':INSTALLER.digest(legacy),
        'freeze_path':str(freeze),'freeze_sha256':INSTALLER.digest(freeze)}})
    args=INSTALLER.parser().parse_args(['--source-dir',str(PROJECT/'src/native'),'--install-dir',str(ROOT/'program/native'),
      '--data-dir',str(data),'--migration-report',str(report),'--legacy-html',str(legacy),'--legacy-profile',str(ROOT/'isolated-profile'),
      '--shortcuts-root',str(shortcuts),'--protocol-state-file',str(protocol),'--backup-dir',str(ROOT/'install-backup'),'--no-launch'])
    installed=INSTALLER.install(args)
    RESULT['installation']={'result':installed,'data':str(data),'shortcuts':str(shortcuts),'original':{n:hashlib.sha256(b).hexdigest() for n,b in original.items()}}
    assert installed['status']=='installed'
    installed_module=load_module('independent_installed_ui',args.install_dir/'ui.py')
    icon_results=[]
    for source in sorted((PROJECT/'src/native/icons').glob('*.svg')):
        destination=args.install_dir/'icons'/source.name
        assert destination.is_file(),source.name
        assert INSTALLER.digest(source)==INSTALLER.digest(destination),source.name
        original=QtGui.QIcon(str(source)).pixmap(24,24).toImage().convertToFormat(QtGui.QImage.Format.Format_RGBA8888)
        copied=installed_module.icon(source.stem).pixmap(24,24).toImage().convertToFormat(QtGui.QImage.Format.Format_RGBA8888)
        assert not copied.isNull() and copied==original,source.name
        assert any(copied.pixelColor(x,y).alpha()>0 for x in range(copied.width()) for y in range(copied.height())),source.name
        icon_results.append(source.name)
    RESULT['installation']['svg_copied_hash_pixel_equal']=icon_results
    installed_store=Storage(ROOT/'installed-ui-data')
    installed_window=installed_module.NativeWindow(installed_store,test_mode=True)
    installed_window.show();settle()
    assert installed_window.grab().save(str(ROOT/'installed-ui.png'))
    installed_window.close();settle(lambda:not installed_window.isVisible());installed_store.close()
    missing=[str(p.relative_to(PROJECT/'src/native')) for p in (PROJECT/'src/native/icons').glob('*.svg') if not (args.install_dir/p.relative_to(PROJECT/'src/native')).is_file()]
    RESULT['installation']['missing_assets']=missing
    for path in integration.shortcut_paths(shortcuts).values():
        info=integration.read_shortcut(path)
        assert info['app_id']==integration.APP_ID
        assert Path(info['target'])==args.pythonw.resolve()
        assert str(args.install_dir/'app.pyw') in info['arguments']
    smoke=subprocess.run([sys.executable,str(args.install_dir/'app.pyw'),'--smoke-test','--data-dir',str(ROOT/'installed-smoke'),'--output',str(ROOT/'installed-smoke.json')],
      capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    (ROOT/'installed-smoke.stderr.txt').write_text(smoke.stderr,encoding='utf-8')
    assert smoke.returncode==0,smoke.stderr
    assert not json.loads((ROOT/'installed-smoke.json').read_text(encoding='utf-8'))['browser_modules']
    # Installed UI must have the same icon resource availability as source.
    assert not missing, {'missing_svg_assets':missing,'install_dir':str(args.install_dir)}
    return {'full_source_smoke_exit':smoke.returncode,'three_isolated_links_identity':True}


check('complete-source-isolated-install',install_full_source)


def rollback():
    data=Path(RESULT['installation']['data'])
    store=Storage(data)
    state=store.state
    state['categories'][0]['name']='隔离安装后新编辑'
    store.save(state)
    description=store.describe()
    store.close()
    rolled=ROLLBACK.rollback(ROOT/'install-backup')
    RESULT['installation']['rollback']=rolled
    assert rolled['status']=='rolled_back_read_only' and rolled['edited_since_install']
    assert not rolled['legacy_write_enabled']
    assert Path(rolled['native_backup']).is_file()
    restored=Storage(data)
    assert restored.describe()==description and restored.state==state
    restored.close()
    for name,path in integration.shortcut_paths(Path(RESULT['installation']['shortcuts'])).items():
        assert hashlib.sha256(path.read_bytes()).hexdigest()==RESULT['installation']['original'][name]
    assert '"mode": "retired"' in (ROOT/'legacy/草稿箱.html').read_text(encoding='utf-8')
    return {'new_edit_preserved':True,'three_link_bytes_restored':True,'legacy_read_only':True}


check('isolated-install-rollback-preserves-new-edit',rollback)

# A real close path is checked above. Bound the cleanup wait independently.
for dialog in list(WINDOW._dialogs): dialog.reject()
WINDOW.close()
try: settle(lambda:not WINDOW.isVisible() and WINDOW._job is None,seconds=12)
except Exception as exc: RESULT['cleanup_error']=str(exc)
if WINDOW._job is None: STORE.close()
RESULT['finished']=time.strftime('%Y-%m-%d %H:%M:%S')
(ROOT/'result.json').write_text(json.dumps(RESULT,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'root':str(ROOT),'passed':sum(r['status']=='passed' for r in RESULT['results']),
                  'failed':[r['name'] for r in RESULT['results'] if r['status']=='failed']},ensure_ascii=False),flush=True)
sys.exit(1 if any(r['status']=='failed' for r in RESULT['results']) else 0)
