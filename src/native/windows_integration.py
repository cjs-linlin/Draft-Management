"""Windows integration for DraftBox; no command shell or browser is involved."""
from __future__ import annotations

import base64
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

APP_ID = "DraftBox.Native.Desktop"
APP_NAME = "草稿箱"


def set_app_id() -> None:
    """Call before constructing QApplication or any top-level window."""
    function = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
    function.argtypes = [ctypes.c_wchar_p]
    function.restype = ctypes.c_long
    result = function(APP_ID)
    if result < 0:
        raise OSError(result, "无法设置草稿箱进程身份")


def current_app_id() -> str:
    value = ctypes.c_wchar_p()
    function = ctypes.windll.shell32.GetCurrentProcessExplicitAppUserModelID
    function.argtypes = [ctypes.POINTER(ctypes.c_wchar_p)]
    function.restype = ctypes.c_long
    result = function(ctypes.byref(value))
    if result < 0:
        raise OSError(result, "无法读取草稿箱进程身份")
    try:
        return value.value or ""
    finally:
        free = ctypes.windll.ole32.CoTaskMemFree
        free.argtypes = [ctypes.c_void_p]
        free.restype = None
        free(ctypes.cast(value, ctypes.c_void_p))


def open_folder(path: str | Path) -> None:
    """Open an already validated page directory through the Windows shell API."""
    os.startfile(str(path))


def launch_arguments(app_path: str | Path, data_dir: str | Path) -> str:
    return subprocess.list2cmdline([str(Path(app_path).resolve()), "--data-dir",
                                   str(Path(data_dir).resolve())])


def relaunch_command(pythonw: str | Path, app_path: str | Path,
                     data_dir: str | Path) -> str:
    return subprocess.list2cmdline([str(Path(pythonw).resolve()),
                                   str(Path(app_path).resolve()), "--data-dir",
                                   str(Path(data_dir).resolve())])


def _properties():
    from win32com.propsys import pscon
    return {"app_id": pscon.PKEY_AppUserModel_ID,
            "relaunch_command": pscon.PKEY_AppUserModel_RelaunchCommand,
            "relaunch_display_name": pscon.PKEY_AppUserModel_RelaunchDisplayNameResource,
            "relaunch_icon": pscon.PKEY_AppUserModel_RelaunchIconResource}


def configure_window(hwnd: int, app_path: str | Path, data_dir: str | Path,
                     icon_path: str | Path, pythonw: str | Path | None = None) -> None:
    """Set window identity and restart metadata after winId(), before show()."""
    import pythoncom
    from win32com.propsys import propsys
    pythonw = Path(pythonw or Path(sys.executable).with_name("pythonw.exe"))
    values = {"app_id": APP_ID,
              "relaunch_command": relaunch_command(pythonw, app_path, data_dir),
              "relaunch_display_name": APP_NAME,
              "relaunch_icon": f"{Path(icon_path).resolve()},0"}
    pythoncom.CoInitialize()
    try:
        store = propsys.SHGetPropertyStoreForWindow(int(hwnd), propsys.IID_IPropertyStore)
        for name, key in _properties().items():
            store.SetValue(key, propsys.PROPVARIANTType(values[name], pythoncom.VT_LPWSTR))
        store = None
    finally:
        pythoncom.CoUninitialize()


def _json_value(value):
    if isinstance(value, bytes):
        return {"base64": base64.b64encode(value).decode("ascii")}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def replace_file(source: str | Path, destination: str | Path) -> None:
    """Retry short Windows file-access conflicts; preserve permanent failures."""
    for attempt in range(8):
        try:
            os.replace(source, destination)
            return
        except OSError as error:
            if getattr(error, "winerror", None) not in {5, 32, 33} or attempt == 7:
                raise
            time.sleep(min(0.05 * (attempt + 1), 0.2))


def read_shortcut(path: str | Path) -> dict:
    """Read IShellLink fields and every property-store entry without resolving it.

    Installation additionally saves the exact .lnk bytes. Those bytes, rather
    than a reduced JSON reconstruction, are used for lossless rollback.
    """
    import pythoncom
    from win32com.shell import shell
    from win32com.propsys import propsys
    pythoncom.CoInitialize()
    link = persist = store = None
    try:
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None,
                                         pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
        persist = link.QueryInterface(pythoncom.IID_IPersistFile)
        persist.Load(str(Path(path).resolve()), 0)
        store = link.QueryInterface(propsys.IID_IPropertyStore)
        properties = []
        for index in range(store.GetCount()):
            key = store.GetAt(index)
            variant = store.GetValue(key)
            properties.append({"fmtid": str(key[0]), "pid": key[1],
                               "type": variant.vt, "value": _json_value(variant.GetValue())})
        icon, icon_index = link.GetIconLocation()
        result = {"target": link.GetPath(4)[0], "arguments": link.GetArguments(),
                  "working_directory": link.GetWorkingDirectory(),
                  "description": link.GetDescription(), "icon": icon, "icon_index": icon_index,
                  "show_command": link.GetShowCmd(), "hotkey": link.GetHotkey(),
                  "properties": properties}
        for name, key in _properties().items():
            result[name] = store.GetValue(key).GetValue()
        store = persist = link = None
        return result
    finally:
        store = persist = link = None
        pythoncom.CoUninitialize()


def write_shortcut(path: str | Path, pythonw: str | Path, app_path: str | Path,
                   data_dir: str | Path, icon_path: str | Path) -> dict:
    """Atomically update a shortcut, retaining unrelated existing properties."""
    import pythoncom
    from win32com.shell import shell
    from win32com.propsys import propsys
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.stem}-{uuid.uuid4().hex}.lnk")
    pythoncom.CoInitialize()
    link = persist = store = None
    try:
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None,
                                         pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
        persist = link.QueryInterface(pythoncom.IID_IPersistFile)
        if path.exists():
            persist.Load(str(path), 2)  # STGM_READWRITE for IPropertyStore.SetValue.
        link.SetPath(str(Path(pythonw).resolve()))
        link.SetArguments(launch_arguments(app_path, data_dir))
        link.SetWorkingDirectory(str(Path(app_path).resolve().parent))
        link.SetDescription(APP_NAME)
        link.SetIconLocation(str(Path(icon_path).resolve()), 0)
        link.SetShowCmd(1)
        store = link.QueryInterface(propsys.IID_IPropertyStore)
        values = {"app_id": APP_ID,
                  "relaunch_command": relaunch_command(pythonw, app_path, data_dir),
                  "relaunch_display_name": APP_NAME,
                  "relaunch_icon": f"{Path(icon_path).resolve()},0"}
        for name, key in _properties().items():
            store.SetValue(key, propsys.PROPVARIANTType(values[name], pythoncom.VT_LPWSTR))
        store.Commit()
        # SaveCompleted releases IPersistFile's saved-file association before
        # the atomic replacement. The separate interfaces must all be released.
        persist.Save(str(temporary), 0)
        persist.SaveCompleted(str(temporary))
        store = persist = link = None
    finally:
        store = persist = link = None
        pythoncom.CoUninitialize()
    try:
        replace_file(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    result = read_shortcut(path)
    if result["app_id"] != APP_ID or result["relaunch_command"] != values["relaunch_command"]:
        raise RuntimeError("快捷方式身份属性写入核验失败")
    return result


def default_shortcuts() -> dict[str, Path]:
    import pythoncom
    from win32com.shell import shell, shellcon
    pythoncom.CoInitialize()
    try:
        desktop = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, 0, 0))
        programs = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_PROGRAMS, 0, 0))
    finally:
        pythoncom.CoUninitialize()
    return {"desktop": desktop / f"{APP_NAME}.lnk",
            "start_menu": programs / f"{APP_NAME}.lnk",
            "taskbar": Path(os.environ["APPDATA"]) / "Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar" / f"{APP_NAME}.lnk"}


def shortcut_paths(root: str | Path | None = None) -> dict[str, Path]:
    if root is None:
        return default_shortcuts()
    root = Path(root).resolve()
    return {name: root / name / f"{APP_NAME}.lnk"
            for name in ("desktop", "start_menu", "taskbar")}
