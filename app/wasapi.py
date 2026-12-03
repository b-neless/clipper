"""Per-app audio capture using Windows' process loopback (Windows 10 2004+ / 11).

Lets us record just Discord, or everything *except* Discord, as separate tracks -
the same Windows feature OBS's "Application Audio Capture" uses. Pure ctypes, no installs.
"""

import ctypes
import uuid
from ctypes import POINTER, byref, c_long, c_uint32, c_uint64, c_ulong, c_void_p

from ctypes import wintypes

INCLUDE, EXCLUDE = 0, 1  # PROCESS_LOOPBACK_MODE_INCLUDE/EXCLUDE_TARGET_PROCESS_TREE

RATE, CHANNELS = 48000, 2
BYTES_PER_FRAME = 2 * CHANNELS

_IID_IUnknown = uuid.UUID("00000000-0000-0000-C000-000000000046").bytes_le
_IID_IAgileObject = uuid.UUID("94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90").bytes_le
_IID_Handler = uuid.UUID("41D949AB-9862-444A-80F6-C261334DA5EB").bytes_le
_IID_IAudioClient = uuid.UUID("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2").bytes_le
_IID_IAudioCaptureClient = uuid.UUID("C8ADBD64-E71E-48a0-A4DE-185C395CD317").bytes_le

E_NOINTERFACE = c_long(0x80004002).value
AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000
AUDCLNT_STREAMFLAGS_EVENTCALLBACK = 0x00040000
AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY = 0x08000000
AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM = 0x80000000
AUDCLNT_BUFFERFLAGS_SILENT = 0x2


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, raw):
        return cls.from_buffer_copy(raw)


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [("wFormatTag", wintypes.WORD), ("nChannels", wintypes.WORD),
                ("nSamplesPerSec", wintypes.DWORD), ("nAvgBytesPerSec", wintypes.DWORD),
                ("nBlockAlign", wintypes.WORD), ("wBitsPerSample", wintypes.WORD),
                ("cbSize", wintypes.WORD)]


class LOOPBACK_PARAMS(ctypes.Structure):
    _fields_ = [("TargetProcessId", wintypes.DWORD), ("ProcessLoopbackMode", ctypes.c_int)]


class ACTIVATION_PARAMS(ctypes.Structure):
    _fields_ = [("ActivationType", ctypes.c_int), ("ProcessLoopbackParams", LOOPBACK_PARAMS)]


class BLOB(ctypes.Structure):
    _fields_ = [("cbSize", c_ulong), ("pBlobData", c_void_p)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                ("r3", ctypes.c_ushort), ("blob", BLOB)]


def _method(obj, index, restype, *argtypes):
    """Get callable for vtable slot `index` of COM object pointer `obj`."""
    vtbl = ctypes.cast(c_void_p(obj), POINTER(POINTER(c_void_p)))[0]
    proto = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)
    fn = proto(vtbl[index])
    return lambda *args: fn(obj, *args)


def _release(obj):
    if obj:
        _method(obj, 2, c_ulong)()


# --- a tiny COM object implementing IActivateAudioInterfaceCompletionHandler --------------

_QI = ctypes.WINFUNCTYPE(c_long, c_void_p, c_void_p, POINTER(c_void_p))
_REF = ctypes.WINFUNCTYPE(c_ulong, c_void_p)
_DONE = ctypes.WINFUNCTYPE(c_long, c_void_p, c_void_p)


class _HandlerVtbl(ctypes.Structure):
    _fields_ = [("QueryInterface", _QI), ("AddRef", _REF), ("Release", _REF), ("ActivateCompleted", _DONE)]


class _HandlerObj(ctypes.Structure):
    _fields_ = [("lpVtbl", POINTER(_HandlerVtbl))]


_KEEP_ALIVE = []  # Windows may release the handler after we're done waiting; never free its callbacks


class _CompletionHandler:
    def __init__(self):
        _KEEP_ALIVE.append(self)
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.CreateEventW.restype = wintypes.HANDLE
        self.done = kernel32.CreateEventW(None, True, False, None)
        self._set_event = kernel32.SetEvent
        self._set_event.argtypes = [wintypes.HANDLE]

        def query_interface(this, riid, ppv):
            iid = ctypes.string_at(riid, 16)
            if iid in (_IID_IUnknown, _IID_Handler, _IID_IAgileObject):
                ppv[0] = this
                return 0
            ppv[0] = None
            return E_NOINTERFACE

        def add_ref(this):
            return 1

        def release(this):
            return 1

        def activate_completed(this, operation):
            self._set_event(self.done)
            return 0

        # keep the callbacks alive as long as this object
        self._vtbl = _HandlerVtbl(_QI(query_interface), _REF(add_ref), _REF(release), _DONE(activate_completed))
        self.obj = _HandlerObj(ctypes.pointer(self._vtbl))


class ProcessLoopback:
    """Capture one app's sound (INCLUDE) or everything but one app (EXCLUDE).

    Create, read() and close() on the same thread.
    """

    def __init__(self, pid, mode=INCLUDE):
        ole32 = ctypes.WinDLL("ole32")
        ole32.CoInitializeEx.argtypes = [c_void_p, wintypes.DWORD]
        ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
        self._kernel32 = ctypes.WinDLL("kernel32")
        self._kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self._kernel32.CreateEventW.restype = wintypes.HANDLE
        self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self.client = self.capture = None
        self.event = None

        params = ACTIVATION_PARAMS(1, LOOPBACK_PARAMS(pid, mode))  # 1 = PROCESS_LOOPBACK
        pv = PROPVARIANT()
        pv.vt = 65  # VT_BLOB
        pv.blob.cbSize = ctypes.sizeof(params)
        pv.blob.pBlobData = ctypes.cast(ctypes.pointer(params), c_void_p)

        handler = _CompletionHandler()
        activate = ctypes.WinDLL("Mmdevapi").ActivateAudioInterfaceAsync
        activate.argtypes = [wintypes.LPCWSTR, POINTER(GUID), POINTER(PROPVARIANT), c_void_p, POINTER(c_void_p)]
        activate.restype = ctypes.HRESULT
        operation = c_void_p()
        iid_client = GUID.of(_IID_IAudioClient)
        activate("VAD\\Process_Loopback", byref(iid_client), byref(pv),
                 ctypes.addressof(handler.obj), byref(operation))
        try:
            if self._kernel32.WaitForSingleObject(handler.done, 5000) != 0:
                raise OSError("Windows didn't start the app audio capture in time")
            hr, unknown = c_long(), c_void_p()
            _method(operation.value, 3, ctypes.HRESULT, POINTER(c_long), POINTER(c_void_p))(byref(hr), byref(unknown))
            if hr.value < 0:
                raise OSError(f"App audio capture failed (0x{hr.value & 0xFFFFFFFF:08X})")
            client = c_void_p()
            _method(unknown.value, 0, ctypes.HRESULT, POINTER(GUID), POINTER(c_void_p))(byref(iid_client), byref(client))
            _release(unknown.value)
            self.client = client.value
        finally:
            _release(operation.value)
            self._kernel32.CloseHandle(handler.done)

        fmt = WAVEFORMATEX(1, CHANNELS, RATE, RATE * BYTES_PER_FRAME, BYTES_PER_FRAME, 16, 0)
        initialize = _method(self.client, 3, ctypes.HRESULT, ctypes.c_int, wintypes.DWORD, ctypes.c_longlong,
                             ctypes.c_longlong, POINTER(WAVEFORMATEX), c_void_p)
        base = AUDCLNT_STREAMFLAGS_LOOPBACK | AUDCLNT_STREAMFLAGS_EVENTCALLBACK
        # Microsoft's ApplicationLoopback sample uses `base`; the extra flags are a fallback.
        for flags in (base, base | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY):
            try:
                initialize(0, flags, 2_000_000, 0, byref(fmt), None)
                break
            except OSError:
                if flags != base:
                    raise
        self.event = self._kernel32.CreateEventW(None, False, False, None)
        _method(self.client, 13, ctypes.HRESULT, wintypes.HANDLE)(self.event)
        capture = c_void_p()
        iid_capture = GUID.of(_IID_IAudioCaptureClient)
        _method(self.client, 14, ctypes.HRESULT, POINTER(GUID), POINTER(c_void_p))(byref(iid_capture), byref(capture))
        self.capture = capture.value
        self._get_buffer = _method(self.capture, 3, ctypes.HRESULT, POINTER(c_void_p), POINTER(c_uint32),
                                   POINTER(wintypes.DWORD), POINTER(c_uint64), POINTER(c_uint64))
        self._release_buffer = _method(self.capture, 4, ctypes.HRESULT, c_uint32)
        self._next_packet = _method(self.capture, 5, ctypes.HRESULT, POINTER(c_uint32))
        _method(self.client, 10, ctypes.HRESULT)()  # Start

    def read(self, timeout_ms=100):
        """Wait for sound and return the PCM bytes captured (may be b"")."""
        self._kernel32.WaitForSingleObject(self.event, timeout_ms)
        chunks = []
        size = c_uint32()
        while True:
            self._next_packet(byref(size))
            if not size.value:
                break
            data, frames, flags = c_void_p(), c_uint32(), wintypes.DWORD()
            self._get_buffer(byref(data), byref(frames), byref(flags), None, None)
            n = frames.value * BYTES_PER_FRAME
            if flags.value & AUDCLNT_BUFFERFLAGS_SILENT or not data.value:
                chunks.append(bytes(n))
            else:
                chunks.append(ctypes.string_at(data.value, n))
            self._release_buffer(frames.value)
        return b"".join(chunks)

    def close(self):
        try:
            if self.client:
                _method(self.client, 11, ctypes.HRESULT)()  # Stop
        except OSError:
            pass
        _release(self.capture)
        _release(self.client)
        self.capture = self.client = None
        if self.event:
            self._kernel32.CloseHandle(self.event)
            self.event = None
