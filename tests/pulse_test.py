"""Tests for the clip overlay (PulseCard): one window, created up front on the GUI thread (creating it on demand from a
background thread produced a white box), kept hidden until a clip shows it. The window is fully opaque and rounded with a
Win32 region, so it never relies on WebView2 transparency - that Win32/WebView2 rendering can't be exercised on Linux.

No pywebview here, so this runs on any OS. A fake webview records create/show/hide; win32 is forced into its non-Windows
path so we exercise the pure show/hide logic (the opaque-present/slide path is Windows-only and is skipped here).
"""
import sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import win32 as win32mod

win32mod.IS_WIN = False
win32mod.fullscreen_state = lambda: "none"

from app import main as m


class FakeEvents:
    def __iadd__(self, fn):  # supports `pw.events.loaded += handler`
        return self


class FakeWindow:
    def __init__(self):
        self.events = type("E", (), {"loaded": FakeEvents()})()
        self.shows = 0
        self.hides = 0

    def show(self):
        self.shows += 1

    def hide(self):
        self.hides += 1


class FakeWebview:
    def __init__(self):
        self.created = 0

    def create_window(self, *a, **k):
        self.created += 1
        return FakeWindow()


class FakeApp:
    def __init__(self):
        self.settings = {
            "pulse": {"enabled": True, "style": "card", "duration": 0.3, "position": "top-right",
                      "monitor": "game", "size": "normal", "animation": "slide", "show_saving": True,
                      "show_duration": True, "show_thumb": True, "storage_warning": False, "streamer": False,
                      "suppress_fullscreen": False},
            "clips_dir": "/tmp",
        }
        self.pulses = []

    def emit(self, event, data):
        self.pulses.append((event, data))


def make_card():
    app = FakeApp()
    wv = FakeWebview()
    card = m.PulseCard(app, wv, "http://x/", 380, 104)
    return app, wv, card


def test_window_made_once_up_front():
    app, wv, card = make_card()
    card._ensure()
    assert card.pw is not None and wv.created == 1, "the overlay window is created up front"
    card._ensure()  # idempotent: never a second window
    assert wv.created == 1, "a second _ensure must not create another window"
    print("created up front, idempotent ->", wv.created)


def test_clip_shows_and_emits():
    app, wv, card = make_card()
    card._ensure()
    card.event("clip_saved", {"entries": [{"duration": 12}], "game": "Test"})
    assert card.pw.shows >= 1, "a saved clip should show the card"
    assert any(e == "pulse" for e, _ in app.pulses), "the pulse payload should be emitted for the overlay page"
    print("clip shows the card ->", card.pw.shows)
    if card.timer:
        card.timer.cancel()


def test_status_is_a_noop():
    app, wv, card = make_card()
    card._ensure()
    before = card.pw.shows
    card.event("status", {"recording": True})   # status is not a card event: it must not show or churn the window
    card.event("status", {"recording": False})
    assert card.pw.shows == before and wv.created == 1
    print("status events ignored ->", card.pw.shows, wv.created)


def test_sound_only_style_does_not_show():
    app, wv, card = make_card()
    card._ensure()
    app.settings["pulse"]["style"] = "sound"
    card.event("clip_saved", {"entries": [{}], "game": "Test"})
    assert card.pw.shows == 0, "the sound-only style shows no card (the clip sound is played separately)"
    print("sound-only shows no card ->", card.pw.shows)


if __name__ == "__main__":
    test_window_made_once_up_front()
    test_clip_shows_and_emits()
    test_status_is_a_noop()
    test_sound_only_style_does_not_show()
    print("\nall pulse tests passed")
