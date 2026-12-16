# ChatGPT Web2API Console: Design System

Design intent: a calm, structured operations console that makes account health and request failures obvious at a glance, built on Isometricon tokens.

Source tokens come from the Isometricon guideline (`isometricon.com`). The implementation lives in `web2api/admin/styles.css`; components use semantic tokens only.

## 1. Context and goals

- Audience: people who run the gateway (single operator or small team).
- Surface: admin console at `/admin/` (desktop first, fully usable at 390 px wide).
- Goals: add accounts in under a minute, see why a request failed, copy client config without reading docs.

## 2. Tokens and foundations

### Typography

| Token | Value |
|---|---|
| `font.family.primary` | `Outfit, Outfit Fallback` (+ system stack) |
| `font.size.base` / `font.weight.base` / `font.lineHeight.base` | `16px` / `400` / `25.6px` |
| `font.size.xs … 4xl` | `14 · 16 · 18 · 20 · 24 · 28 · 48 · 56 px` |

Usage: page title `2xl`, card title `lg`, sub-heading `md`, body `sm`, meta/labels/tables `xs`, login hero `4xl` (`3xl` below 900 px).

### Color

| Token | Value | Use |
|---|---|---|
| `color.text.primary` | `lab(3.00391 0.421643 -2.14076)` | Body text, focus ring |
| `color.text.secondary` | `lab(48.496 0 0)` | Meta, hints, inactive nav (4.7:1 on raised) |
| `color.text.tertiary` | `lab(98.26 0 0)` | Text on dark surfaces |
| `color.text.inverse` | `lab(47.7841 -0.393182 -10.0268)` | Info badges |
| `color.surface.base` | `#000000` | Primary button, active nav, hero |
| `color.surface.muted` | `lab(98.8483 0.0524819 0.759542)` | Page background |
| `color.surface.raised` | `lab(100 0 0)` | Cards, dialogs, inputs |
| `color.surface.strong` | `oklab(0.556 0 0 / 0.3)` | Modal scrim |
| `color.border.default` | `lab(90.952 0 0)` | Card and control borders |
| `color.border.muted` | `oklab(0.15 0.0017 -0.0098 / 0.1)` | Hover overlay, chart track |

Status extension (not in the brand palette, each pair ≥ 4.5:1): `color.status.{success,warning,danger,info}.{fg,bg}`.
Dark theme remaps the same semantic tokens; components never branch on theme.

### Spacing, radius, shadow, motion

- Spacing `space.1…8` = `4 · 8 · 12 · 16 · 20 · 24 · 32 · 40 px`. No other gaps are allowed.
- Radius: `xs 8` (skeleton), `sm 14` (inputs, notices, code), `md 24` (cards, dialogs), `lg` pill (buttons, badges, nav, tabs).
- Shadow: `shadow.2` resting card, `shadow.3` hover/raised primary, `shadow.4` dialog/drawer/toast, `shadow.1` reserved for highlighted focus surfaces.
- Motion: `instant 150ms` press, `fast 180ms` hover/toggle, `normal 220ms` dialog, `slow 300ms` drawer/sidebar. All motion is off under `prefers-reduced-motion`.

## 3. Components

Every interactive component defines: default, hover, focus-visible, active, disabled, loading, error.

| Component | Anatomy | States |
|---|---|---|
| Button (`.btn`, `.primary`, `.danger`, `.quiet`, `.sm`, `.icon-only`) | icon + label, min height 40 (32 small) | hover overlay `border.muted`; focus-visible 2 px `text.primary` outline + 2 px offset; active 1 px press; disabled 45 % opacity, `not-allowed`; loading `aria-busy` spinner, label hidden, click blocked; error: `.danger` variant |
| Input / select / textarea | label above, hint below, error text below | hover secondary border; focus border + 3 px ring; `aria-invalid` danger border + `role=alert` message; disabled 55 % |
| Switch | native checkbox `role=switch` + visible label | checked = `surface.base`; focus ring; disabled |
| Card | head (title, description, action) + body | hover lift on `.interactive`; `.is-error` danger border |
| Badge | dot + text | ok / warn / err / neutral / info |
| Notice | title + body + optional action | info / ok / warn / err |
| Table | sr-only caption, `th scope=col` | clickable rows are focusable (`Enter`/`Space`), hover tint; ≤ 640 px rows stack as label/value pairs |
| Dialog | native `<dialog>`, title (`aria-labelledby`), close button | Esc and backdrop close (sign-in is sticky to backdrop), focus returns to the opener |
| Tabs | `role=tablist`/`tab` with `aria-selected` | selected raised pill |
| Toast | `role=status`, `aria-live=polite` | danger variant for errors, 3.5 s / 7 s |
| Empty state | isometric outline cube + title + text + action | — |
| Loading | skeleton blocks, `aria-busy` | shimmer (disabled under reduced motion) |

### Interaction rules

- Keyboard: every action is reachable by Tab; skip link first; Ctrl/⌘+Enter sends in Playground; Esc closes dialogs and the mobile nav.
- Pointer/touch: targets ≥ 32 px (40 px default); no hover-only information (titles duplicate visible text).
- Live refresh (5 s) pauses while a dialog is open, a field has focus, or the tab is hidden.

### Responsive and edge cases

- ≥ 1100 px: sidebar 264 px + content. 900–1100: tighter padding. < 900: sidebar becomes an off-canvas drawer with a sticky top bar. < 640: single column, full-width actions, stacked tables.
- Long labels/emails truncate with `title`; error messages and IDs wrap (`overflow-wrap:anywhere`).
- Empty states exist for accounts, keys, requests, events, chart (table fallback) and playground.

## 4. Accessibility acceptance criteria (WCAG 2.2 AA)

| # | Check | Pass when |
|---|---|---|
| A1 | Contrast | Body and meta text ≥ 4.5:1, badges ≥ 4.5:1 in both themes |
| A2 | Focus | Every focusable element shows a 2 px outline with ≥ 3:1 contrast; never removed except on programmatic `tabindex=-1` targets |
| A3 | Keyboard | All flows (sign-in, import, create key, settings save, row details) complete without a mouse |
| A4 | Names | Icon-only buttons have `aria-label`; switches have a visible or sr-only label |
| A5 | Errors | Invalid fields set `aria-invalid` and reference the message via `aria-describedby` |
| A6 | Status | Async results announced via `role=status`/`alert` (toast, sign-in status, form errors) |
| A7 | Structure | One `h1` per view, landmarks `nav`/`main`, tables with captions |
| A8 | Motion | No animation under `prefers-reduced-motion: reduce` |
| A9 | Reflow | No horizontal scroll at 320 px except inside code blocks and wide tables |

## 5. Content and tone

Concise, confident, action-first. Labels say what happens.

| Do | Don't |
|---|---|
| "Sign in with ChatGPT" | "Add" |
| "Revoke key" + consequence sentence | "Are you sure?" |
| "All accounts are disabled, cooling down or need sign-in." | "Error 503" |

Errors show the human message plus the stable code in parentheses, e.g. `Too many attempts. Wait 5 minutes. (LOGIN_THROTTLED)`.

## 6. Anti-patterns (prohibited)

- Raw hex/lab values inside component rules (only in the token layer).
- One-off spacing or font sizes outside the scales.
- Hidden focus outlines, placeholder-only labels, color-only status.
- `innerHTML` with server data (the console builds DOM nodes only).
- Showing secrets after creation (API keys show once; tokens never reach the browser).

## 7. QA checklist

- [ ] Light and dark themes at 1440, 1024, 768, 390 px.
- [ ] Indonesian and English strings fit buttons without clipping.
- [ ] Every button: hover, focus-visible, active, disabled, loading checked.
- [ ] Sign-in dialog: start, wrong callback URL (error), cancel, success.
- [ ] Settings: invalid value returns an error toast; Discard restores values.
- [ ] Request detail shows attempts and failovers.
- [ ] Keyboard-only run through all eight views.
- [ ] No console errors.
