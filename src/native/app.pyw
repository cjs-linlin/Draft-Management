"""草稿箱原生启动入口；使用本机pythonw运行，不承载网页。"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
import tempfile


def arguments():
    parser = argparse.ArgumentParser(description='草稿箱原生桌面应用')
    parser.add_argument('--data-dir', type=Path, default=Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'DraftBoxDesktop' / 'Native')
    parser.add_argument('--quit', action='store_true')
    parser.add_argument('--verify-install', action='store_true')
    parser.add_argument('--smoke-test', action='store_true')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--preview', action='store_true', help='使用明确隔离目录的功能预览')
    return parser.parse_args()


def main():
    args = arguments()
    if args.smoke_test or args.verify_install:
        os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    from PySide6 import QtCore, QtGui, QtNetwork, QtWidgets
    from storage import Storage
    from ui import NativeWindow
    import windows_integration as windows

    temporary = tempfile.TemporaryDirectory(prefix='draftbox-native-check-') if args.verify_install else None
    data_dir = Path(temporary.name) if temporary else args.data_dir.resolve()
    production_data=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'DraftBoxDesktop/Native'
    if args.preview and data_dir==production_data.resolve():
        raise SystemExit('功能预览必须使用独立数据目录')
    data_dir.mkdir(parents=True, exist_ok=True)
    app_id = getattr(windows, 'APP_ID', 'DraftBox.Native.Desktop')
    if args.preview:
        app_id='DraftBox.Native.Preview'
        windows.APP_ID=app_id
    if sys.platform == 'win32':
        windows.set_app_id()
    application = QtWidgets.QApplication([])
    application.setApplicationName('草稿箱')
    application.setOrganizationName('DraftBox')
    application.setApplicationDisplayName('草稿箱')
    font_directory = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    for filename in ('msyh.ttc', 'msyhbd.ttc'):
        font = font_directory / filename
        if font.exists():
            QtGui.QFontDatabase.addApplicationFont(str(font))
    application.setFont(QtGui.QFont('Microsoft YaHei', 10))
    server_name = 'DraftBoxNative-' + hashlib.sha256(str(data_dir).casefold().encode()).hexdigest()[:20]
    if args.quit:
        socket = QtNetwork.QLocalSocket()
        socket.connectToServer(server_name)
        if socket.waitForConnected(2000):
            socket.write(b'close')
            socket.waitForBytesWritten(2000)
            socket.disconnectFromServer()
            return 0
        return 1
    lock = QtCore.QLockFile(str(data_dir / 'instance.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        socket = QtNetwork.QLocalSocket()
        socket.connectToServer(server_name)
        if socket.waitForConnected(2000):
            socket.write(b'activate')
            socket.waitForBytesWritten(2000)
            socket.disconnectFromServer()
            return 0
        return 2
    logger = logging.getLogger('draftbox-native')
    logger.setLevel(logging.INFO)
    handler = RotatingFileHandler(data_dir / 'native.log', maxBytes=2*1024*1024, backupCount=2, encoding='utf-8')
    logger.addHandler(handler)
    store = None
    try:
        store = Storage(data_dir)
        window = NativeWindow(store, test_mode=args.smoke_test or args.verify_install)
        if args.preview:
            window.setWindowTitle('草稿箱 · 功能预览')
    except Exception as error:
        logger.exception('Native startup failed')
        if store is not None:
            store.close()
        if args.smoke_test or args.verify_install:
            if args.output:
                args.output.parent.mkdir(parents=True,exist_ok=True)
                args.output.write_text(json.dumps({'status':'failed','error_type':type(error).__name__}),encoding='utf-8')
            lock.unlock()
            if temporary:
                temporary.cleanup()
            return 1
        fallback = QtWidgets.QWidget()
        fallback.setWindowTitle('草稿箱')
        fallback.setWindowIcon(QtGui.QIcon(str(Path(__file__).parent/'app.ico')))
        fallback.setStyleSheet('QWidget{background:#f7f9fc;color:#1d2c43;font-family:"Microsoft YaHei";font-size:14px} QPushButton{background:white;border:1px solid #dce3ed;border-radius:8px;padding:8px 18px}')
        panel = QtWidgets.QVBoxLayout(fallback)
        panel.setContentsMargins(28,28,28,28)
        panel.setSpacing(20)
        label = QtWidgets.QLabel('草稿未能载入，原数据已保留。')
        label.setWordWrap(True)
        panel.addWidget(label)
        close_button = QtWidgets.QPushButton('退出')
        close_button.clicked.connect(application.quit)
        panel.addWidget(close_button)
        fallback.resize(390,160)
        fallback.show()
        application.aboutToQuit.connect(lock.unlock)
        return application.exec()
    preferences = QtCore.QSettings(str(data_dir / 'window.ini'), QtCore.QSettings.Format.IniFormat)
    if not (args.smoke_test or args.verify_install):
        geometry = preferences.value('geometry')
        if geometry:
            window.restoreGeometry(geometry)
        else:
            screen = window.screen() or application.primaryScreen()
            if screen:
                area = screen.availableGeometry()
                window.resize(min(window.width(), max(window.minimumWidth(), area.width()-24)),
                              min(window.height(), max(window.minimumHeight(), area.height()-48)))
                window.move(area.x()+(area.width()-window.width())//2,
                            area.y()+(area.height()-window.height())//2)
    server = QtNetwork.QLocalServer()
    QtNetwork.QLocalServer.removeServer(server_name)
    if not server.listen(server_name):
        store.close()
        lock.unlock()
        return 3
    clients = []
    def incoming():
        while server.hasPendingConnections():
            socket = server.nextPendingConnection()
            clients.append(socket)
            def read(socket=socket):
                command = bytes(socket.readAll())
                if command == b'close':
                    window.close()
                elif command == b'activate':
                    window.showNormal()
                    window.raise_()
                    window.activateWindow()
                socket.disconnectFromServer()
            socket.readyRead.connect(read)
            socket.disconnected.connect(socket.deleteLater)
            if socket.bytesAvailable():
                read()
    server.newConnection.connect(incoming)
    if not (args.smoke_test or args.verify_install) and sys.platform == 'win32':
        windows.configure_window(int(window.winId()), Path(__file__).resolve(), data_dir, Path(__file__).parent / 'app.ico')
    def clean_up():
        if not (args.smoke_test or args.verify_install):
            preferences.setValue('geometry', window.saveGeometry())
            preferences.sync()
        server.close()
        store.close()
        lock.unlock()
        if temporary:
            temporary.cleanup()
    application.aboutToQuit.connect(clean_up)
    def qt_exception(kind, value, traceback):
        logger.error('Unhandled application error', exc_info=(kind, value, traceback))
        window.notify('操作未完成，草稿保留在本机。', True)
    sys.excepthook = qt_exception
    window.show()
    if args.smoke_test or args.verify_install:
        application.processEvents()
        result = {'status':'ok', 'app_id':app_id, 'qt_version':QtCore.qVersion(), 'window_title':window.windowTitle(), 'browser_modules':[name for name in sys.modules if 'WebEngine' in name or 'WebView' in name], 'data':store.describe()}
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(result, ensure_ascii=False))
        QtCore.QTimer.singleShot(200, window.close)
    return application.exec()


if __name__ == '__main__':
    raise SystemExit(main())
