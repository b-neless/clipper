"""Lifecycle test for the clip overlay (PulseCard): the window is tied to the capture session, not the app.

No pywebview here, so this runs on any OS. A fake webview records create/destroy/show/hide; win32 is forced into its
non-Windows path (no real HWND styling) so we exercise the pure lifecycle logic: nothing exists until a session starts,
a clip shows the card, and the window is closed a grace period after the session stops.
"""
import sys, time, threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import win32 as win32mod

win32mod.IS_WIN = False
win32mod.fullscreen_state = lambda: "none"

from app import main as m


class FakeEvents:
    def __init__(self):
        self.loaded_handlers = []

    def __iadd__(self, fn):  # supports `pw.events.loaded += handler`
        self.loaded_handlers.append(fn)
        return self


class FakeWindow:
    def __init__(self):
        self.events = type("E", (), {"loaded": FakeEvents()})()
        self.shows = 0
        self.hides = 0
        self.destroyed = False

    def show(self):
        self.shows += 1

    def hide(self):
        self.hides += 1

    def destroy(self):
        self.destroyed = True


class FakeWebview:
    def __init__(self):
        self.windows = []

    def create_window(self, *a, **k):
        w = FakeWindow()
        self.windows.append(w)
        return w


class FakeApp:
    def __init__(self):
        self.settings = {
            "pulse": {"enabled": True, "style": "card", "duration": 0.3, "position": "top-right",
                      "monitor": "game", "size": "normal", "animation": "slide", "show_saving": True,
                      "show_duration": True, "show_thumb": True, "storage_warning": False, "streamer": False,
                      "suppress_fullscreen": False, "persist_overlay": False},
            "clips_dir": "/tmp",
        }
        self.pulses = []

    def emit(self, event, data):
        self.pulses.append((event, data))


def make_card():
    app = FakeApp()
    card = m.PulseCard(app, FakeWebview(), "http://x/", 380, 104)
    card.TEARDOWN_GRACE = 0.25  # keep the test quick
    return app, card


def test_no_window_until_session():
    app, card = make_card()
    assert card.pw is None, "overlay must not exist while Waver is idle in the library"
    # a stray status with no session running must not create anything
    card.event("status", {"recording": False})
    assert card.pw is None
    print("idle: no overlay window ->", card.pw is None)


def test_session_creates_and_clip_shows():
    app, card = make_card()
    card.event("status", {"recording": True})          # capture session starts
    assert card.pw is not None, "session start should create the overlay window"
    pw = card.pw
    card.event("clip_saved", {"entries": [{"duration": 12}], "game": "Test"})
    assert pw.shows >= 1, "a saved clip should show the card"
    assert any(e == "pulse" for e, _ in app.pulses), "the pulse payload should be emitted for the UI"
    print("session + clip: created=%s shows=%d" % (card.pw is not None, pw.shows))
    card.hide()  # cleanup timer effect not needed; just ensure no crash
    if card.timer:
        card.timer.cancel()


def test_session_end_tears_down():
    app, card = make_card()
    card.event("status", {"recording": True})
    pw = card.pw
    assert pw is not None
    card.event("status", {"recording": False})         # session ends -> schedule teardown
    assert card.pw is not None, "overlay should linger briefly to ride out a recorder restart"
    time.sleep(card.TEARDOWN_GRACE + 0.25)
    assert card.pw is None, "overlay window should be closed after the grace period"
    assert pw.destroyed, "the window should actually be destroyed, releasing the process"
    print("session end: destroyed=%s pw cleared=%s" % (pw.destroyed, card.pw is None))


def test_restart_rides_out_grace():
    app, card = make_card()
    card.event("status", {"recording": True})
    pw = card.pw
    card.event("status", {"recording": False})         # stop...
    time.sleep(0.05)
    card.event("status", {"recording": True})          # ...and start again within the grace window (a settings restart)
    time.sleep(card.TEARDOWN_GRACE + 0.25)
    assert card.pw is pw, "a quick stop/start should keep the same overlay window, not churn it"
    assert not pw.destroyed
    print("restart within grace: same window kept ->", card.pw is pw)
    if card.timer:
        card.timer.cancel()


def test_persist_overlay_eager_and_no_teardown():
    app = FakeApp()
    app.settings["pulse"]["persist_overlay"] = True
    card = m.PulseCard(app, FakeWebview(), "http://x/", 380, 104)
    card._ensure()  # _make_pulse does this eagerly when persist_overlay is on
    pw = card.pw
    assert pw is not None
    card.event("status", {"recording": False})  # must NOT schedule a teardown when persisting
    time.sleep(0.3)
    assert card.pw is pw and not pw.destroyed, "persist_overlay should keep the window alive across sessions"
    print("persist_overlay: window kept ->", card.pw is pw)


if __name__ == "__main__":
    test_no_window_until_session()
    test_session_creates_and_clip_shows()
    test_session_end_tears_down()
    test_restart_rides_out_grace()
    test_persist_overlay_eager_and_no_teardown()
    print("\nall pulse lifecycle tests passed")
