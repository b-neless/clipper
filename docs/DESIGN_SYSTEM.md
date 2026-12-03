# Design system

The look follows the PROJECT WAVER brief: **Midnight Tide**, a deep-ocean frame lit by the luminous blue wave in the logo. Colour is reserved for what's live (recording), what's yours (track colours) and what you can act on (Glacier blue).

All values live as CSS custom properties at the top of `ui/style.css`. Themes only override tokens. Components never hard-code colours.

## Palette (from the brief)
Abyss `#04080F`, Midnight `#091421`, Deep Ocean `#10283E`, Marine `#204862`, Tidal Blue `#478BC0`, Glacier `#82BFF0`, Moonlight `#BBDFFF`, Sea Foam `#EDF8FF`. Recording `#FF637D`, success `#53D8AD`, warning `#E9B96E`.

## Colour tokens (Midnight Tide, the default)

| Token | Value | Use |
|---|---|---|
| `--bg` | `#04080F` (Abyss) | App background, with a faint Tidal Blue and Marine glow (`--atmo`) |
| `--panel` | `#091421` (Midnight) | Cards, panels, inspector, native title bar caption |
| `--surface` | `#0D1B2B` | Inputs, inner tiles |
| `--raised` | `#12243A` | Menus, toasts, selection bar |
| `--hover` | `#172C45` | Hover fill |
| `--line` | `#1B3048` | Borders, dividers, window border |
| `--text` | `#EDF8FF` (Sea Foam) | Primary text, title bar text |
| `--dim` | `#93A9C2` | Secondary text |
| `--faint` | `#7B93AD` | Tertiary text, metadata |
| `--accent` | `#82BFF0` (Glacier) | Primary actions, focus, selection |
| `--accent-2` | `#BBDFFF` (Moonlight) | Live / fresh highlights |
| `--on-accent` | `#04080F` | Text on accent buttons |
| `--rec` | `#FF637D` | Recording, errors, destructive |
| `--ok` | `#53D8AD` | Success |
| `--warn` | `#E9B96E` | Warnings, favourites |

Contrast, measured with the WCAG formula: `--text` 14.5–18.6:1, `--dim` 6.5–8.3:1 and `--faint` 4.9–6.3:1 on `--bg`, `--panel`, `--surface` and `--raised`; accent buttons 10.2:1.

The previous default, **Obsidian** (`#090A0F` background, periwinkle `#818CF8` accent), is still available as a theme.

## Logo
- Source: `brand/wave-source.png` (the luminous blue wave supplied by the owner). `python brand/make_brand.py` regenerates every size: `waver.ico` (16–256 px), tray icons, 256/512/1024 PNG tiles, white and light-background versions, installer wizard images and the UI's `ui/img/wave.png`.
- The app icon is the wave on a rounded tile shading from Deep Ocean to Abyss, with a soft Glacier glow behind the crest and a thin Tidal Blue edge so it reads on light and dark taskbars. At 32 px and below the faint strokes are dropped and the wave is brightened and enlarged so it stays a clear shape.
- The splash draws the wave once with a light sweep (the one orchestrated motion moment).
- Confirm rights to the artwork before commercial distribution (see KNOWN_ISSUES).

Track colours stay the same everywhere (library dots, meters, timeline). In Midnight Tide: Game `#5EC8F2`, Discord `#A5B4FC`, Mic `#E9B96E`, extra apps `#53D8AD`/`#F472B6`. Timeline items: text `#E9B96E`, images `#C4A5FC`, sound effects `#FB923C`. Other themes adjust these through the `--t-*` tokens.

## Themes
Midnight Tide (default), Obsidian, Midnight, AMOLED Black, Nebula, Ocean, Rose Quartz, Emerald, Monochrome, Retro CRT (scanlines and a mono font), Glacier (light), Arctic Light (light) and High contrast (black, white text, bright accents, visible borders). Users can also set a custom accent colour on any theme.

## Type
- UI: Geist, falling back to Inter, then Segoe UI Variable. Body 13.5px/1.45. Page titles 22px/650, section headings 15–16px/650. Hero title 30px/700 with −0.8px tracking.
- Numbers use `font-variant-numeric: tabular-nums` (`.num`) so timers don't jitter.
- Mono (Geist Mono or Cascadia Mono) only for paths and file names.
- Sentence case everywhere. No all-caps labels.

## Shape, space, motion
- Radius `--r` is 8px by default, adjustable from 0 to 16px. Small elements use `--r-sm` (0.7×), cards and modals `--r-lg` (1.5×).
- Density sets `--pad`, `--row` and `--card` to compact, comfortable or spacious. Card size can be S, M or L.
- Motion: `--ease` for movement, `--spring` for toasts and the selection bar. Users can choose full, reduced or off, and `prefers-reduced-motion` is respected.
- One orchestrated moment: the splash logo draws its wave once. Other motion only answers user actions (menus, toasts, page enter).

## Components
| Component | Notes |
|---|---|
| Rail | 60px icon rail, tooltips with shortcuts, active page marked by a bar and fill. The recording pill at the bottom shows buffered seconds and live level. |
| Library bar | Select-all split button, search, game filter, sort, kind tabs with counts, view toggles, Import, primary action. |
| Card | 16:9 thumbnail with source tag, duration or resolution badge, and a hover video preview. The title row has favourite and more buttons. The meta row shows age, game, track dots and status icons. The select check appears on hover or while selecting. |
| Selection bar | Floats bottom-centre with Favorite, Add to folder, Combine, Export for Discord, Copy, Delete and clear. Toasts move up above it. |
| Toast | Thumbnail or status bar, title, detail and up to two actions. Bottom right, auto-dismiss. |
| Seg control | Inline segmented buttons for small choices (quality, length, format). |
| Modal / menu / palette | `#layer` overlay, Esc closes. The palette (Ctrl+K) groups results by kind. |
| Timeline | Ruler with bookmark markers, filmstrip lane, text, image and sound lanes, audio lanes with waveforms and hatched muted ranges, trim handles and playhead. |

## Writing
Plain verbs and sentence case. Buttons say what happens ("Save last 30s", "Export for Discord"), and the toast reuses the same verb ("Exported"). Errors say what happened and what to do next. Empty states invite the next action.

## Accessibility
- Visible `:focus-visible` ring in the accent colour. Every icon button has an `aria-label`. Cards are focusable: Enter opens, Space selects, Delete deletes.
- Checked against WCAG contrast (measured, not estimated):
  - On every dark theme, `--text`, `--dim` and `--faint` reach at least 4.5:1 on `--bg`, `--panel` and `--surface`. In Obsidian, `--dim` is 6.6:1 and `--faint` 4.9:1 on `--panel`.
  - On the light themes, `--faint` reaches 4.5:1 on panels and cards, but only 4.2:1 (Glacier) and 4.5:1 (Arctic) on the page background.
