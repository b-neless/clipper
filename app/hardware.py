"""Smart Setup: what this PC has, and the recording settings that suit it.

Everything here is measured or read from Windows, never guessed from a brand name: the encoder list comes
from FFmpeg actually encoding test frames with each GPU encoder at start-up (ffmpeg_tools.detect_encoders).
"""

import logging
import os
import platform

from .util import IS_WIN

log = logging.getLogger("hardware")

try:
    import psutil
except ImportError:
    psutil = None

GPU_CLASS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
HW_ENCODERS = ("nvenc", "amf", "qsv")


def _reg(root, path, name):
    import winreg
    try:
        with winreg.OpenKey(root, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def cpu_name():
    if IS_WIN:
        import winreg
        name = _reg(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString")
        if name:
            return " ".join(str(name).split())
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "Unknown processor"


def gpus():
    """Display adapters Windows knows about, with dedicated memory where the driver reports it."""
    if not IS_WIN:
        return []
    import winreg
    out = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, GPU_CLASS) as cls:
            for i in range(32):
                try:
                    sub = winreg.EnumKey(cls, i)
                except OSError:
                    break
                if not sub.isdigit():
                    continue
                name = _reg(winreg.HKEY_LOCAL_MACHINE, f"{GPU_CLASS}\\{sub}", "DriverDesc")
                if not name or "basic" in str(name).lower() or "remote" in str(name).lower():
                    continue
                mem = _reg(winreg.HKEY_LOCAL_MACHINE, f"{GPU_CLASS}\\{sub}", "HardwareInformation.qwMemorySize")
                if isinstance(mem, bytes):
                    mem = int.from_bytes(mem[:8], "little")
                driver = _reg(winreg.HKEY_LOCAL_MACHINE, f"{GPU_CLASS}\\{sub}", "DriverVersion")
                out.append({"name": str(name), "memory": int(mem) if isinstance(mem, int) else None, "driver": driver})
    except OSError:
        pass
    seen, unique = set(), []
    for g in out:
        if g["name"] not in seen:
            seen.add(g["name"])
            unique.append(g)
    return unique


def summary(ff, screens):
    ram = psutil.virtual_memory().total if psutil else None
    battery = None
    if psutil:
        try:
            b = psutil.sensors_battery()
            battery = {"percent": round(b.percent), "plugged": bool(b.power_plugged)} if b else None
        except Exception:
            battery = None
    enc = ff.working.get("h264") or {}
    return {
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "cpu": cpu_name(), "cores": os.cpu_count() or 1, "ram": ram, "gpus": gpus(), "battery": battery,
        "screens": [{"label": s["label"], "width": s["width"], "height": s["height"]} for s in screens or []],
        "encoders": {codec: sorted(v) for codec, v in ff.working.items()},
        "hardware_encoder": next((k for k in HW_ENCODERS if k in enc), None),
        "gpu_resize": bool(getattr(ff, "gpu_scale", False)),
    }


def recommend(hw):
    """Reliable, good-looking footage without a big hit to the game. Not the most demanding thing possible."""
    reasons = []
    enc = hw.get("hardware_encoder")
    tallest = max([s["height"] for s in hw.get("screens", [])] or [1080])
    names = {"nvenc": "NVIDIA NVENC", "amf": "AMD AMF", "qsv": "Intel Quick Sync"}
    if enc:
        # Resizing a bigger screen down to 1080p is only light if the graphics card can do it (tested at start-up).
        # Otherwise every frame goes to the processor and back, which makes games stutter: record native instead.
        res = "1080" if tallest > 1080 and hw.get("gpu_resize") else "native"
        out = {"encoder": enc, "codec": "h264", "fps": 60, "resolution": res, "quality": "high"}
        reasons.append(f"{names[enc]} passed a real encoding test, so the GPU does the recording work.")
        if res == "1080":
            reasons.append("1080p at 60 FPS in H.264, resized on the graphics card: sharp, smooth, and plays everywhere.")
        elif tallest > 1080:
            reasons.append(f"Your screen's own {tallest}p at 60 FPS. Resizing to 1080p would happen on the processor "
                           "on this PC, which can make games stutter.")
        else:
            reasons.append("Your screen's own resolution at 60 FPS in H.264, which plays everywhere.")
    else:
        heavy = hw.get("cores", 1) >= 8
        out = {"encoder": "x264", "codec": "h264", "fps": 30, "resolution": "1080" if heavy else "720", "quality": "medium"}
        reasons.append("No GPU encoder passed the test, so the processor records. "
                       + ("1080p at 30 FPS keeps that light." if heavy else "720p at 30 FPS keeps that light on this PC."))
    bat = hw.get("battery")
    if bat and not bat["plugged"]:
        out["fps"] = min(out["fps"], 30)
        reasons.append("Running on battery right now, so 30 FPS saves power. Re-run this when plugged in.")
    return {"settings": out, "reasons": reasons}
