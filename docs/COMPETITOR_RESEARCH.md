# Competitor research (December 2026)

Sources were read on 2026-12-03. **Evidence** below is what a source actually says (paraphrased, with link).
**Decision** is what Waver does about it. Assumptions are marked as such.

## What users complain about

| Problem | Evidence | Waver decision |
|---|---|---|
| Clips silently missing / random clip failures | Trustpilot summary for Medal mentions "random clipping failures" and crashes; a reviewer says a Valorant clip was nowhere to be found ([trustpilot ie p2](https://ie.trustpilot.com/review/medal.tv?page=2), [ca p8](https://ca.trustpilot.com/review/medal.tv?page=8)) | A clip is only announced as saved after the MP4 is written **and** probed (video stream + duration). Failures are shown, never hidden. |
| Whole library lost after corruption | A Medal reviewer lost 5 years of clips when the app "corrupted" ([uk p4](https://uk.trustpilot.com/review/medal.tv?page=4)) | Clips are plain MP4/PNG files in a normal folder. The metadata DB is rebuildable by rescanning; deleting the DB loses nothing but names/favourites. |
| Overlay injection crashing games | Reviewer: Medal's overlay injects into every game and crashes Unreal 5 titles ([nz p2](https://nz.trustpilot.com/review/medal.tv?page=2)) | No injection. Capture uses documented Windows APIs (Desktop Duplication, Windows.Graphics.Capture). The optional Pulse notification is a separate always-on-top window. |
| Ads, forced accounts, auto-uploads | Medal reviews complain about ads and clips uploading despite being disabled ([ie p2](https://ie.trustpilot.com/review/medal.tv?page=2), [ca](https://ca.trustpilot.com/review/medal.tv?page=7)); Outplayed requires being logged in to open the app ([Overwolf FAQ](https://support.overwolf.com/support/solutions/articles/9000209065-outplayed-faq)) | No account, no ads, no uploads. Everything is local. |
| Clips without audio | AMD users report 4–5 of 10 replay clips with no sound ([AMD community](https://community.amd.com:443/t5/pc-drivers-software/amd-instant-replay-doesn-t-record-audio-from-time-to-time/td-p/503471)) | Live level meters per track; every track is padded with silence so it always exists and stays in sync; track state (waiting/error) is visible in the sidebar. |
| Separate mic saved as a second file | AMD saves a separate mic track as an extra .m4a; a user calls this a deal breaker ([AMD community](https://community.amd.com/t5/general-discussions/amd-instant-replay-saving-separate-tracked-audio-in-separate-m4a/td-p/631649)) | All tracks live inside one MP4. Exports can mix to one track for compatibility. |
| Hotkey conflicts | NVIDIA troubleshooting advice is to move the replay hotkey to an unused combo ([BGR](https://bgr.com/2222483/5-solutions-nvidia-instant-replay-issues/)) | Hotkeys are registered globally and a taken key is reported immediately in Settings. |
| Storage auto-delete surprises | Outplayed FAQ: if a recording was deleted without your knowledge, check storage auto-manage; favourites are protected ([Overwolf FAQ](https://support.overwolf.com/support/solutions/articles/9000209065-outplayed-faq)) | Auto-cleanup is **off** by default, previews exactly what it would remove, never touches favourites or folder items, and moves to Recently Deleted first. |
| Weak editors | A Medal reviewer calls the edit section "a big joke" ([ie p2](https://ie.trustpilot.com/review/medal.tv?page=2)); Medal relaunched its editor in Nov 2025 with uploads of music/images/SFX ([Medal changelog](https://blog.medal.tv/posts/medal-changelog-updates-2025)) | Editor with split/cut/trim, per-segment speed, per-track volume + muted ranges, text, image/GIF overlays, sound effects, colour, fades, vertical/square crops. |
| Montage ordering | A Medal user wants clips added to montages in chronological order and to see which clips were already used ([feedback #2189](https://feedback.medal.tv/2189)) | "Combine into one video" orders selected clips oldest → newest; cards show an "Edited" mark when a clip has exports. |
| Desktop/app recording | Medal users asked to record desktop and apps like Discord ([feedback #1665](https://feedback.medal.tv/1665)) | Any screen and any app window can be recorded. |

## What competitors do well

| Product | Strength (evidence) | Waver |
|---|---|---|
| Outplayed | Highlight, Full Match, Full Session and Manual capture modes; bookmarks; storage auto-manage protects favourites ([Overwolf](https://support.overwolf.com/en/support/solutions/articles/9000268210-outplayed-quick-set-up-guide)) | Replay buffer + manual recording + automatic session recording, bookmarks while recording, protected cleanup. |
| Steam Game Recording | Background recording up to 120 min, on-demand recording, timeline with player markers ([Steam help](https://help.steampowered.com/faqs/view/23B7-49AD-4A28-9590), [Yahoo/Tom's Guide](https://sg.news.yahoo.com/steam-just-got-game-changing-104513956.html)); users ask for a quick clip hotkey on top ([Steam forum](https://steamcommunity.com/groups/SteamClientBeta/discussions/5/4416424085345055847)) | Both at once: clip hotkey **and** recording with markers. Screenshots taken while recording add a marker. |
| SteelSeries Moments | Non-destructive trim, text, GIF overlays, multi-source audio edited independently, hover replay in the library ([SteelSeries](https://SteelSeries.com/moments)) | All present. |
| Insights Capture | Auto match recording, instant replay, clipping from recordings, no watermark/quality cap ([insights.gg](https://insights.gg/community/d/18-what-is-insights-capture), [blog](https://insights.gg/blog/insights-vs-medal)) | Same principles; library layout follows the Insights-style grid the user asked for. |
| Medal | One hotkey → clip, very low friction; screenshot hotkey ([au p6](https://au.trustpilot.com/review/medal.tv?page=6)) | Clip + long clip + screenshot + bookmark + record hotkeys. |

## Not verified / assumptions
- No performance benchmark against competitors was run (no Windows test machine in this environment). See PERFORMANCE.md.
- Game-event auto-clipping (kills, aces) needs per-game integrations; Waver does not claim it. See ROADMAP.md.
