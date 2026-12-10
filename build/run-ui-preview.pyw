"""Prepare a separate UI preview, preserving any subsequent preview edits."""
from pathlib import Path
import json
import mimetypes
import os
import subprocess
import sys

PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT / 'src/native'
DATA = PROJECT / 'output/ui-iteration-preview/data'


def prepare_preview(data=DATA):
    sys.path.insert(0, str(SOURCE))
    from PySide6 import QtCore
    from storage import Storage
    data = Path(data)
    data.mkdir(parents=True, exist_ok=True)
    lock = QtCore.QLockFile(str(data / 'instance.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        return
    store = None
    try:
        store = Storage(data)
        if store.revision != 0:
            return
        state = store.state
        state['categories'][0]['name'] = '内容创作'
        state['categories'][1]['name'] = '灵感收集'
        state['categories'] = state['categories'][:2]
        page = state['categories'][0]['pages'][0]
        notes = [
            '先讲清楚问题，再给出方案。一页一个结论，配合关键证据逐步展开。\n从真实需求出发，减少无效修饰，让图文结构服务于信息表达。',
            '收集素材：高清图片、参考方案、拍摄提纲。\n把零散的灵感放在一起，方便随时整理。',
            '画面建议：保持主体清晰，减少装饰，给图文留出呼吸空间。',
            '选题方向：生活中的细节，值得记录的片刻，以及让表达更清楚的方法。',
            '文字节奏：短句优先，用具体事实说明观点。\n让读者顺着信息自然往下看。',
            '参考整理：记录素材来源和用途，保留后续可以复用的线索。',
            '制作清单：完成文案、整理图片、检查顺序，再看一次整体效果。',
            '最后检查：信息是否完整，文字是否清晰，重点是否容易看见。',
        ]
        page['text'] = [{'id': f'ui-preview-note-{i}', 'text': text, 'created': 1796860800000 + i}
                        for i, text in enumerate(notes)]
        additions = {}
        assets = PROJECT / 'design/ui-preview-assets'
        names = [('sample-product.jpg', '产品参考'), ('sample-layout.jpg', '版式参考'), ('sample-scene.jpg', '场景参考')]
        for i in range(9):
            if i in (3, 7):
                name = '内容提纲.md' if i == 3 else '素材说明.txt'
                raw = ('# 内容提纲\n\n先确定主题，再整理文字与图片。\n' if i == 3 else '记录素材来源、使用场景与后续安排。\n').encode('utf-8')
                kind, title = 'document', Path(name).stem
            else:
                filename, title = names[i % len(names)]
                raw = (assets / filename).read_bytes()
                name, kind = title + '.jpg', 'image'
            key = f'ui-preview-material-{i}'
            additions[key] = raw
            page['media'].append({'id': key, 'name': name, 'title': title, 'kind': kind,
                                  'type': mimetypes.guess_type(name)[0] or 'application/octet-stream',
                                  'ext': Path(name).suffix[1:], 'size': len(raw), 'created': 1796860800000 + i})
        store.save(state, additions)
    finally:
        if store is not None:
            store.close()
        lock.unlock()


def main():
    prepare_preview()
    if '--prepare-only' in sys.argv:
        return
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    process = subprocess.Popen([str(pythonw), str(SOURCE / 'app.pyw'), '--data-dir', str(DATA), '--preview'],
                               cwd=SOURCE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL,
                               creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    (DATA.parent / 'launch.json').write_text(json.dumps({'pid': process.pid, 'data_dir': str(DATA)}, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
