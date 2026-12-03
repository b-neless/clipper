# Product vision

## One line
Waver keeps your best moments without getting in the way of the game, and gets them ready to share in seconds.

## Who it's for
PC players who clip to share with friends on Discord, to post on TikTok, Shorts or YouTube, or to review their own play. They want three things: the clip key should always work, clips should be easy to find, and small edits (trim, mute a friend, add a caption, go vertical) should take seconds.

## Principles
These are the rules every change is checked against.

1. **Never lose a moment.** A clip is only reported as saved after the MP4 is written and probed. Failures are shown, never hidden. Interrupted recordings are recovered on the next start. Deleting goes to Recently Deleted first.
2. **Local first.** No account, no ads, no telemetry, no uploads. Clips are ordinary files in a normal folder, and the library database can always be rebuilt from them.
3. **Stay out of the game.** No injection, overlay hooks or anti-cheat workarounds. Capture uses documented Windows APIs, and exports run one at a time.
4. **Honest software.** No fake buttons, progress bars or numbers. Every metric on the Performance page comes from FFmpeg or the OS. If something isn't built yet, it isn't shown as built.
5. **Fast paths first.** Clip key, then toast with *Edit* and *Copy*, then paste into Discord. Quick trim needs no re-encode. *For Discord* is one click.
6. **Customizable, with good defaults.** Every key, length, quality option and sound can be changed. A first-run preset picks sensible values for the PC.

## What Waver is not
- Not a streaming tool or a social network.
- Not an automatic highlight detector. Per-game kill and ace detection needs game integrations, which Waver doesn't have (see the roadmap).
- Not cross-platform for capture. It runs on Linux and macOS only in *preview mode*, which is meant for development.
