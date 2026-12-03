# Third-party software in Waver

Waver's installer includes the following software. Each keeps its own licence.

## FFmpeg (video engine)
- What it does in Waver: captures the screen and windows, encodes recordings, saves clips, renders exports.
- Build: BtbN/FFmpeg-Builds, FFmpeg 8.1, "gpl-shared" variant for 64-bit Windows. The exact archive, tag and SHA-256
  are in `ffmpeg\SOURCE.json` in the install folder and in `packaging/ffmpeg.lock.json` in Waver's repository.
- Licence: GNU General Public License version 3 (this build enables GPL components such as libx264).
  The full text is in `ffmpeg\LICENSE.txt` in the install folder.
- Source code: FFmpeg source is at https://ffmpeg.org/download.html and https://git.ffmpeg.org/ffmpeg.git.
  The build scripts, with every library and the exact versions used, are at https://github.com/BtbN/FFmpeg-Builds.
  Waver runs FFmpeg as a separate program and doesn't modify it.

## Python and libraries (bundled inside Waver.exe by PyInstaller)
| Component | Licence |
|---|---|
| CPython | PSF License |
| pywebview | BSD 3-Clause |
| pythonnet, clr_loader | MIT |
| PyAudioWPatch (PortAudio) | MIT |
| pystray | LGPL-3.0 |
| Pillow | MIT-CMU (HPND) |
| psutil | BSD 3-Clause |
| PyInstaller bootloader | GPL-2.0 with bootloader exception |

## Microsoft Edge WebView2
Waver draws its interface with the WebView2 runtime that ships with Windows 10 and 11. It isn't included in the installer.
