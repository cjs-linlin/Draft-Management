from test_ui_flow import *
import faulthandler
case=NativeUIFlow('test_desktop_narrow_and_copy_folder')
case.setUp()
case.test_desktop_narrow_and_copy_folder()
w=case.window;s=case.store
print('before-close',s.revision,w._synced_revision,w._job is None,flush=True)
w.close()
faulthandler.dump_traceback_later(12,repeat=False)
for i in range(400):
    APP.processEvents();time.sleep(.05)
    if i%20==0: print(i,w.isVisible(),s.revision,w._synced_revision,w._job is None,w._job.isRunning() if w._job else None,w._closing,w._closing_sync_failed,w.toast.text(),flush=True)
    if not w.isVisible() and w._job is None:break
faulthandler.cancel_dump_traceback_later()
print('done',flush=True)
if w._job:w._job.wait(10000)
w.thumbnails.stop();s.close()
