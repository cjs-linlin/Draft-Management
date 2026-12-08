"""Local DraftBox protocol handler. pythonw.exe creates no console window."""
import collections
import ctypes
import json
import ntpath
import os
from pathlib import Path
import re
import stat
import sys
import time
from urllib.parse import parse_qsl, urlsplit

IDENTITY = re.compile(r"[A-Za-z0-9-]{8,80}\Z")
PAGE = re.compile(r"\d{2,}-[^/\\:\x00-\x1f<>\"|?*]+/第[1-9][0-9]*页\Z")
APP_DATA = Path(os.environ["LOCALAPPDATA"]) / "DraftBoxDesktop"
CACHE_PATH = APP_DATA / "folder-roots.json"


def read_json(path, limit):
    path = Path(path)
    if path.stat().st_size > limit:
        raise ValueError("目录标识文件过大。")
    with path.open(encoding="utf-8-sig") as stream:
        result = json.load(stream)
    if not isinstance(result, dict):
        raise ValueError("目录标识格式不正确。")
    return result


def local_path(value):
    return (isinstance(value, str) and re.match(r"^[A-Za-z]:\\", value)
            and not re.search(r'[<>:"|?*\x00-\x1f/]', value[2:])
            and not any(part in (".", "..") for part in value.split("\\"))
            and ntpath.normcase(ntpath.normpath(value)) == ntpath.normcase(value.rstrip("\\")))


def managed_root(root, identity, token=None):
    try:
        if not local_path(root) or ntpath.basename(root.rstrip("\\")) != "草稿箱文件":
            return False
        data = read_json(Path(root) / "草稿箱目录.json", 2 * 1024 * 1024)
        if data.get("format") != "draftbox-files-v1" or data.get("rootId") != identity:
            return False
        if token is not None:
            request = read_json(Path(root) / "草稿箱打开请求.json", 16384)
            if (request.get("format") != "draftbox-open-request-v1"
                    or request.get("rootId") != identity or request.get("token") != token):
                return False
        return True
    except (OSError, ValueError, TypeError):
        return False


def read_roots(cache):
    try:
        data = read_json(cache, 1024 * 1024)
        if data.get("format") == "draftbox-local-folders-v1" and isinstance(data.get("roots"), dict):
            return {key: value for key, value in data["roots"].items()
                    if IDENTITY.fullmatch(key) and local_path(value)}
    except (OSError, ValueError, TypeError):
        pass
    return {}


def find_root(identity, name, token, cache=CACHE_PATH, search_roots=None):
    if not IDENTITY.fullmatch(identity) or not name or re.search(r'[<>:"|?*\\/\x00-\x1f]', name) or name in (".", ".."):
        raise ValueError("无效的目录标识。")
    roots = read_roots(cache)
    cached = roots.get(identity)
    if (cached and ntpath.basename(ntpath.dirname(cached)).casefold() == name.casefold()
            and managed_root(cached, identity, token)):
        return Path(cached)
    starts = [str(Path(root).parent.parent) for root in roots.values()]
    if search_roots is not None:
        starts.extend(map(str, search_roots))
    else:
        home = Path.home()
        starts.extend(map(str, (home / "Documents", home / "Desktop", home)))
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        for letter in "CDEFGHIJKLMNOPQRSTUVWXYZAB":
            drive = letter + ":\\"
            if kernel.GetDriveTypeW(ctypes.c_wchar_p(drive)) == 3:
                starts.append(drive)
    queue = collections.deque(dict.fromkeys(starts))
    seen = {ntpath.normcase(value) for value in queue}
    deadline = time.monotonic() + 25
    skipped = {value.casefold() for value in ("Windows", "Program Files", "Program Files (x86)",
               "$Recycle.Bin", "System Volume Information", "node_modules", ".git", ".pnpm-store",
               "Cache", "Code Cache", "GPUCache")}
    while queue and len(seen) < 100000 and time.monotonic() < deadline:
        current = Path(queue.popleft())
        candidate = current / "草稿箱文件"
        if current.name.casefold() == name.casefold() and managed_root(str(candidate), identity, token):
            roots[identity] = str(candidate)
            cache = Path(cache)
            cache.parent.mkdir(parents=True, exist_ok=True)
            temporary = cache.with_name(cache.name + "." + str(os.getpid()) + ".tmp")
            temporary.write_text(json.dumps({"format": "draftbox-local-folders-v1", "roots": roots}, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, cache)
            return candidate
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    if len(seen) >= 100000 or time.monotonic() >= deadline:
                        break
                    if entry.name.casefold() in skipped or not entry.is_dir(follow_symlinks=False):
                        continue
                    attributes = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
                    if attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        continue
                    key = ntpath.normcase(entry.path)
                    if key not in seen:
                        seen.add(key)
                        queue.append(entry.path)
        except OSError:
            pass
    raise ValueError("暂未找到已绑定的本地目录。")


def resolve(uri, cache=CACHE_PATH, search_roots=None):
    if len(uri) > 16000:
        raise ValueError("请求过长。")
    url = urlsplit(uri)
    if url.scheme.lower() != "draftbox-folder" or url.netloc.lower() not in ("open", "index") or url.path != "/" or url.fragment:
        raise ValueError("无效的目录请求。")
    pairs = parse_qsl(url.query, keep_blank_values=True, strict_parsing=True, errors="strict")
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("重复请求参数。")
    identity = data.get("id", "")
    if not IDENTITY.fullmatch(identity):
        raise ValueError("无效的目录标识。")
    if set(data) == {"id", "name", "page", "token"}:
        if not PAGE.fullmatch(data["page"]) or not IDENTITY.fullmatch(data["token"]):
            raise ValueError("无效的页面请求。")
        root = find_root(identity, data["name"], data["token"], cache, search_roots)
        target = root.joinpath(*data["page"].split("/"))
    elif set(data) == {"id", "path", "root"} and url.netloc.lower() == "open":
        if not local_path(data["root"]) or not local_path(data["path"]) or not managed_root(data["root"], identity):
            raise ValueError("目录校验失败。")
        root, target = Path(data["root"]), Path(data["path"])
        relative = ntpath.relpath(target, root).replace("\\", "/")
        if not PAGE.fullmatch(relative):
            raise ValueError("目标不在页面目录中。")
    else:
        raise ValueError("请求参数不正确。")
    if not target.is_dir():
        raise ValueError("页面文件夹不存在。")
    if url.netloc.lower() == "index":
        target = root / "目录说明.json"
        if not target.is_file():
            raise ValueError("说明文档不存在。")
    return url.netloc.lower(), target


def copy_text(value):
    user = ctypes.WinDLL("user32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel.GlobalAlloc.restype = ctypes.c_void_p
    kernel.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel.GlobalLock.restype = ctypes.c_void_p
    kernel.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel.GlobalFree.argtypes = [ctypes.c_void_p]
    user.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user.SetClipboardData.restype = ctypes.c_void_p
    kernel.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
    kernel.GetModuleHandleW.restype = ctypes.c_void_p
    user.CreateWindowExW.argtypes = [ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p,
                                   ctypes.c_uint32, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                                   ctypes.c_void_p, ctypes.c_void_p]
    user.CreateWindowExW.restype = ctypes.c_void_p
    user.DestroyWindow.argtypes = [ctypes.c_void_p]
    user.DestroyWindow.restype = ctypes.c_int
    user.OpenClipboard.argtypes = [ctypes.c_void_p]
    user.OpenClipboard.restype = ctypes.c_int
    user.EmptyClipboard.argtypes = []
    user.EmptyClipboard.restype = ctypes.c_int
    user.CloseClipboard.argtypes = []
    user.CloseClipboard.restype = ctypes.c_int
    # Message-only owner window: never appears on the desktop or taskbar.
    owner = user.CreateWindowExW(0, 'STATIC', 'DraftBox Clipboard', 0, 0, 0, 0, 0,
                                ctypes.c_void_p(-3), None, kernel.GetModuleHandleW(None), None)
    if not owner:
        raise ctypes.WinError(ctypes.get_last_error())
    for _ in range(10):
        if user.OpenClipboard(owner):
            break
        time.sleep(.01)
    else:
        user.DestroyWindow(owner)
        raise OSError("剪贴板正被占用。")
    handle = None
    try:
        payload = (value + "\0").encode("utf-16-le")
        handle = kernel.GlobalAlloc(0x0002, len(payload))
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        pointer = kernel.GlobalLock(handle)
        if not pointer:
            raise ctypes.WinError(ctypes.get_last_error())
        ctypes.memmove(pointer, payload, len(payload))
        kernel.GlobalUnlock(handle)
        if not user.EmptyClipboard() or not user.SetClipboardData(13, handle):
            raise ctypes.WinError(ctypes.get_last_error())
        handle = None  # Ownership passed to Windows.
    finally:
        if handle:
            kernel.GlobalFree(handle)
        user.CloseClipboard()
        user.DestroyWindow(owner)


def main():
    validate = len(sys.argv) == 3 and sys.argv[1] == "--validate"
    if not validate and len(sys.argv) != 2:
        raise ValueError("请求参数不正确。")
    action, target = resolve(sys.argv[-1])
    if validate:
        print(json.dumps({"action": action, "path": str(target)}, ensure_ascii=False))
    elif action == "open":
        os.startfile(str(target))
    else:
        copy_text(str(target))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        APP_DATA.mkdir(parents=True, exist_ok=True)
        with (APP_DATA / "open-folder-error.log").open("a", encoding="utf-8") as stream:
            stream.write(time.strftime("%Y-%m-%dT%H:%M:%S ") + str(error) + "\n")
        if "--validate" in sys.argv:
            raise
        sys.exit(1)
