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
    gdi32 = ctypes.WinDLL("gdi32")  # CreateRoundRectRgn, for rounding the opaque clip-card window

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
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowExW.restype = wintypes.HWND

    class WINDOWPLACEMENT(ctypes.Structure):
        _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                    ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT), ("rcNormalPosition", RECT)]
    user32.GetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(WINDOWPLACEMENT)]
    shell32.SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]

GW_OWNER = 4
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CHILD = 0x40000000
WS_EX_TOOLWINDOW = 0x80
DWMWA_CLOAKED = 14
WM_HOTKEY = 0x0312
WM_APP = 0x8000

# Windows you'd never want to record.
_SKIP_EXES = {"textinputhost.exe", "shellexperiencehost.exe", "searchhost.exe", "searchapp.exe", "searchui.exe",
              "startmenuexperiencehost.exe", "systemsettings.exe", "lockapp.exe", "peopleexperiencehost.exe", "applicationframehost.exe",
              "gamebar.exe", "tabtip.exe"}
_SKIP_TITLES = {"Program Manager", "Windows Input Experience"}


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


def _class(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    return buf.value if user32.GetClassNameW(hwnd, buf, 256) else ""


def _pid(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _uwp_app_pid(frame):
    """A Store/UWP app's window is an ApplicationFrameWindow of ApplicationFrameHost.exe; the app itself is the child
    window that belongs to another process (OBS's ms_get_uwp_actual_window). Its pid, or None (frame of a closed app)."""
    frame_pid, child = _pid(frame), None
    while True:
        child = user32.FindWindowExW(frame, child, None, None)
        if not child:
            return None
        if _pid(child) != frame_pid:
            return _pid(child)


def list_windows():
    """Top-level app windows, in z-order (the one you used last first), like OBS's Window Capture list:
    [{hwnd, title, exe, pid, width, height, cx, cy, minimized}]. cx/cy is the centre of the window - of its restored
    position when it's minimized - in desktop pixels, so it can be put on the monitor it's on."""
    if not IS_WIN:
        return []
    exe_by_pid = {p["pid"]: p["exe"] for p in processes()}
    own_pid = os.getpid()
    out = []

    @EnumWindowsProc
    def callback(hwnd, _):
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            style = user32.GetWindowLongW(hwnd, GWL_STYLE) & 0xFFFFFFFF
            ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
            if style & WS_CHILD:
                return True
            app_window = bool(ex & WS_EX_APPWINDOW)
            if ex & WS_EX_TOOLWINDOW and not app_window:   # floating toolbars, overlays (Discord/Steam/NVIDIA)
                return True
            owner = user32.GetWindow(hwnd, GW_OWNER)
            # A window owned by a VISIBLE window is a dialog of an app that's already listed. Owned by a hidden window
            # (Delphi/WinForms apps, launchers, some games) it's the app's real main window: keep it, as Alt+Tab does.
            if owner and not app_window and user32.IsWindowVisible(owner):
                return True
            cloaked = ctypes.c_int(0)
            dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), 4)
            if cloaked.value:   # another virtual desktop, or a suspended Store app: nothing on screen to capture
                return True
            pid = _pid(hwnd)
            if _class(hwnd) == "ApplicationFrameWindow":   # Store app: name it by the app, not ApplicationFrameHost.exe
                pid = _uwp_app_pid(hwnd)
                if not pid:
                    return True
            exe = exe_by_pid.get(pid, "")
            if not exe:   # started after the process snapshot above
                exe = next((p["exe"] for p in processes() if p["pid"] == pid), "")
            title = _title(hwnd)
            if pid == own_pid or title in _SKIP_TITLES or exe.lower() in _SKIP_EXES:
                return True
            minimized = bool(user32.IsIconic(hwnd))
            rect, outer = RECT(), RECT()
            user32.GetClientRect(hwnd, ctypes.byref(rect))
            if minimized:   # a minimized window sits at -32000,-32000: use where it comes back to
                wp = WINDOWPLACEMENT()
                wp.length = ctypes.sizeof(WINDOWPLACEMENT)
                user32.GetWindowPlacement(hwnd, ctypes.byref(wp))
                outer = wp.rcNormalPosition
            else:
                user32.GetWindowRect(hwnd, ctypes.byref(outer))
                if rect.right < 32 or rect.bottom < 32:   # zero-size helper windows that are technically visible
                    return True
            out.append({"hwnd": int(hwnd), "title": title or Path(exe).stem or "Untitled window", "exe": exe,
                        "pid": pid, "width": rect.right, "height": rect.bottom,
                        "cx": (outer.left + outer.right) // 2, "cy": (outer.top + outer.bottom) // 2,
                        "minimized": minimized})
        except Exception:
            log.exception("window enum")
        return True

    user32.EnumWindows(callback, 0)
    return out


def foreground_point():
    """(centre x, centre y, pid) of the focused window in desktop pixels, or None."""
    if not IS_WIN:
        return None
    hwnd = user32.GetForegroundWindow()
    r = RECT()
    if not hwnd or not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return (r.left + r.right) // 2, (r.top + r.bottom) // 2, _pid(hwnd)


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


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def set_start_with_windows(enabled, command, name="Waver"):
    """Add or remove Waver's sign-in entry (HKCU Run; no admin needed)."""
    if not IS_WIN:
        return
    import winreg
    key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
    with key:
        for old in ("Clipper",):  # entries left by older versions
            try:
                winreg.DeleteValue(key, old)
            except FileNotFoundError:
                pass
        if enabled:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass


def start_with_windows_command(name="Waver"):
    """The command Windows runs at sign-in for this entry, or None."""
    if not IS_WIN:
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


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


def idle_seconds():
    """Seconds since the last keyboard or mouse input anywhere (0 if unknown)."""
    if not IS_WIN:
        return 0.0
    import ctypes
    from ctypes import wintypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
    li = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0


def windows_build():
    if not IS_WIN:
        return 0
    return sys.getwindowsversion().build


# ------------------------------------------------------------------ Waver's own window
def set_app_id(app_id="Waver.Waver"):
    """Groups Waver's windows under its own taskbar button (with its icon), so it can be pinned."""
    if IS_WIN:
        try:
            shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(app_id))
        except Exception:
            pass


def own_windows(title=None):
    """Top-level windows of this process (optionally with an exact title)."""
    if not IS_WIN:
        return []
    pid, found = os.getpid(), []

    @EnumWindowsProc
    def callback(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and (title is None or _title(hwnd) == title):
            found.append(hwnd)
        return True

    user32.EnumWindows(callback, 0)
    return found


def _colorref(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return r | (g << 8) | (b << 16)


def style_title_bar(hwnd, caption="#04080F", text="#EDF8FF", border="#1B3048"):
    """Dark Midnight Tide title bar. Windows 11 takes exact colours; Windows 10 gets its dark mode.

    The native frame is kept, so dragging, snapping, Snap Layouts, resizing and Alt+Space all behave normally.
    """
    if not IS_WIN or not hwnd:
        return
    set_attr = dwmapi.DwmSetWindowAttribute
    set_attr.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    on = ctypes.c_int(1)
    for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (19 before Windows 10 20H1)
        if set_attr(hwnd, attr, ctypes.byref(on), ctypes.sizeof(on)) == 0:
            break
    for attr, colour in ((35, caption), (36, text), (34, border)):  # CAPTION, TEXT, BORDER colours (Windows 11)
        value = wintypes.DWORD(_colorref(colour))
        set_attr(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
    corner = ctypes.c_int(2)  # DWMWCP_ROUND
    set_attr(hwnd, 33, ctypes.byref(corner), ctypes.sizeof(corner))


def set_window_icon(hwnd, ico_path):
    """Use Waver's icon for a window (needed when running from source, where the process is python.exe)."""
    if not IS_WIN or not hwnd or not Path(ico_path).exists():
        return
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    for which, size in ((0, 16), (1, 32)):  # ICON_SMALL, ICON_BIG
        icon = user32.LoadImageW(None, str(ico_path), 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        if icon:
            user32.SendMessageW(hwnd, 0x0080, which, icon)  # WM_SETICON


def window_rect(hwnd):
    if not IS_WIN or not hwnd:
        return None
    r = RECT()
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return {"x": r.left, "y": r.top, "w": r.right - r.left, "h": r.bottom - r.top,
            "maximized": bool(user32.IsZoomed(hwnd)), "minimized": bool(user32.IsIconic(hwnd))}


def point_on_screen(x, y):
    """True if (x, y) is on a connected monitor (so a remembered position can't end up off-screen)."""
    if not IS_WIN:
        return True
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HANDLE
    return bool(user32.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 0))  # MONITOR_DEFAULTTONULL


def work_area(hwnd):
    """The monitor's area minus the taskbar, for maximising a window without a frame."""

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]

    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(mi))  # MONITOR_DEFAULTTONEAREST
    r = mi.rcWork
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def move_window(hwnd, x, y, w, h):
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    user32.SetWindowPos(hwnd, None, int(x), int(y), int(w), int(h), 0x0004 | 0x0010)  # NOZORDER | NOACTIVATE


def begin_resize(hwnd, edge):
    """Start the native resize loop from an edge of a frameless window (left/right/top/bottom/topleft/...)."""
    codes = {"left": 1, "right": 2, "top": 3, "topleft": 4, "topright": 5, "bottom": 6, "bottomleft": 7, "bottomright": 8}
    if not IS_WIN or edge not in codes:
        return
    user32.ReleaseCapture()
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW(hwnd, 0x0112, 0xF000 + codes[edge], 0)  # WM_SYSCOMMAND, SC_SIZE + WMSZ_*


def dpi_aware():
    """Real pixel coordinates on scaled displays (otherwise Windows hands out scaled-down rectangles)."""
    if not IS_WIN:
        return
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)  # per-monitor aware
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def monitor_rects():
    """Every monitor as {x, y, w, h, primary}, primary first then left to right (like Desktop Duplication's order)."""
    if not IS_WIN:
        return []

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]

    found = []
    MonitorEnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HDC, ctypes.POINTER(RECT), wintypes.LPARAM)
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]

    @MonitorEnumProc
    def callback(hmon, _hdc, _rect, _):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            r = mi.rcMonitor
            found.append({"x": r.left, "y": r.top, "w": r.right - r.left, "h": r.bottom - r.top, "primary": bool(mi.dwFlags & 1)})
        return True

    user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.c_void_p, MonitorEnumProc, wintypes.LPARAM]
    user32.EnumDisplayMonitors(None, None, callback, 0)
    return sorted(found, key=lambda m: (not m["primary"], m["x"], m["y"]))


def copy_text_to_clipboard(text):
    """Put plain text (a file path, say) on the clipboard."""
    if not IS_WIN:
        return False
    quoted = "'" + str(text).replace("'", "''") + "'"
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", f"Set-Clipboard -Value {quoted}"],
                       capture_output=True, creationflags=0x08000000)
    return r.returncode == 0


# ------------------------------------------------------------------ the clip card over games
WS_EX_TOPMOST = 0x8
WS_EX_TRANSPARENT = 0x20
WS_EX_APPWINDOW = 0x40000
WS_EX_LAYERED = 0x80000
WS_EX_NOACTIVATE = 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x11
WDA_MONITOR = 0x1


def monitors():
    """Every monitor with its work area (minus the taskbar) and scale: primary first, then left to right."""
    if not IS_WIN:
        return []

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]

    found = []
    MonitorEnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HDC, ctypes.POINTER(RECT), wintypes.LPARAM)
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
    try:
        shcore = ctypes.WinDLL("shcore")
        shcore.GetDpiForMonitor.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.POINTER(wintypes.UINT), ctypes.POINTER(wintypes.UINT)]
    except Exception:
        shcore = None

    @MonitorEnumProc
    def callback(hmon, _hdc, _rect, _):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            dx, dy = wintypes.UINT(96), wintypes.UINT(96)
            if shcore:
                try:
                    shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dx), ctypes.byref(dy))  # MDT_EFFECTIVE_DPI
                except Exception:
                    pass
            r, w = mi.rcMonitor, mi.rcWork
            found.append({"x": r.left, "y": r.top, "w": r.right - r.left, "h": r.bottom - r.top,
                          "work": (w.left, w.top, w.right - w.left, w.bottom - w.top),
                          "scale": (dx.value or 96) / 96, "primary": bool(mi.dwFlags & 1), "handle": hmon})
        return True

    user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.c_void_p, MonitorEnumProc, wintypes.LPARAM]
    user32.EnumDisplayMonitors(None, None, callback, 0)
    return sorted(found, key=lambda m: (not m["primary"], m["x"], m["y"]))


def foreground_monitor_index(mons=None):
    """Which of monitors() the focused window (the game) is on, or 0."""
    if not IS_WIN:
        return 0
    mons = mons if mons is not None else monitors()
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return 0
    hmon = user32.MonitorFromWindow(hwnd, 2)
    return next((i for i, m in enumerate(mons) if m["handle"] == hmon), 0)


def fullscreen_state():
    """What Windows says the focused app is doing: 'exclusive' (a game in exclusive full screen, which no window can
    draw over), 'busy' (a full-screen app or presentation), or 'normal'."""
    if not IS_WIN:
        return "normal"
    state = ctypes.c_int(0)
    try:
        if shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
            return "normal"
    except Exception:
        return "normal"
    return {3: "exclusive", 2: "busy", 4: "busy"}.get(state.value, "normal")  # QUNS_RUNNING_D3D_FULL_SCREEN, QUNS_BUSY, PRESENTATION


def make_overlay(hwnd, exclude_from_capture=True):
    """Turn a window into a card that floats over games without ever being a 'real' window: no taskbar button, not in
    Alt+Tab (tool window), never takes focus (no-activate), lets clicks through when it's see-through (layered) and, on
    Windows 10 2004 and later, is left out of screen captures. Returns what was applied."""
    if not IS_WIN or not hwnd:
        return {}
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    user32.SetWindowLongW.restype = ctypes.c_long
    ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
    want = (ex | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST) & ~WS_EX_APPWINDOW
    if ex & WS_EX_LAYERED:  # click-through only works on a layered (see-through) window; a plain one keeps its clicks
        want |= WS_EX_TRANSPARENT
    if want != ex:
        visible = user32.IsWindowVisible(hwnd)
        if visible:  # the taskbar only notices a style change while the window is hidden
            user32.ShowWindow(hwnd, 0)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ctypes.c_long(want - (1 << 32) if want & 0x80000000 else want))
        if visible:
            user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
    out = {"exstyle": user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF, "excluded_from_capture": False}
    if exclude_from_capture:
        out.update(exclude_window_from_capture(hwnd))
    return out


def capture_exclusion_supported():
    """WDA_EXCLUDEFROMCAPTURE exists from Windows 10 2004 (build 19041). Before that Windows quietly treats it as
    WDA_MONITOR: the call succeeds, and the window shows up in every capture as a black box."""
    return IS_WIN and sys.getwindowsversion().build >= 19041


def exclude_window_from_capture(hwnd):
    """Leave one top-level window out of Desktop Duplication, GDI and Windows.Graphics.Capture, and READ IT BACK.
    Only reports excluded when Windows supports real exclusion and the window's affinity really is WDA_EXCLUDEFROMCAPTURE."""
    if not IS_WIN or not hwnd:
        return {"excluded_from_capture": False}
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    ok = bool(user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE))
    err = ctypes.get_last_error() if not ok else 0
    aff = display_affinity(hwnd)
    return {"excluded_from_capture": ok and aff == WDA_EXCLUDEFROMCAPTURE and capture_exclusion_supported(),
            "affinity": aff, "affinity_error": err, "build": sys.getwindowsversion().build}


def is_excluded_from_capture(hwnd):
    return capture_exclusion_supported() and display_affinity(hwnd) == WDA_EXCLUDEFROMCAPTURE


def display_affinity(hwnd):
    if not IS_WIN:
        return 0
    v = wintypes.DWORD(0)
    user32.GetWindowDisplayAffinity.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowDisplayAffinity(hwnd, ctypes.byref(v))
    return v.value


def show_overlay(hwnd, x, y, w, h):
    """Show the card at a spot (real pixels) on top of everything, without activating it.

    It has to be made visible with ShowWindow, not only SetWindowPos(SWP_SHOWWINDOW): the card is a Windows Forms window
    (that's what pywebview builds), and Windows Forms only learns it's on screen from WM_SHOWWINDOW, which ShowWindow sends
    and SetWindowPos does not. Until Windows Forms knows, it keeps the WebView2 inside marked invisible and WebView2 paints
    nothing - the card came up as a plain coloured box with no text (a white box back when the window was transparent).
    It's shown first where it's parked, off screen, and then moved into place, so it never flashes anywhere else."""
    if not IS_WIN or not hwnd:
        return False
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    if not user32.IsWindowVisible(hwnd):
        user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE: visible, and the game keeps focus
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    # HWND_TOPMOST; SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER
    return bool(user32.SetWindowPos(hwnd, wintypes.HWND(-1), int(x), int(y), int(w), int(h), 0x0010 | 0x0040 | 0x0200))


def show_overlay_legacy(hwnd, x, y, w, h):
    """How the card used to be shown (SetWindowPos only - see show_overlay). Never used by the app: the release build's
    clip-card check shows it this way once, next to the real way, to prove the difference on a real Windows machine."""
    if not IS_WIN or not hwnd:
        return False
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    return bool(user32.SetWindowPos(hwnd, wintypes.HWND(-1), int(x), int(y), int(w), int(h), 0x0010 | 0x0040 | 0x0200))


def allow_capture(hwnd):
    """Undo the capture exclusion on one window (the release build's clip-card check needs to read the card's pixels)."""
    if IS_WIN and hwnd:
        user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
        return bool(user32.SetWindowDisplayAffinity(hwnd, 0))  # WDA_NONE
    return False


def hide_overlay(hwnd):
    if IS_WIN and hwnd:
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow(hwnd, 0)  # SW_HIDE


def park_overlay(hwnd):
    """Hide the card and move it far off every screen, so even a stray repaint by the compositor can't land on the game."""
    if not IS_WIN or not hwnd:
        return
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow(hwnd, 0)  # SW_HIDE
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    # SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_HIDEWINDOW
    user32.SetWindowPos(hwnd, None, -32000, -32000, 0, 0, 0x0001 | 0x0004 | 0x0010 | 0x0080)


def round_window(hwnd, w, h, radius):
    """Clip a frameless window to a rounded rectangle with the Win32 region API (SetWindowRgn), so a fully OPAQUE
    overlay reads as a rounded card rather than a hard rectangle - no WebView2 per-pixel transparency is involved, so
    there can be no white anywhere. w/h are the window's current size in real pixels and must match it; a window region
    is in window pixels and does not scale with the window, so re-apply this after every resize. Returns True if set."""
    if not IS_WIN or not hwnd:
        return False
    gdi32.CreateRoundRectRgn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    gdi32.CreateRoundRectRgn.restype = wintypes.HANDLE
    user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL]
    user32.SetWindowRgn.restype = ctypes.c_int
    d = max(0, int(radius)) * 2  # ellipse width/height = twice the corner radius
    rgn = gdi32.CreateRoundRectRgn(0, 0, int(w) + 1, int(h) + 1, d, d)  # right/bottom are exclusive, so +1
    if not rgn:
        return False
    # SetWindowRgn takes ownership of the region handle; Windows frees it, so we must not delete it here.
    return bool(user32.SetWindowRgn(hwnd, rgn, True))


def place_overlay(hwnd, x, y, w, h):
    """Move/resize the card while keeping it topmost and never activating it (used for the slide-in steps)."""
    if not IS_WIN or not hwnd:
        return False
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    # HWND_TOPMOST; SWP_NOACTIVATE | SWP_NOOWNERZORDER
    return bool(user32.SetWindowPos(hwnd, wintypes.HWND(-1), int(x), int(y), int(w), int(h), 0x0010 | 0x0200))
