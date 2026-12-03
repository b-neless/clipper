# Design system

The look follows the PROJECT WAVER brief ("Obsidian") and the Insights Capture library layout the brief referenced: a dark, quiet frame with one periwinkle accent. Colour is reserved for what's live (recording), what's yours (track colours) and what you can act on.

All values live as CSS custom properties at the top of `ui/style.css`. Themes only override tokens. Components never hard-code colours.

## Colour tokens (Obsidian)

| Token | Value | Use |
|---|---|---|
| `--bg` | `#090A0F` | App background |
| `--panel` | `#101218` | Cards, panels, inspector |
| `--surface` | `#161922` | Inputs, inner tiles |
| `--raised` | `#1D2230` | Menus, toasts, selection bar |
| `--hover` | `#232838` | Hover fill |
| `--line` | `#292E3B` | Borders, dividers |
| `--text` | `#F3F5FA` | Primary text |
| `--dim` | `#929AAA` | Secondary text |
| `--faint` | `#7A8294` | Tertiary text, metadata |
| `--accent` | `#818CF8` | Primary actions, focus, selection |
| `--accent-2` | `#67E8F9` | Live / fresh highlights |
| `--rec` | `#FF5A6E` | Recording, errors, destructive |
| `--ok` | `#34D399` | Success |
| `--warn` | `#FBBF24` | Warnings, favourites |

Track colours stay the same everywhere (library dots, meters, timeline): Game `#67E8F9`, Discord `#A5B4FC`, Mic `#FBBF24`, extra apps `#34D399`/`#F472B6`. Timeline item colours: text `#FBBF24`, images `#C084FC`, sound effects `#FB923C`.

## Themes
Obsidian (default), Midnight, AMOLED Black, Nebula, Ocean, Rose Quartz, Emerald, Monochrome, Retro CRT (scanlines and a mono font), Glacier (light) and Arctic Light (light). Users can also set a custom accent colour on any theme.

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
