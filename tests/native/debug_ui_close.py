import os
os.environ['QT_QPA_PLATFORM']='offscreen'
from pathlib import Path
import sys,time,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src/native'))
from PySide6 import QtWidgets,QtGui
from storage import Storage
from ui import NativeWindow
app=QtWidgets.QApplication([])
QtGui.QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyh.ttc')
root=Path(tempfile.mkdtemp(prefix='debug-close-',dir=Path(__file__).parent))
s=Storage(root/'db'); bound=root/'folder';bound.mkdir();s.bind(bound)
w=NativeWindow(s,test_mode=True);w.show();app.processEvents()
image=QtGui.QImage(400,300,QtGui.QImage.Format.Format_RGB32);image.fill(QtGui.QColor('blue'));image.save(str(root/'test.png'))
w.add_files([root/'test.png',Path(__file__).resolve().parents[1]/'v5/sample.mp4'])
app.processEvents()
if w._job:
    w._job.result.connect(lambda value:print('RESULT',value.get('revision'),flush=True))
    w._job.finished.connect(lambda:print('FINISHED',flush=True))
print('before',s.revision,w._synced_revision,flush=True)
w.close()
for i in range(300):
    app.processEvents();time.sleep(.05)
    if i%20==0:print(i,w.isVisible(),s.revision,w._synced_revision,w._job is None,w._job.isRunning() if w._job else None,w._closing,w._closing_sync_failed,w.toast.text(),flush=True)
    if not w.isVisible() and w._job is None:break
print('end',flush=True)
if w._job:w._job.wait(10000)
w.thumbnails.stop();s.close()
