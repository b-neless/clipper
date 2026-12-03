# Clipper

Your own game clipper and clip editor for Windows. Clipper keeps recording in the background, and when something good happens you press **F9** to save the last 30 seconds. You can then trim it, cut out parts, mute your mic or Discord for a few seconds, add text and export it.

## What it does

- **Replay buffer:** saves the last 15 seconds to 5 minutes when you press your hotkey, even while you're in a game.
- **Several screens at once:** one press saves a separate video for each screen you picked.
- **Single app windows:** records just Roblox, Minecraft or a browser window, even when other windows are on top of it.
- **Separate audio tracks:** *Game & PC*, *Discord* and *Mic* are each saved on their own track, plus any other app you add.
- **Editor:** lets you
  - split, cut parts out and trim the start and end
  - change each track's volume, mute a track completely or for a range you drag over
  - add text and make a vertical 9:16 version for TikTok, Shorts or Reels
- **Library:** your clips sorted by game, with favorites, search, rename and delete (deleted clips go to the Recycle Bin).
- **Auto-update:** when new commits are pushed to this repo, Clipper installs them the next time it starts. While it's open it also shows a *Restart to update* button.

## Install (one time)

1. Install **Python 3.10 or newer** from [python.org](https://www.python.org/downloads/). Tick **"Add python.exe to PATH"** in the installer.
2. Install **FFmpeg** by opening a terminal and running:
   ```
   winget install Gyan.FFmpeg
   ```
   If you skip this, Clipper offers an **Install FFmpeg** button when it opens.
3. Download this repo with **Code → Download ZIP** and unzip it anywhere, for example to `Documents\Clipper`.
4. Open a terminal in that folder and run:
   ```
   python clipper.py
   ```
   The first start installs the Python packages it needs, which takes about a minute.

After that, double-click **Clipper.bat** to open it without a console window. You can also turn on *Settings → Open Clipper when Windows starts*.

## Use it

- Press **F9** in game to save a clip. You can change the key in Settings.
- Your clips are saved in `Videos\Clipper\<Game name>\` as normal MP4 files.
- Click a clip to edit it. Press **Space** to play, **S** to split, **Delete** to cut the selected part, and drag across a track to mute that part. *Shortcuts* in the editor lists the rest.

## Making changes

Clipper updates itself from `b-neless/clipper` on GitHub, from the `main` branch.

- Edit the code in a **git clone** of the repo and push to `main`.
- Every copy that was downloaded as a ZIP picks the change up the next time it starts.
- A git clone (a folder with `.git` in it) never auto-updates, so it won't overwrite work you haven't pushed yet. Use `git pull` there instead.
- An update that contains a Python syntax error is refused, so one broken push can't break everyone's copy.

If the repo is ever made private, each PC needs a GitHub token in an environment variable called `CLIPPER_GITHUB_TOKEN` for updates to keep working.

## How it works

| Part | File |
|---|---|
| Launcher, auto-update, package install | `clipper.py`, `app/updater.py`, `app/bootstrap.py` |
| Replay buffer (FFmpeg per screen/window, 1-second pieces) | `app/recorder.py` |
| Screen capture | FFmpeg `ddagrab` (Desktop Duplication) |
| Window capture | FFmpeg 8.1+ `gfxcapture` (Windows.Graphics.Capture) |
| Per-app audio (Discord vs everything else) | `app/wasapi.py`, Windows process loopback |
| Mic | `app/audio.py` using `pyaudiowpatch` |
| Editor export | `app/editor.py` |
| App window and UI | `app/main.py` (pywebview), `ui/` |

Logs are in `%APPDATA%\Clipper\clipper.log`.

## Troubleshooting

- **F9 does nothing while a game is open:** another app is probably using that key, such as the NVIDIA overlay or Discord. Pick another key in Settings. If the game runs as administrator, run Clipper as administrator too.
- **A window records as black:** make sure it isn't minimized. Some anti-cheat games block window capture; record the whole screen instead.
- **No "Discord" track:** separate app audio needs Windows 10 version 2004 or newer.
- **App windows are greyed out:** update FFmpeg with `winget upgrade Gyan.FFmpeg`. Window capture needs version 8.1 or newer.
