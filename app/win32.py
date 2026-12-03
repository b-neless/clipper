"""Windows bits done with ctypes (no extra installs): windows, processes, hotkeys, recycle bin."""

import ctypes
import logging
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path

log = logging.getLogger("win32")
IS_WIN = sys.platform == "win32"

if IS_WIN:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi")
    shell32 = ctypes.WinDLL("shell32")

    class RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT),
                    ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                    ("fFlags", wintypes.WORD), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    user32.EnumWindows.argtypes = [EnumWindowsProc, wintypes.LPARAM]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT,
                                    wintypes.UINT, wintypes.UINT]
    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
    shell32.SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]

GW_OWNER = 4
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x80
DWMWA_CLOAKED = 14
WM_HOTKEY = 0x0312
WM_APP = 0x8000

# Windows you'd never want to record.
_SKIP_EXES = {"textinputhost.exe", "shellexperiencehost.exe", "searchhost.exe",
              "startmenuexperiencehost.exe", "systemsettings.exe", "lockapp.exe"}
_SKIP_TITLES = {"Program Manager", "Windows Input Experience", "Clipper"}


# ------------------------------------------------------------------ processes

def processes():
    """[{pid, ppid, exe}] for every running process."""
    if not IS_WIN:
        return []
    snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return []
    out = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            out.append({"pid": entry.th32ProcessID, "ppid": entry.th32ParentProcessID,
                        "exe": entry.szExeFile})
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return out


def root_pid(exe_names):
    """The top process of an app (e.g. the main Discord.exe that owns the others)."""
    names = {n.lower() for n in ([exe_names] if isinstance(exe_names, str) else exe_names)}
    procs = processes()
    by_pid = {p["pid"]: p for p in procs}
    roots = [p for p in procs if p["exe"].lower() in names
             and by_pid.get(p["ppid"], {}).get("exe", "").lower() not in names]
    return min((p["pid"] for p in roots), default=None)


# -------------------------------------------------------------------- windows

def _title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def list_windows():
    """Visible top-level app windows: [{hwnd, title, exe, pid, width, height, minimized}]."""
    if not IS_WIN:
        return []
    exe_by_pid = {p["pid"]: p["exe"] for p in processes()}
    own_pid = os.getpid()
    out = []

    @EnumWindowsProc
    def callback(hwnd, _):
        try:
            if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, GW_OWNER):
                return True
            if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
                return True
            cloaked = ctypes.c_int(0)
            dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), 4)
            if cloaked.value:
                return True
            title = _title(hwnd)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            exe = exe_by_pid.get(pid.value, "")
            if not title or title in _SKIP_TITLES or pid.value == own_pid or exe.lower() in _SKIP_EXES:
                return True
            rect = RECT()
            user32.GetClientRect(hwnd, ctypes.byref(rect))
            out.append({"hwnd": int(hwnd), "title": title, "exe": exe, "pid": pid.value,
                        "width": rect.right, "height": rect.bottom,
                        "minimized": bool(user32.IsIconic(hwnd))})
        except Exception:
            log.exception("window enum")
        return True

    user32.EnumWindows(callback, 0)
    return out


def find_window(exe, title=""):
    """Best visible window for an app: same title if possible, otherwise the biggest."""
    wins = [w for w in list_windows() if w["exe"].lower() == exe.lower()]
    if not wins:
        return None
    for w in wins:
        if title and w["title"] == title:
            return w
    return max(wins, key=lambda w: w["width"] * w["height"])


def foreground_app():
    """(window title, exe name) of the window you're using right now."""
    if not IS_WIN:
        return "", ""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    exe = next((p["exe"] for p in processes() if p["pid"] == pid.value), "")
    return _title(hwnd), exe


# ------------------------------------------------------------------- hotkeys

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
_NAMED_KEYS = {
    "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "pause": 0x13, "printscreen": 0x2C, "scrolllock": 0x91, "space": 0x20, "tab": 0x09,
    "backquote": 0xC0, "minus": 0xBD, "equal": 0xBB, "bracketleft": 0xDB, "bracketright": 0xDD,
    "semicolon": 0xBA, "quote": 0xDE, "comma": 0xBC, "period": 0xBE, "slash": 0xBF, "backslash": 0xDC,
    "numpadmultiply": 0x6A, "numpadadd": 0x6B, "numpadsubtract": 0x6D, "numpaddecimal": 0x6E,
    "numpaddivide": 0x6F, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
}


def parse_hotkey(text):
    """'ctrl+shift+F9' -> (modifiers, virtual key). Raises ValueError if it can't."""
    mods, vk = MOD_NOREPEAT, None
    for part in text.lower().replace(" ", "").split("+"):
        if part in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif part == "alt":
            mods |= MOD_ALT
        elif part == "shift":
            mods |= MOD_SHIFT
        elif part == "win":
            mods |= MOD_WIN
        elif part.startswith("f") and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
            vk = 0x6F + int(part[1:])
        elif part.startswith("numpad") and part[6:].isdigit() and len(part) == 7:
            vk = 0x60 + int(part[6:])
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        elif part in _NAMED_KEYS:
            vk = _NAMED_KEYS[part]
        else:
            raise ValueError(f"Unknown key '{part}'")
    if vk is None:
        raise ValueError("A hotkey needs a key, not just Ctrl/Alt/Shift")
    return mods, vk


class Hotkeys:
    """Global hotkeys that work while a game is focused. One thread owns all registrations."""

    def __init__(self, on_press):
        self.on_press = on_press          # called with the action name, e.g. "clip"
        self._requests = queue.Queue()
        self._thread_id = None
        self._actions = {}
        ready = threading.Event()
        threading.Thread(target=self._loop, args=(ready,), daemon=True, name="hotkeys").start()
        ready.wait(3)

    def set_all(self, mapping):
        """Register {action: "ctrl+F8", ...}. Returns {action: error message} for keys that failed."""
        if not IS_WIN:
            return {}
        parsed, errors = {}, {}
        seen = {}
        for action, text in mapping.items():
            if not text:
                continue
            try:
                combo = parse_hotkey(text)
            except ValueError as e:
                errors[action] = str(e)
                continue
            if combo in seen:
                errors[action] = f"Same key as {seen[combo]}"
                continue
            seen[combo] = action
            parsed[action] = combo
        result = queue.Queue()
        self._requests.put((parsed, result))
        user32.PostThreadMessageW(self._thread_id, WM_APP, 0, 0)
        try:
            errors.update(result.get(timeout=3))
        except queue.Empty:
            errors["clip"] = "Hotkey thread isn't responding"
        return errors

    def _loop(self, ready):
        if not IS_WIN:
            ready.set()
            return
        self._thread_id = kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # creates this thread's message queue
        ready.set()
        ids = {}
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                action = ids.get(msg.wParam)
                if action:
                    try:
                        self.on_press(action)
                    except Exception:
                        log.exception("hotkey handler")
            elif msg.message == WM_APP:
                while not self._requests.empty():
                    parsed, result = self._requests.get()
                    for hid in list(ids):
                        user32.UnregisterHotKey(None, hid)
                    ids.clear()
                    failed = {}
                    for n, (action, (mods, vk)) in enumerate(parsed.items(), start=1):
                        if user32.RegisterHotKey(None, n, mods, vk):
                            ids[n] = action
                        else:
                            failed[action] = ("That key is already used by another app "
                                              "(NVIDIA overlay, Discord, OBS...). Pick another.")
                    result.put(failed)


# ---------------------------------------------------------------- misc shell

def recycle(path):
    """Send a file to the Recycle Bin (so deleting a clip can be undone)."""
    path = str(Path(path).resolve())
    if not IS_WIN:
        os.remove(path)
        return
    op = SHFILEOPSTRUCTW()
    op.wFunc = 3  # FO_DELETE
    op.pFrom = path + "\0"
    op.fFlags = 0x40 | 0x10 | 0x4 | 0x400  # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
    if shell32.SHFileOperationW(ctypes.byref(op)) != 0:
        os.remove(path)


def show_in_folder(path):
    path = Path(path)
    if IS_WIN:
        if path.is_file():
            subprocess.Popen(f'explorer /select,"{path}"')
        else:
            os.startfile(str(path))


def open_file(path):
    if IS_WIN:
        os.startfile(str(path))


def beep():
    if IS_WIN:
        try:
            import winsound
            winsound.Beep(1250, 70)
        except Exception:
            pass


def set_start_with_windows(enabled, command):
    if not IS_WIN:
        return
    import winreg
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                         0, winreg.KEY_SET_VALUE)
    with key:
        if enabled:
            winreg.SetValueEx(key, "Clipper", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "Clipper")
            except FileNotFoundError:
                pass


def exe_path(pid):
    """Full path of a process's program file ("" if Windows won't tell us)."""
    if not IS_WIN or not pid:
        return ""
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(h)


def foreground_process():
    """{title, exe, pid, path, fullscreen} of the window you're using right now."""
    if not IS_WIN:
        return {"title": "", "exe": "", "pid": 0, "path": ""}
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return {"title": "", "exe": "", "pid": 0, "path": ""}
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    path = exe_path(pid.value)
    exe = Path(path).name if path else next((p["exe"] for p in processes() if p["pid"] == pid.value), "")
    return {"title": _title(hwnd), "exe": exe, "pid": pid.value, "path": path}


def copy_files_to_clipboard(paths):
    """Put files on the clipboard so Ctrl+V pastes them into Discord, Explorer, etc."""
    if not IS_WIN:
        return False
    quoted = ",".join("'" + str(p).replace("'", "''") + "'" for p in paths)
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", f"Set-Clipboard -Path {quoted}"],
                       capture_output=True, creationflags=0x08000000)
    return r.returncode == 0


def windows_build():
    if not IS_WIN:
        return 0
    return sys.getwindowsversion().build
