# Security and privacy

## Data
- Waver has no account, no telemetry, no analytics and no uploads. Clips never leave the PC unless you copy or share them.
- The only network calls are **update checks and downloads**: the GitHub releases API for `b-neless/clipper` at start-up and every 30 minutes, and the release installer when there's a new one. Turn them off in *Settings → Updates*. The installed app downloads nothing else; FFmpeg and all libraries ship inside the installer.
- The diagnostics zip holds logs, `settings.json`, `encoders.json`, FFmpeg logs and system info. These include your clips folder path, which contains your Windows user name, plus window titles and game names from the logs. It holds no clips. It is saved to Downloads and is never sent anywhere automatically.

## Local server
- The UI talks to Waver over HTTP on `127.0.0.1` with a random port. Every route sits under a random 16-character token in the URL path (`secrets.token_urlsafe(12)`), so other local programs and websites can't call the API without the token.
- The token is written to `%APPDATA%\Waver\instance.json` so a second launch can focus the running window. Anything running as your user can read that file. Waver doesn't defend against malware already running as you.
- File routes only serve these: library entries by ID, files in that entry's cache folder, editor assets and sound packs. Names must be plain file names (no folders, no leading dot), and only regular files are served. UI files are checked to resolve inside `ui/`.

## Updates
- **Installed copies** download `Waver-Setup.exe` from the latest GitHub release over HTTPS, then compare its SHA-256 with the release's `Waver-Setup.exe.sha256`. A mismatch deletes the file and nothing runs. Updates never install during a recording.
- **Build inputs are pinned.** The FFmpeg archive is fetched from a fixed BtbN release, and its SHA-256 must match both the publisher's checksum file and `packaging/ffmpeg.lock.json`, or the build fails.
- **Not signed yet.** The installer and `Waver.exe` aren't code-signed (see [TECHNICAL_DEBT](TECHNICAL_DEBT.md)). The hash check protects against a corrupted or swapped download, but not against someone who can publish releases on the repo. Protect `main` and releases with 2FA and branch protection.
- **Source copies** (`python clipper.py` from a ZIP) still use the zipball updater: every `.py` file is compiled before installing and the update is refused if any fails; zip entries that would escape the folder are rejected. Git checkouts never auto-update.
- The installer is per-user (`%LOCALAPPDATA%\Programs\Waver`) and never asks for admin rights.

## Capture
- No code is injected into games. Waver doesn't hook DirectX, read game memory or try to get around anti-cheat.
- Audio is captured with Windows process loopback (the same API OBS uses for app audio) and the microphone with WASAPI.
