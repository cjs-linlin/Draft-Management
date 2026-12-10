"""Serve the real offscreen Qt fixture to ego-browser, without recreating its UI.

Run: python -X utf8 tests/native/run_interaction_mirror.py
Read output/interaction-feedback/mirror.json for its loopback URL. The page is
only a live window.grab image plus transparent semantic hit targets. Browser
pointer/input events are queued to Qt's GUI thread and delivered with QtTest
or QInputMethodEvent. It never sends input to the desktop or opens user data.

GET /state and /frame.png expose actual widgets and real rendered pixels.
POST /event: {type: move|down|up|text|key, x, y, target, text, key}.
POST /command: {command: home|settings|resize|shutdown, section, width,height}.
All data is an AIIntegration TemporaryDirectory with FakeClient; shutdown
closes the fixture and removes the temporary data.
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import queue
import threading
import time
from shiboken6 import isValid

import test_ai_integration as f


HTML=r'''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>草稿箱原生交互实测镜像</title><style>
html,body{margin:0;padding:0;background:#f5f6f8;overflow:auto}
#native-stage{position:relative;margin:0;overflow:hidden}
#native-frame{position:absolute;inset:0;display:block;pointer-events:none}
.native-target{position:absolute;box-sizing:border-box;margin:0;padding:0;border:0;
 background:transparent!important;color:transparent!important;outline:none!important;
 box-shadow:none!important;opacity:0;cursor:pointer;z-index:2;white-space:nowrap}
input.native-target{cursor:text;font-size:13px}
</style><div id="native-stage" aria-label="真实Qt离屏画面">
<img id="native-frame" alt="草稿箱真实Qt运行画面"></div><script>
const stage=document.querySelector('#native-stage'),frame=document.querySelector('#native-frame');
const nodes=new Map();let lastState=null,events=Promise.resolve(),lastMove=0;
function send(path,payload){return fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}).then(r=>r.json());}
function emit(payload){events=events.then(()=>send('/event',payload));return events;}
function point(event){const rect=stage.getBoundingClientRect();return{x:Math.round(event.clientX-rect.left),y:Math.round(event.clientY-rect.top)};}
stage.addEventListener('pointermove',event=>{if(performance.now()-lastMove<20)return;lastMove=performance.now();emit({type:'move',...point(event)});});
stage.addEventListener('pointerdown',event=>{if(event.button!==0)return;emit({type:'down',...point(event)});if(event.target.tagName!=='INPUT')event.preventDefault();});
stage.addEventListener('pointerup',event=>{if(event.button===0)emit({type:'up',...point(event)});});
stage.addEventListener('pointerleave',()=>emit({type:'move',x:-1,y:-1}));
stage.addEventListener('keydown',event=>{
 const target=event.target.dataset.native;
 if(event.target.tagName==='INPUT'&&!['Enter','Escape','Tab','ArrowDown','ArrowUp'].includes(event.key))return;
 event.preventDefault();emit({type:'key',target,key:event.key});
});
stage.addEventListener('input',event=>{if(event.target.tagName==='INPUT')emit({type:'text',target:event.target.dataset.native,text:event.target.value});});
function update(state){
 lastState=state;window.nativeState=state;
 stage.style.width=state.width+'px';stage.style.height=state.height+'px';
 frame.width=state.width;frame.height=state.height;
 const keep=new Set();
 for(const target of state.targets){
  keep.add(target.id);let node=nodes.get(target.id);
  if(!node){node=document.createElement(target.kind==='input'?'input':'button');node.className='native-target';node.dataset.native=target.id;
   if(target.kind!=='input')node.type='button';stage.appendChild(node);nodes.set(target.id,node);}
  node.setAttribute('aria-label',target.label||target.id);node.setAttribute('aria-disabled',String(!target.enabled));
  node.style.cursor=target.enabled?(target.kind==='input'?'text':'pointer'):'not-allowed';
  const [x,y,w,h]=target.rect;Object.assign(node.style,{left:x+'px',top:y+'px',width:w+'px',height:h+'px'});
  if(target.kind==='input'&&document.activeElement!==node)node.value=target.text||'';
 }
 for(const [id,node] of nodes)if(!keep.has(id)){node.remove();nodes.delete(id);}
}
async function poll(){try{
 const response=await fetch('/state',{cache:'no-store'});update(await response.json());
 frame.src='/frame.png?t='+Date.now();
}catch(error){window.mirrorError=String(error);}setTimeout(poll,80);}
window.nativeCommand=payload=>events.then(()=>send('/command',payload));
window.nativeEvent=payload=>emit(payload);poll();
</script></html>'''


class Mirror:
    def __init__(self):
        self.case=f.AIIntegration('test_save_settings_naming_and_restart')
        self.case.setUp()
        self.window=self.case.window
        f.QtGui.QFontDatabase.addApplicationFont('C:/Windows/Fonts/msyhbd.ttc')
        self.window.resize(1440,900)
        categories=self.window.state['categories']
        categories[0]['name']='内容创作'
        categories[1]['name']='灵感收集'
        self.window.state['activeCategory']=categories[0]['id']
        page=self.window.current_page()
        page['text']=[{'id':f'mirror-text-{i}','text':text,'created':123+i} for i,text in enumerate((
            '先讲清楚问题，再给出方案。\n一页一个结论，配合关键证据。',
            '从真实需求出发，减少无效修饰。\n补充说明、素材来源与后续安排。',
            '保留主体清晰，减少装饰，给图文留出呼吸空间。'))]
        self.window.render()
        self.window.add_blob(self.case.original,'产品参考.png','image/png')
        f.settle()
        self.requests=queue.Queue()
        self.lock=threading.Lock()
        self.frame=b''
        self.state={}
        self.targets={}
        self.hovered=None
        self.pressed=None
        self.timer=f.QtCore.QTimer()
        self.timer.setInterval(10)
        self.timer.timeout.connect(self.tick)
        self.last_render=0.
        self.render()
        self.timer.start()

    def widget_rect(self,widget):
        origin=widget.mapToGlobal(f.QtCore.QPoint())-self.window.mapToGlobal(f.QtCore.QPoint())
        return f.QtCore.QRect(origin,widget.size())

    def collect(self):
        result=[]
        self.targets={}
        modal=f.QtWidgets.QApplication.activeModalWidget()
        # Full-page settings are embedded widgets; only their child Modal is
        # a separate active modal window, so it must own all hit targets.
        if modal is self.window:
            modal=None
        def add(key,widget,rect=None,kind='button',label=None):
            if widget is None or not widget.isVisible():return
            rect=rect or self.widget_rect(widget)
            rect=rect.intersected(self.window.rect())
            if rect.isEmpty():return
            motion=getattr(widget,'feedback',None)
            entry={'id':key,'rect':list(rect.getRect()),'enabled':widget.isEnabled(),
                   'label':label or widget.accessibleName() or (widget.text() if hasattr(widget,'text') else key),
                   'kind':kind,'motion':float(getattr(motion,'value',0.)),
                   'tooltip':widget.toolTip()}
            if kind=='input':entry['text']=widget.text()
            result.append(entry);self.targets[key]=(widget,rect)
        settings=getattr(self.window,'_settings_dialog',None)
        if settings is not None and not getattr(settings,'_alive',False):settings=None
        if modal is not None and modal.isVisible():
            field=modal.findChild(f.QtWidgets.QLineEdit)
            if field:add('add-name',field,kind='input',label='风格名称')
            for control in modal.findChildren(f.QtWidgets.QPushButton):
                if control.text()=='新增':add('add-confirm',control)
                elif control.text()=='取消':add('add-cancel',control)
        elif settings is not None and settings.isVisible():
            for key,control in settings.navigation.items():add('nav-'+key,control)
            add('settings-save',settings.save_button)
            add('settings-back',settings.back_button)
            if settings.stack.currentIndex()==2:
                add('style-add',settings.add_style_button)
                add('style-delete',settings.delete_style_button)
                view=settings.style_list
                for i in range(view.count()):
                    item=view.item(i)
                    local=view.visualItemRect(item).intersected(view.viewport().rect())
                    if local.isEmpty():continue
                    origin=view.viewport().mapToGlobal(local.topLeft())-self.window.mapToGlobal(f.QtCore.QPoint())
                    key='style-none' if item.data(f.QtCore.Qt.ItemDataRole.UserRole)=='none' else f'style-{i}'
                    add(key,view.viewport(),f.QtCore.QRect(origin,local.size()),label=item.text())
                    delegate=view.itemDelegate()
                    index=f.QtCore.QPersistentModelIndex(view.model().index(i,0))
                    result[-1]['motion']=float(getattr(delegate,'rows',{}).get(index,[0.])[0])
            for key,control in (('platform',settings.provider_selector),('naming',settings.naming)):
                if control.isVisible():add('select-'+key,control)
        else:
            for i,control in enumerate(self.window.category_canvas.findChildren(f.QtWidgets.QPushButton,'categoryName')):
                add(f'category-{i}',control)
            add('settings-entry',self.window.settings_button)
            for i,card in enumerate(self.window.text_cards):
                add(f'text-card-{i}',card)
            for i,card in enumerate(self.window.media_cards):
                add(f'media-card-{i}',card)
        state={'width':self.window.width(),'height':self.window.height(),'targets':result,
               'page':'settings' if settings is not None and settings.isVisible() else 'home',
               'modal':bool(modal is not None and modal.isVisible()),
               'activeCategory':self.window.current_category()['name']}
        if settings is not None and settings.isVisible():
            state.update(section=tuple(settings.navigation)[settings.stack.currentIndex()],
                         scrollMax=settings.content_scroll.verticalScrollBar().maximum(),
                         listScrollMax=settings.style_list.verticalScrollBar().maximum(),
                         styleCount=settings.style_list.count(),selectedStyle=settings._style_id,
                         editor=list(self.widget_rect(settings.style_editor).getRect()),
                         add=list(self.widget_rect(settings.add_style_button).getRect()),
                         delete=list(self.widget_rect(settings.delete_style_button).getRect()),
                         deleteEnabled=settings.delete_style_button.isEnabled(),
                         styleNames=[item['name'] for item in settings.styles])
        return state

    def render(self):
        shot=self.window.grab()
        painter=f.QtGui.QPainter(shot)
        extra=[]
        modal=f.QtWidgets.QApplication.activeModalWidget()
        if modal is not None and modal is not self.window and modal.isVisible():extra.append(modal)
        popup=f.QtWidgets.QApplication.activePopupWidget()
        if popup is not None and popup is not self.window and popup.isVisible():extra.append(popup)
        for widget in extra:
            offset=widget.mapToGlobal(f.QtCore.QPoint())-self.window.mapToGlobal(f.QtCore.QPoint())
            painter.drawPixmap(offset,widget.grab())
        painter.end()
        data=f.QtCore.QByteArray()
        stream=f.QtCore.QBuffer(data)
        stream.open(f.QtCore.QIODevice.OpenModeFlag.WriteOnly)
        shot.save(stream,'PNG')
        state=self.collect()
        with self.lock:self.frame=bytes(data);self.state=state

    def hit(self,point):
        modal=f.QtWidgets.QApplication.activeModalWidget()
        popup=f.QtWidgets.QApplication.activePopupWidget()
        root=popup or modal or self.window
        local=root.mapFromGlobal(self.window.mapToGlobal(point))
        return root.childAt(local) or root

    def event(self,data):
        if self.hovered is not None and not isValid(self.hovered):self.hovered=None
        if self.pressed is not None and not isValid(self.pressed):self.pressed=None
        kind=data.get('type')
        point=f.QtCore.QPoint(int(data.get('x',0)),int(data.get('y',0)))
        entry=self.targets.get(data.get('target',''))
        widget=entry[0] if entry else None
        if kind in ('move','down','up'):
            if point.x()<0 or point.y()<0:
                if self.hovered:
                    f.QtWidgets.QApplication.sendEvent(self.hovered,f.QtCore.QEvent(f.QtCore.QEvent.Type.Leave))
                self.hovered=None
                return
            widget=self.hit(point)
            if self.hovered is not widget:
                if self.hovered:
                    f.QtWidgets.QApplication.sendEvent(self.hovered,f.QtCore.QEvent(f.QtCore.QEvent.Type.Leave))
                self.hovered=widget
                local=widget.mapFromGlobal(self.window.mapToGlobal(point))
                enter=f.QtGui.QEnterEvent(f.QtCore.QPointF(local),f.QtCore.QPointF(local),
                                         f.QtCore.QPointF(self.window.mapToGlobal(point)))
                f.QtWidgets.QApplication.sendEvent(widget,enter)
            local=widget.mapFromGlobal(self.window.mapToGlobal(point))
            if kind=='move':f.QtTest.QTest.mouseMove(widget,local)
            elif kind=='down':
                self.pressed=widget
                f.QtTest.QTest.mousePress(widget,f.QtCore.Qt.MouseButton.LeftButton,pos=local)
            else:
                recipient=self.pressed or widget
                local=recipient.mapFromGlobal(self.window.mapToGlobal(point))
                f.QtTest.QTest.mouseRelease(recipient,f.QtCore.Qt.MouseButton.LeftButton,pos=local)
                self.pressed=None
        elif kind=='text':
            widget=widget or f.QtWidgets.QApplication.focusWidget()
            if not isinstance(widget,(f.QtWidgets.QLineEdit,f.QtWidgets.QTextEdit,f.QtWidgets.QPlainTextEdit)):
                raise ValueError('No editable target')
            widget.setFocus();widget.selectAll()
            event=f.QtGui.QInputMethodEvent()
            event.setCommitString(str(data.get('text','')))
            f.QtWidgets.QApplication.sendEvent(widget,event)
        elif kind=='key':
            widget=widget or f.QtWidgets.QApplication.focusWidget() or self.window
            keys={'Enter':f.QtCore.Qt.Key.Key_Return,'Escape':f.QtCore.Qt.Key.Key_Escape,
                  'Tab':f.QtCore.Qt.Key.Key_Tab,'Delete':f.QtCore.Qt.Key.Key_Delete,
                  'ArrowDown':f.QtCore.Qt.Key.Key_Down,'ArrowUp':f.QtCore.Qt.Key.Key_Up,
                  'ArrowLeft':f.QtCore.Qt.Key.Key_Left,'ArrowRight':f.QtCore.Qt.Key.Key_Right,
                  'Home':f.QtCore.Qt.Key.Key_Home,'End':f.QtCore.Qt.Key.Key_End,' ':f.QtCore.Qt.Key.Key_Space}
            key=data.get('key','')
            if key in keys:f.QtTest.QTest.keyClick(widget,keys[key])
            elif len(key)==1 and key.isascii():f.QtTest.QTest.keyClicks(widget,key)
            else:raise ValueError('Unsupported key')
        else:raise ValueError('Unsupported event')

    def command(self,data):
        command=data.get('command',data.get('type'))
        if command=='settings':self.window.show_settings(data.get('section','storage'))
        elif command=='home':
            modal=f.QtWidgets.QApplication.activeModalWidget()
            if modal and modal is not self.window:modal.reject()
            settings=getattr(self.window,'_settings_dialog',None)
            if settings and getattr(settings,'_alive',False):settings.reject()
        elif command=='resize':self.window.resize(max(540,min(2000,int(data['width']))),max(460,min(1400,int(data['height']))))
        elif command=='shutdown':f.QtCore.QTimer.singleShot(250,f.APP.quit)
        else:raise ValueError('Unsupported command')

    def tick(self):
        for _ in range(20):
            try:kind,data,ready,response=self.requests.get_nowait()
            except queue.Empty:break
            try:
                (self.event if kind=='event' else self.command)(data)
                response['ok']=True
            except Exception as error:response.update(ok=False,error=f'{type(error).__name__}: {error}')
            finally:ready.set()
        if time.monotonic()-self.last_render>.04:
            self.render();self.last_render=time.monotonic()

    def close(self):
        self.timer.stop()
        modal=f.QtWidgets.QApplication.activeModalWidget()
        if modal and modal is not self.window:modal.reject()
        self.case.tearDown()


def main():
    mirror=Mirror()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def respond(self,status,data,content_type='application/json'):
            if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode('utf-8')
            self.send_response(status);self.send_header('Content-Type',content_type)
            self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            try:self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError):pass
        def do_GET(self):
            path=self.path.split('?',1)[0]
            if path=='/':self.respond(200,HTML.encode('utf-8'),'text/html; charset=utf-8')
            elif path in ('/frame.png','/state'):
                with mirror.lock:data=mirror.frame if path=='/frame.png' else mirror.state
                self.respond(200,data,'image/png' if path=='/frame.png' else 'application/json')
            else:self.respond(404,{'error':'Not found'})
        def do_POST(self):
            if self.path not in ('/event','/command'):
                self.respond(404,{'error':'Not found'});return
            origin=self.headers.get('Origin')
            expected=f'http://127.0.0.1:{self.server.server_port}'
            if (origin and origin!=expected) or not self.headers.get('Content-Type','').startswith('application/json'):
                self.respond(403,{'error':'Local JSON requests only'});return
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<32768:raise ValueError('Invalid body size')
                data=json.loads(self.rfile.read(length))
                ready=threading.Event();response={}
                mirror.requests.put((self.path[1:],data,ready,response))
                if not ready.wait(5):self.respond(504,{'ok':False,'error':'Qt event timeout'});return
                self.respond(200 if response.get('ok') else 400,response)
            except Exception as error:self.respond(400,{'ok':False,'error':str(error)})
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=lambda:server.serve_forever(poll_interval=.1),daemon=True)
    thread.start()
    evidence=Path(__file__).resolve().parents[2]/'output/interaction-feedback'
    evidence.mkdir(parents=True,exist_ok=True)
    meta={'url':f'http://127.0.0.1:{server.server_port}','port':server.server_port,
          'source':'real offscreen Qt fixture','data':'new TemporaryDirectory; FakeClient',
          'desktop_input':False,'width':1440,'height':900}
    (evidence/'mirror.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(meta,ensure_ascii=False),flush=True)
    try:f.APP.exec()
    finally:
        server.shutdown();server.server_close();thread.join(timeout=1)
        mirror.close()


if __name__=='__main__':main()
