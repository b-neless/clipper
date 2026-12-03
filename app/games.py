"""Knowing which game you're playing: known titles + where the program is installed.

Detection is deliberately simple and safe: it only looks at the focused window's program
name and folder (no injection, no memory reading). Users can add or ignore any program.
"""

import re
import threading
import time
from pathlib import PureWindowsPath

from . import win32
from .util import IS_WIN, safe_name

KNOWN_GAMES = {
    "robloxplayerbeta.exe": "Roblox", "robloxstudiobeta.exe": "Roblox Studio", "windows10universal.exe": "Roblox",
    "javaw.exe": "Minecraft", "minecraft.windows.exe": "Minecraft", "lunar client.exe": "Minecraft",
    "fortniteclient-win64-shipping.exe": "Fortnite", "valorant-win64-shipping.exe": "Valorant",
    "cs2.exe": "Counter-Strike 2", "csgo.exe": "CS:GO", "r5apex.exe": "Apex Legends", "r5apex_dx12.exe": "Apex Legends",
    "league of legends.exe": "League of Legends", "rocketleague.exe": "Rocket League", "overwatch.exe": "Overwatch",
    "cod.exe": "Call of Duty", "cod24-cod.exe": "Call of Duty", "codmw.exe": "Call of Duty", "blackops6.exe": "Call of Duty",
    "gta5.exe": "GTA V", "gta5_enhanced.exe": "GTA V", "playgtav.exe": "GTA V",
    "rainbowsix.exe": "Rainbow Six Siege", "rainbowsix_vulkan.exe": "Rainbow Six Siege",
    "dota2.exe": "Dota 2", "eldenring.exe": "Elden Ring", "cyberpunk2077.exe": "Cyberpunk 2077",
    "destiny2.exe": "Destiny 2", "pubg.exe": "PUBG", "tslgame.exe": "PUBG", "marvel-win64-shipping.exe": "Marvel Rivals",
    "deadlock.exe": "Deadlock", "helldivers2.exe": "Helldivers 2", "bf2042.exe": "Battlefield 2042", "bf6.exe": "Battlefield 6",
    "rust.exe": "Rust", "rustclient.exe": "Rust", "terraria.exe": "Terraria", "stardew valley.exe": "Stardew Valley",
    "among us.exe": "Among Us", "fallguys_client_game.exe": "Fall Guys", "brawlhalla.exe": "Brawlhalla",
    "rocketleague-win64-shipping.exe": "Rocket League", "thefinals.exe": "The Finals", "discovery.exe": "The Finals",
    "escapefromtarkov.exe": "Escape from Tarkov", "deadbydaylight-win64-shipping.exe": "Dead by Daylight",
    "phasmophobia.exe": "Phasmophobia", "lethal company.exe": "Lethal Company", "repo.exe": "R.E.P.O.",
    "palworld-win64-shipping.exe": "Palworld", "osu!.exe": "osu!", "geometrydash.exe": "Geometry Dash",
    "hollow_knight.exe": "Hollow Knight", "hollow knight silksong.exe": "Hollow Knight: Silksong",
    "starfield.exe": "Starfield", "skyrimse.exe": "Skyrim", "fifa.exe": "EA FC", "fc25.exe": "EA FC 25", "fc26.exe": "EA FC 26",
    "streetfighter6.exe": "Street Fighter 6", "tekken8.exe": "Tekken 8", "warframe.x64.exe": "Warframe",
    "arc raiders.exe": "Arc Raiders", "pioneergame.exe": "Arc Raiders", "mcc-win64-shipping.exe": "Halo MCC",
    "halo infinite.exe": "Halo Infinite", "wow.exe": "World of Warcraft", "diablo iv.exe": "Diablo IV",
    "poe2.exe": "Path of Exile 2", "pathofexile_x64.exe": "Path of Exile", "genshinimpact.exe": "Genshin Impact",
    "zenlesszonezero.exe": "Zenless Zone Zero", "starrail.exe": "Honkai: Star Rail", "wuthering waves.exe": "Wuthering Waves",
    "sotgame.exe": "Sea of Thieves", "witcher3.exe": "The Witcher 3", "bg3.exe": "Baldur's Gate 3", "bg3_dx11.exe": "Baldur's Gate 3",
    "hogwartslegacy.exe": "Hogwarts Legacy", "re4.exe": "Resident Evil 4", "monsterhunterwilds.exe": "Monster Hunter Wilds",
}
BROWSERS = {"chrome.exe": "Chrome", "msedge.exe": "Edge", "firefox.exe": "Firefox", "opera.exe": "Opera",
            "opera_gx.exe": "Opera GX", "brave.exe": "Brave", "arc.exe": "Arc", "vivaldi.exe": "Vivaldi"}
APPS = {"discord.exe": "Discord", "spotify.exe": "Spotify", "explorer.exe": "Desktop", "code.exe": "VS Code",
        "obs64.exe": "OBS", "blender.exe": "Blender", "photoshop.exe": "Photoshop", "steamwebhelper.exe": "Steam",
        "steam.exe": "Steam", "epicgameslauncher.exe": "Epic Games", "python.exe": "Desktop", "pythonw.exe": "Desktop",
        "windowsterminal.exe": "Terminal", "cmd.exe": "Terminal", "powershell.exe": "Terminal", "pwsh.exe": "Terminal",
        "conhost.exe": "Terminal", "taskmgr.exe": "Task Manager", "systemsettings.exe": "Settings", "waver.exe": "Waver",
        "applicationframehost.exe": "Desktop", "searchhost.exe": "Desktop", "startmenuexperiencehost.exe": "Desktop",
        "shellexperiencehost.exe": "Desktop", "lockapp.exe": "Desktop", "msedgewebview2.exe": "Desktop"}
GAME_FOLDERS = re.compile(r"\\(steamapps\\common|epic games|riot games|xboxgames|gog galaxy\\games|ubisoft game launcher\\games|"
                          r"ea games|battle\.net|roblox\\versions)\\", re.I)
# Not "Program Files\WindowsApps": every Microsoft Store app (Terminal, Photos...) lives there, not just games.
# Game Pass installs to XboxGames by default; anything else can be added in Settings → Games.


class GameDetector:
    """Watches the focused window and works out which game (if any) is being played."""

    def __init__(self, settings, on_change):
        self.settings = settings
        self.on_change = on_change
        self.current = None      # {"name", "exe", "since"} or None
        self.last_app = None     # name of whatever app was focused last (game or not)
        self._stop = threading.Event()

    def classify(self, proc):
        """(name, is_game) for a foreground process dict."""
        exe = (proc.get("exe") or "").lower()
        if not exe:
            return None, False
        if exe in {e.lower() for e in self.settings["ignored_exes"]}:
            return None, False
        for g in self.settings["games"]:
            if g["exe"].lower() == exe:
                return g["name"], True
        if exe in KNOWN_GAMES:
            return KNOWN_GAMES[exe], True
        if exe in BROWSERS:
            return BROWSERS[exe], False
        if exe in APPS:
            return APPS[exe], False
        path = proc.get("path") or ""
        if path and GAME_FOLDERS.search(path):
            folder = PureWindowsPath(path).parent.name
            title = proc.get("title") or folder or exe.rsplit(".", 1)[0]
            return safe_name(title, folder or "Game", 40), True
        title = proc.get("title") or exe.rsplit(".", 1)[0]
        return safe_name(title, "Desktop", 40), False

    def label_for_clip(self):
        """What to name a clip right now: the current game, else the focused app."""
        if self.current:
            return self.current["name"]
        if not IS_WIN:
            return "Demo Game"
        name, _ = self.classify(win32.foreground_process())
        return name or "Desktop"

    def run(self):
        threading.Thread(target=self._loop, daemon=True, name="games").start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        miss = 0
        while not self._stop.wait(2.0):
            try:
                proc = win32.foreground_process() if IS_WIN else {"exe": "demo.exe", "title": "Demo Game"}
                name, is_game = self.classify(proc) if IS_WIN else ("Demo Game", True)
                self.last_app = name
                if is_game:
                    miss = 0
                    if not self.current or self.current["exe"] != proc["exe"]:
                        old, self.current = self.current, {"name": name, "exe": proc["exe"], "since": time.time()}
                        self.on_change(old, self.current)
                elif self.current:
                    # Alt-tabbing out isn't quitting: only end the game once its process is gone.
                    running = any(p["exe"].lower() == self.current["exe"].lower() for p in win32.processes()) if IS_WIN else True
                    miss = 0 if running else miss + 1
                    if miss >= 3:
                        old, self.current = self.current, None
                        self.on_change(old, None)
            except Exception:
                pass
