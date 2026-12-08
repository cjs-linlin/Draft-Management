"""Normal app entry geometry on offscreen screen; shell metadata is substituted."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time

os.environ['QT_QPA_PLATFORM']='offscreen'
PROJECT=Path(__file__).resolve().parents[2]


if '--child' in sys.argv:
    root=Path(sys.argv[sys.argv.index('--child')+1])
    cycle=int(sys.argv[-1])
    data=root/'data'
    had_geometry=(data/'window.ini').exists()
    sys.path.insert(0,str(PROJECT/'src/native'))
    from PySide6 import QtCore
    import ui
    import windows_integration
    windows_integration.configure_window=lambda *args,**kwargs:None
    real_show=ui.NativeWindow.show
    def observed_show(window):
        real_show(window)
        def capture():
            area=window.screen().availableGeometry()
            frame=window.frameGeometry()
            info={'cycle':cycle,'had_geometry':had_geometry,'screen':[area.width(),area.height()],
              'window':[window.width(),window.height()],'frame':[frame.x(),frame.y(),frame.width(),frame.height()],
              'fits':area.contains(frame),'qpa':os.environ['QT_QPA_PLATFORM'],
              'expected_initial':[min(1280,max(540,area.width()-24)),min(820,max(460,area.height()-48))],
              'substituted':'configure_window only; no HWND/taskbar metadata claim'}
            info['initial_size_matches']=info['window']==info['expected_initial']
            window.grab().save(str(root/f'fit-{cycle}.png'))
            (root/f'fit-{cycle}.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
            window.close()
        QtCore.QTimer.singleShot(500,capture)
    ui.NativeWindow.show=observed_show
    sys.argv=[str(PROJECT/'src/native/app.pyw'),'--data-dir',str(data)]
    runpy.run_path(str(PROJECT/'src/native/app.pyw'),run_name='__main__')
else:
    root=Path(__file__).parent/('independent-screen-fit-'+time.strftime('%Y%m%d-%H%M%S'))
    root.mkdir()
    results=[]
    for n in range(2):
        p=subprocess.run([sys.executable,'-X','utf8',str(Path(__file__).resolve()),'--child',str(root),str(n)],capture_output=True,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW)
        (root/f'stderr-{n}.txt').write_bytes(p.stderr)
        assert p.returncode==0,(p.returncode,p.stderr)
        assert not p.stderr,p.stderr
        info=json.loads((root/f'fit-{n}.json').read_text(encoding='utf-8'))
        assert info['fits'] and info['initial_size_matches'],info
        assert info['had_geometry']==bool(n),info
        results.append(info)
    (root/'result.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'root':str(root),'results':results},ensure_ascii=False),flush=True)
