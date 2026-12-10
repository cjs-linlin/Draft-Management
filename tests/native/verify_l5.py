"""Capture real L5 widgets and their top-level popups with synthetic data."""
import argparse,json
from pathlib import Path
import test_ai_integration as f


def capture(window,path,popup=None):
    shot=window.grab()
    if popup is not None:
        # A Qt Popup is a separate native window. Composite its real grab at
        # its real window coordinates; no UI elements are drawn or recreated.
        painter=f.QtGui.QPainter(shot)
        painter.drawPixmap(popup.mapToGlobal(f.QtCore.QPoint())-window.mapToGlobal(f.QtCore.QPoint()),popup.grab())
        painter.end()
    assert shot.save(str(path))


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--width',type=int,default=1440);parser.add_argument('--height',type=int,default=900)
    args=parser.parse_args();args.out.mkdir(parents=True,exist_ok=True)
    f.QtGui.QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyhbd.ttc')
    case=f.AIIntegration('test_save_settings_naming_and_restart');case.setUp()
    results=[]
    try:
        case.window.resize(args.width,args.height);f.settle()
        dialog=case.window.show_settings();f.settle()
        for index,key in enumerate(dialog.navigation):
            dialog.navigation[key].click();f.settle()
            header=dialog.section_header
            groups=dialog.form_groups[key]
            results.append({'tab':key,'window':[args.width,args.height],'headerHeight':header.height(),
                            'headerMargins':header.layout().getContentsMargins(),
                            'bodyMargins':dialog.page_layouts[index][0].getContentsMargins(),
                            'groupGeometry':[group.geometry().getRect() for group in groups],
                            'navigationHeight':dialog.navigation[key].height(),'title':header.title.text(),
                            'subtitle':header.subtitle.text(),'controlHeight':dialog.naming.height() if key=='general' else None})
            capture(case.window,args.out/f'native-{key}.png')
            if key in ('ai','general'):
                combo=dialog.provider_selector if key=='ai' else dialog.naming
                dialog._ensure_visible(combo);f.settle();combo.showPopup();f.settle()
                popup=combo.view().window()
                results[-1]['popup']={'height':popup.height(),'width':popup.width(),'rows':[combo.view().sizeHintForRow(i) for i in range(combo.count())]}
                capture(case.window,args.out/f'native-{key}-popup.png',popup)
                popup.grab().save(str(args.out/f'native-{key}-popup-window.png'))
                combo.hidePopup()
            if args.height<600:
                dialog.content_scroll.verticalScrollBar().setValue(dialog.content_scroll.verticalScrollBar().maximum());f.settle()
                capture(case.window,args.out/f'native-{key}-bottom.png')
        dialog.reject();f.settle()
    finally:case.tearDown()
    (args.out/'native-metrics.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(results,ensure_ascii=False))


if __name__=='__main__':main()
