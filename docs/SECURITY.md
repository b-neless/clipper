# Security and privacy

## Data
- Waver has no account, no telemetry, no analytics and no uploads. Clips never leave the PC unless you copy or share them.
- The only network calls are **update checks**: the GitHub API for `b-neless/clipper` at start-up and every 30 minutes, which you can turn off in *Settings → Updates*. On first run it also installs Python packages with `pip`, and installs FFmpeg with `winget` only if you click the button.
- The diagnostics zip holds logs, `settings.json`, `encoders.json`, FFmpeg logs and system info. These include your clips folder path, which contains your Windows user name, plus window titles and game names from the logs. It holds no clips. It is saved to Downloads and is never sent anywhere automatically.

## Local server
- The UI talks to Waver over HTTP on `127.0.0.1` with a random port. Every route sits under a random 16-character token in the URL path (`secrets.token_urlsafe(12)`), so other local programs and websites can't call the API without the token.
- The token is written to `%APPDATA%\Waver\instance.json` so a second launch can focus the running window. Anything running as your user can read that file. Waver doesn't defend against malware already running as you.
- File routes only serve these: library entries by ID, files in that entry's cache folder, editor assets and sound packs. Names must be plain file names (no folders, no leading dot), and only regular files are served. UI files are checked to resolve inside `ui/`.

## Updates
- Updates are downloaded over HTTPS from GitHub's zipball API. Before installing, every `.py` file is compiled, and the whole update is refused if any file fails.
- Entries in the zip that would escape the app folder (`..`, absolute paths) are rejected.
- Updates aren't signed. Anyone who can push to `main` can ship code to every installed copy, so protect the repo with 2FA and branch protection. Git checkouts never auto-update.

## Capture
- No code is injected into games. Waver doesn't hook DirectX, read game memory or try to get around anti-cheat.
- Audio is captured with Windows process loopback (the same API OBS uses for app audio) and the microphone with WASAPI.
