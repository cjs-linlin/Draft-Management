"""Launch the feature branch with explicit synthetic data; no live data copies."""
from pathlib import Path
import os
import subprocess
import sys


def main():
    project=Path(__file__).resolve().parents[1]
    source=project/'src/native'
    data=project/'output/ai-settings-preview/data'
    data.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(source))
    from PySide6 import QtCore,QtGui
    from storage import Storage
    lock=QtCore.QLockFile(str(data/'instance.lock'))
    lock.setStaleLockTime(0)
    if lock.tryLock(0):
        store=None
        try:
            store=Storage(data)
            if store.revision==0:
                state=store.state
                category=state['categories'][0]
                category['name']='图片试验'
                page=category['pages'][0]
                page['text']=[{'id':'preview-text-1','text':'图片美化与参考生图','created':1796716800000},
                              {'id':'preview-text-2','text':'功能预览使用独立数据目录。','created':1796716800000}]
                additions={}
                for index,(sky,hill) in enumerate((('#d7e7f0','#537b72'),('#e5dfeb','#7b6684')),1):
                    image=QtGui.QImage(960,640,QtGui.QImage.Format.Format_RGB32)
                    image.fill(QtGui.QColor(sky))
                    painter=QtGui.QPainter(image)
                    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
                    painter.setPen(QtCore.Qt.PenStyle.NoPen)
                    painter.setBrush(QtGui.QColor('#f9f2d9'))
                    painter.drawEllipse(660,80,130,130)
                    painter.setBrush(QtGui.QColor(hill))
                    painter.drawEllipse(-180,310,850,600)
                    painter.drawEllipse(360,230,870,700)
                    painter.end()
                    raw=QtCore.QByteArray();buffer=QtCore.QBuffer(raw)
                    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
                    image.save(buffer,'PNG')
                    key='preview-image-'+str(index)
                    additions[key]=bytes(raw)
                    page['media'].append({'id':key,'kind':'image','name':'示例图片-'+str(index)+'.png',
                        'title':'示例图片 '+str(index),'ext':'png','type':'image/png',
                        'size':len(raw),'created':1796716800000})
                store.save(state,additions)
        finally:
            if store:store.close()
            lock.unlock()
    # Existing preview receives normal single-instance activation.
    command=[str(Path(sys.executable).with_name('pythonw.exe')),str(source/'app.pyw'),
             '--data-dir',str(data),'--preview']
    subprocess.Popen(command,cwd=source,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        creationflags=subprocess.DETACHED_PROCESS|subprocess.CREATE_NEW_PROCESS_GROUP)


if __name__=='__main__':
    main()
