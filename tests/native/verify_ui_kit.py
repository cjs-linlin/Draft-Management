"""Screenshot the real native UI using a fresh synthetic library, never preview data."""
import argparse
import json
import os
from pathlib import Path
import runpy
import tempfile

import test_ai_integration as fixture

PROJECT=Path(__file__).resolve().parents[2]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    fixture.QtGui.QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyhbd.ttc')
    prepare=runpy.run_path(str(PROJECT/'build/run-ui-preview.pyw'))['prepare_preview']
    with tempfile.TemporaryDirectory(prefix='draftbox-kit-visual-') as directory:
        data=Path(directory)/'data';prepare(data)
        store=fixture.Storage(data)
        window=fixture.NativeWindow(store,test_mode=True)
        window._image_client=fixture.FakeClient(window)
        window.resize(1440,900);window.show();fixture.settle()
        metadata={'scale':os.environ.get('QT_SCALE_FACTOR','1'),'devicePixelRatio':window.devicePixelRatioF(),'logicalSize':[window.width(),window.height()],'controls':{}}
        try:
            assert window.grab().save(str(args.out/'workbench.png'))
            for section in ('storage','ai','styles','general'):
                dialog=window.show_settings(section);fixture.settle()
                active_field={'storage':dialog.root_path,'ai':dialog.api_key,'styles':dialog.style_name,'general':dialog.naming}[section]
                metadata['controls'][section]={'navigationHeight':dialog.navigation[section].height(),'inputHeight':active_field.height(),'headerFont':dialog.title.font().pixelSize(),'headerWeight':int(dialog.title.font().weight())}
                assert window.grab().save(str(args.out/f'{section}.png'))
                if section=='styles':
                    dialog.add_style_button.click();fixture.settle()
                    modal=dialog._new_style_dialog
                    assert modal.grab().save(str(args.out/'new-style-modal.png'))
                    modal.reject();fixture.settle()
                dialog.reject();fixture.settle()
            page=window.current_page()
            text=window.preview_text(page,page['text'][0]);fixture.settle()
            assert text.grab().save(str(args.out/'text-modal.png'))
            text.reject();fixture.settle()
            image=window.preview_media(page,page['media'][0]);fixture.settle()
            assert window.grab().save(str(args.out/'image.png'))
            image.reject();fixture.settle()
        finally:
            for dialog in list(window._dialogs):dialog.reject()
            window.close();fixture.settle(lambda:window._job is None and not window.isVisible())
            store.close()
        (args.out/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(metadata,ensure_ascii=False))


if __name__=='__main__':main()
