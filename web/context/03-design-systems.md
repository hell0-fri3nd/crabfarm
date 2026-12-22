# 03 — Design System & UI/UX Guidelines

Follow this file whenever you design, build or review a page, a component or a `custom-` component.

- UX laws are heuristics. Real user evidence and this design system win when they disagree.
- Breaking a law on purpose: name the law and why in the PR description or a one-line *why* comment.

---

## 1. Workflow (every screen or component)

1. **User and goal.** Who (farm staff on a phone outdoors, or an admin at a desk), which task, and the **single primary action**.
2. **Structure.** Apply the decision rules (§4) and the page's row in §13.
3. **Every state** (§16), in **light and dark**.
4. **Validate** with the review checklist (§18).
5. **Document** which law drove each non-obvious decision, and any intentional violation and its trade-off.

## 2. Crabfarm Principles

1. **shadcn/ui first.** A `custom-` component exists **only** where shadcn has nothing that fits, and it's **built from shadcn parts**.
2. **lucide-react only** for icons. A status icon always sits next to a word.
3. **Light and dark are both first-class.** Light is for daytime outdoors, dark (the default) for the office.
4. **Color is never the only cue.** Severity uses shape + icon + word, color third.
5. **One primary action per view.** Alerts above data, data above settings.
6. **Nothing floats over data.** The Assistant lives in the sidebar and top bar. Decorative bubbles sit behind content.
7. **The system absorbs complexity.** Scanning, the scale, the forecast and the assistant do the work; the user confirms.

## 3. UX Laws, Applied to Crabfarm

- **Hick's:** filters default to 24 h / 7 days / 30 days in a ToggleGroup; advanced filters in a Popover. Onboarding and Scan are steps (`custom-stepper`, "Step X of Y"), not one long form.
- **Miller's:** start from 5–7 per group. Dashboard shows 6 sensor tiles. Logs and Activity rows are grouped by day.
- **Tesler's / cognitive load:** QR scan fills and **locks** batch, group and crab; the scale fills the weight; the forecast runs in the background; the assistant explains *why* a sensor dropped. Users can still edit before saving. Metadata goes in a details view. Smart defaults (today, last-used batch).
- **Fitts':** extend hit areas with padding. Keep **Deactivate** away from **Save**.
- **Jakob's:** logo goes to Dashboard. Account and sign-out in the profile row / More sheet. Search at the top of tables. Esc/✕ closes dialogs and sheets. Keep standard shadcn behavior.
- **Serial position:** Dashboard first in the nav, Activity last. Tables: identifying column (crab, batch, user) first, row actions last.
- **Von Restorff:** only the primary CTA uses the solid accent; at most two accent buttons per view. Destructive actions use destructive styling, never the accent. Only High severity is a solid red badge. Alerts are the only cards with a colored border.
- **Zeigarnik:** unfinished onboarding blocks the portal with a clear resume point. A scan in progress shows where to continue.
- **Peak-end:** success states feel finished ("Cage A1 fed · 9:42 PM", "Log saved · scanner ready for the next crab").
- **Postel's:** accept trimmed whitespace, `0.62` or `.62`, case-insensitive emails, pasted QR codes with spaces. Output consistent formats (units, 12-hour times, `B3-B-02` codes).
- **Gestalt:** one style per meaning. Cards group related readings; no cards inside cards. Steppers and timelines use connecting lines. Align shared edges. Dialogs, sheets, popovers keep shadcn scrim and elevation.
- **Nielsen:** live tiles show "now" or last-seen time; every save shows pending → success or error. Every flow has Cancel/Back; wrong crab in Scan → **Rescan**. Input bounds (weight > 0). Selects show names, not IDs; recent batches first; context (batch, cage) stays visible in headers. Power features (bulk feed by group, saved filters in the URL, Enter submits, CSV export) never clutter the default view. Remove what doesn't serve the task (no Value column that always reads 0.00). Inline hints at the point of need; the Assistant answers "why" questions in context.

## 4. Decision Rules

**Navigation**
- Primary nav ~5–7 items; past 7, group with dividers (§14). Phones: 5 bottom tabs, the rest in the **More** sheet.
- In-page navigation: Tabs for 3–5 views (Logs: Crab / Sensor).

**Forms**
- Up to ~5 fields: one page. 6–12: one page, labeled sections of up to 5–7. 13+ or dependent fields: **multi-step** with progress, keeping earlier input on Back.
- Every input has a **visible label**; a placeholder is not a label. Mark optional fields when most are required.
- Validate on **blur or submit**, then on change once a field has an error: `useForm({ mode: 'onTouched', reValidateMode: 'onChange' })`.
- Correct `type`, `inputMode`, `autocomplete` (`email`, `current-password`, `new-password`, `one-time-code` for the PIN, `inputMode="decimal"` for weight and width).
- Submit shows a pending state and is disabled against double submit.

**Response time**

| Operation | Target | Pattern |
|---|---|---|
| Click/tap acknowledgement | < 100 ms | Pressed/active state, optimistic update |
| Navigation or data fetch | < 400 ms, or show a placeholder | Server prefetch, `loading.tsx` skeleton |
| Submit | < 1 s | Button pending + disabled, label says what's happening ("Saving…") |
| > 3 s or bulk work (sticker PDF, CSV export) | n/a | Determinate progress, time estimate, cancel |

Optimistic UI only when the action almost always succeeds **and** can be rolled back (toggle a schedule, save a log); on failure, revert and say so. **Never show "Saved" or "Fed" before the server confirms.** Feeding is never optimistic.

**Data display**
- Tables: **5–7 default columns**, **7 rows per page**, other columns in column settings. Identifying column left, row actions right. The primary row action is visible; the rest go in a keyboard-reachable overflow menu.
- Dashboard: **6–8 widgets** grouped by theme (briefing, alerts, sensor tiles, growth).
- Tables of 5+ columns render as **cards below 1024 px** (one column on phones, two beside the tablet rail) and as a table from `lg`. Only must-stay-tabular tables (QR download history) scroll horizontally, with the **first column frozen**.
- **No horizontal page scroll, ever.** Every grid declares its columns (`grid-cols-1` / `grid-cols-[minmax(0,1fr)]`, never a bare `grid`); flex children holding long rows get `min-w-0`; sideways-scrolling rows fade their right edge; off-screen helpers (canvases) live in a `fixed` 1 px `overflow-hidden` box.
- **Action hierarchy in a list:** the group's action is visible (outline, card heading); per-row actions are quiet (ghost); an exception row (jammed, failed) gets a tinted band and its fix is an outline button. Every column of controls has a visible header (e.g. **Scheduled** above switches). An alert about a row offers **Go to <row>**, which scrolls to and focuses it.

**Mobile**
- Frequent actions within thumb reach (bottom bar, bottom sheets).
- Full-width primary buttons, stacked forms, **16 px inputs** (`text-base md:text-sm`) so iOS doesn't zoom.

## 5. Accessibility Baseline (WCAG 2.2 AA) & Target Sizes

**Target sizes**
- **Floor (2.5.8):** **24×24 px** hit area, or spacing so a 24 px circle doesn't overlap a neighbor.
- **Touch-primary (phones, Scan, Feeding):** **44×44 px**, at least **8 px** apart.
- **Dense desktop** (table actions, top bar): smaller icons allowed when the hit area is ≥ 24×24 and a larger alternative exists.

**Baseline**
- Contrast: text **4.5:1**; large text, UI components, focus rings **3:1**; in **both themes**. The light accent `#0A7652` is darkened for 4.5:1 on mint.
- Full keyboard access in logical order, visible focus ring (`--ring`) never hidden by the sticky top bar (2.4.11).
- Semantic HTML before ARIA. Every input has a `<Label>`. Errors link via `aria-describedby` and are announced (shadcn `FormMessage`).
- Tooltips work on hover **and** focus, are dismissible, never hold essential information.
- `prefers-reduced-motion`: bubbles go static, transitions shorten or stop.
- **Skip link** to main content in the portal layout.
- No drag-only interactions (2.5.7); every drag has a click/tap alternative.
- Live regions: error toasts assertive, others polite. Live sensor tiles announce only severity changes, not every tick.

## 6. Color: 60 / 30 / 10

- **60%** ground, **30%** surfaces and sidebar, **10%** logo green (primary actions, active page, key numbers).
- Severity colors sit **outside** the ratio and never stand in for the brand.
- Light mode stays green: mint ground, forest sidebar, **no white**.

| Role | Light (daytime, outdoors) | Dark (default, office) |
|---|---|---|
| 60 · ground `--background` | `#DFEDE4` | `#050A07` |
| 30 · surface `--card` | `#EEF6F1` | `#0C1410` |
| 30 · sidebar `--sidebar` | `#0C2A1E` (forest) | `#0C1410` |
| text `--foreground` | `#0A1F15` | `#E6EFE9` |
| 10 · accent `--primary` | `#0A7652` | `#1EC895` (logo green) |
| on accent `--primary-foreground` | `#F1F8F4` | `#03140D` |
| High `--destructive` | `#B42318` | `#D63A3F` |
| Medium `--warning` (new) | `#8A5100` on `#E8E5CF` tint | `#D6A243` on a dark amber tint |
| Low `--info` (new) | `#1B5E9E` | `#7DB8F0` |

Verify AA contrast for the severity values when you set them. Dimmed variant: text `#B9C7BE`, desaturated accent, slower bubbles, dimmed logo, still AA.

```
60 → --background
30 → --card · --muted · --sidebar · --border
10 → --primary · --ring · --chart-1
High → --destructive   Medium → --warning   Low → --info
```

- Light theme in `:root`, dark in `.dark`, switched by `next-themes` with `attribute="class"`.
- Derive unlisted tokens **in `globals.css` only** (`--popover` = `--card`; `--border` / `--input` = foreground at low alpha).
- Components use semantic classes only (`bg-primary`, `text-muted-foreground`), never raw hex or palette classes.

## 7. Typography

**Inter** (sans) and **JetBrains Mono** (code), loaded once with `next/font` (`subsets: ['latin']`, `display: 'swap'`, `variable: '--font-sans'` / `'--font-mono'`). Both variables go on `<html lang="en" suppressHydrationWarning>`; `<body className="font-sans antialiased">`.

```css
@theme inline {
  --font-sans: var(--font-sans), ui-sans-serif, system-ui, sans-serif;
  --font-mono: var(--font-mono), ui-monospace, monospace;
}
@layer base {
  body { @apply bg-background text-foreground; font-optical-sizing: auto; }
  h1, h2, h3 { @apply tracking-tight text-balance; }
}
```

| Role | Example | Tailwind classes |
|---|---|---|
| Greeting | Good evening, Art. | `text-4xl font-bold tracking-tight` |
| Page title | Feeding, Logs, Users | `text-3xl font-bold tracking-tight` |
| Section title | Each sensor over time | `text-lg font-semibold tracking-tight` |
| Reading text | Ammonia crossed the limit at 8:12 PM. | `text-lg leading-relaxed max-w-prose` |
| Body | Fed 6:00 PM | `text-sm` (inputs `text-base md:text-sm`) |
| Label | Crab weight (g) | `text-sm font-medium` |
| Muted | Last 24 hours | `text-sm text-muted-foreground` |
| Small | Invited | `text-xs font-medium` |
| Reading value | 0.62 | `text-4xl font-semibold tracking-tight tabular-nums` |
| Unit | mg/L, °C | `text-sm font-medium text-muted-foreground` |
| Code (developer views) | B3-B-02 | `font-mono text-sm` |

- Sizes are Tailwind steps only: 12 · 14 · 16 · 18 · 20 · 24 · 30 · 36. **No arbitrary sizes**, except printed stickers.
- Readings use `tabular-nums`. Assistant answers render through `custom-markdown` (`react-markdown` + `remark-gfm`, token classes only). Data the assistant read is a `custom-chart-card` under the answer, a chart by default and a table on request; any table scrolls inside its card in a focusable region, never the page.
- Intentional deviation: desktop body is 14 px (`text-sm`) for density; phones use 16 px inputs (§4).

## 8. Space, Shape, Motion

| Concern | Rule |
|---|---|
| Space scale | `4 · 8 · 12 · 16 · 20 · 24 · 32 · 48` px |
| Grouping | within a group 8–16, between groups 24–32 |
| Control height | **36** compact (top bar, filters, table actions; hit area ≥ 24), **44** default (forms, primary, all touch-primary) |
| Layout | panels pad **24**, grids gap **20**, sections **32** apart, gutters **32** (**16** on phones) |
| Page width | Portal pages **fill the space between the gutters** at every size (no `max-w-*` cap, no `mx-auto` centring), so page edges line up with the top bar. Pieces with a natural size cap themselves with breakpoint classes (`max-w-sm md:max-w-md xl:max-w-lg` on the to-scale sticker sheet). Exception: the Assistant keeps `max-w-7xl` for readable chat lines. |
| Radius | **8** inputs-in-groups · **10** controls · **14** cards · **18** dialogs. **Nested shapes are concentric:** inner radius = outer − inset, with an even inset on every side (composer `rounded-2xl` 18 → Send `rounded-xl` 14 at a 4 px inset; override shadcn's negative addon margins) |
| Motion | **160–240 ms**, `transform` / `opacity` only, `prefers-reduced-motion` respected. Live readings: the value counts to its new number and the meter marker glides, both 240 ms. Connected status dots (Live, Sensors connected) use the same soft `animate-pulse` fade |
| Applied (responsive) | Top bars `h-16`, gutters `px-4 md:px-8`. Cards `py-5 px-4` on phones, `sm:py-6 sm:px-6`. Tiles and alerts `p-4`, `sm:p-5` / `sm:px-6`. Form fields `FieldGroup gap-6` (label→input 12). Sidebar: header block (logo 24 → profile) and nav are separate regions, only the nav scrolls (thin scrollbar), groups 32 apart (`hr my-4`), items 4 apart. Card header controls drop under the title on phones. Primary buttons full width on phones. |

## 9. Brand Logo: `custom-brand-logo`

- One `height` prop sets everything: gap **0.3×** height, wordmark **0.62×** height.
- Sizes: **20** (stickers, footers), **28** (sidebar, sign-in), **40** (plan board), **64** (splash, print).
- Mark-only variant for the collapsed sidebar and the app icon. Built with `next/image` + SVG.
- Links to the Dashboard, `alt="CrabFarm"`.

## 10. Icons: lucide-react

- **69 icons**, **2 px stroke**, **18 px** in controls, **15 px** in small buttons. Import by name.
- One icon per meaning. Icon-only buttons need an `aria-label` and a tooltip.

| Group | Icon → meaning / where |
|---|---|
| Navigation & shell | `LayoutDashboard` Dashboard · `ScrollText` Logs, chat sources · `CalendarClock` Feeding, schedules empty · `QrCode` QR stickers · `ScanLine` Scan, start camera · `Bot` Ask AI, Assistant · `Users` Users · `History` Activity · `UserRound` My profile · `Menu` More · `PanelLeftClose` / `PanelLeftOpen` sidebar collapse/expand · `ChevronRight` profile row · `LogOut` sign out · `Sun` / `Moon` theme · `Bell` alerts · `X` close |
| Status & feedback | `OctagonAlert` High · `TriangleAlert` Medium, warning toast · `Info` Low, info toast · `CircleCheck` success · `CircleX` error toast · `CircleAlert` field error · `Check` done / rule met |
| Sensors | `Thermometer` temperature · `Droplet` pH · `Waves` salinity · `FlaskConical` ammonia · `GlassWater` turbidity · `Wind` oxygen · `Droplets` water sensors connected or checking · `Unplug` sensors not connected · `WifiOff` live feed offline |
| Actions | `Play` start/resume · `Pause` pause · `Square` stop · `Plus` add/new · `Trash` delete · `Download` PNG/PDF · `Camera` / `CameraOff` camera on/off · `Scale` scale connected · `RotateCcw` rescan · `Search` search · `Calendar` date range · `FileDown` export CSV · `Send` send · `ThumbsUp` / `ThumbsDown` feedback |
| Forms & account | `Mail` email · `Lock` password, PIN locked · `Eye` show password · `KeyRound` reset · `UserPlus` add user · `Pencil` edit |
| Buttons | `Utensils` feed now · `Save` save · `LogIn` sign in · `ArrowLeft` back · `UserX` deactivate · `UserCheck` reactivate, change role · `ChartLine` see trend, chart view · `TrendingUp` forecast growth (Logs) · `RefreshCw` train / retrain the growth model · `LoaderCircle` a background job is running (spins only without reduced motion) · `Rows3` table view · `ChevronDown` load older · `ChevronLeft` previous |

## 11. Shared Components (component map)

| Component | Built from | Used on | States to design |
|---|---|---|---|
| Navigation | `custom-app-sidebar`, `Sheet` + `custom-tab-bar` | all app screens | ≥ 1024: **256** expanded or **72** icon rail (collapse, Ctrl+B, remembered) · 768–1023: **88** rail with labels under icons (wrap, never truncate) · < 768: 5 bottom tabs (raised Scan) + More sheet · active, hover, focus, alert count |
| Button | `Button` | everywhere | default · secondary · ghost · destructive · outline-destructive · sm · loading (keeps width) · disabled · focus |
| Card | `Card` | everywhere | default, header actions, alert border |
| Form fields | `Form`, `Input`, `Label`, `Select`, `Textarea`, `Checkbox` | Auth, Onboarding, Feeding, Scan, Users, Profile | empty, focus, filled, error + message, disabled, read-only (locked from QR), long text |
| Switch, ToggleGroup, Tabs | `Switch`, `ToggleGroup`, `Tabs` | Feeding, Logs, Activity, Dashboard | on, off, focus, disabled |
| Table + Pagination | `Table`, `Pagination` | Logs, Activity, Users, QR stickers | loading rows, empty, no results, day groups, phone: cards or frozen first column |
| Confirm | `AlertDialog` | Feeding, Users, Profile, Assistant | names the object, says what can't be undone, destructive or primary confirm; focus starts on **Cancel** |
| Toast | `Sonner` | every action | success · info · warning · error · with Undo |
| PIN entry | `InputOTP` | PIN login, Onboarding, Profile | numeric keyboard, `autocomplete="one-time-code"`; empty, partial, wrong (shake + tries left), locked |
| `custom-severity-badge` | `Badge` + `OctagonAlert` / `TriangleAlert` / `Info` | Dashboard, Logs, Feeding, Scan | High **solid** · Medium **tinted** · Low **outline**, icon + word |
| `custom-sensor-status-badge` | `custom-severity-badge` + dot | Dashboard, Logs | Danger **solid** + `OctagonAlert` · Warning **tinted** + `TriangleAlert` · Normal green dot + word |
| `custom-severity-alert` | `Alert` + `custom-severity-badge` | Dashboard, Scan | high, medium, low, success; optional action |
| `custom-status-pill` | `Badge` | Feeding, Users, top bar | running, paused, stopped, offline, invited, deactivated |
| `custom-sensor-tile` + `custom-range-meter` (shared) | `Card` | Dashboard, Assistant (water now) | in range, watch, out of range, **no reading** (last-seen time, never "0"), loading; meter = safe band + marker, not a fill |
| `custom-sensor-sparkline`, `custom-growth-chart` | Recharts | Dashboard | safe band, forecast dashed vs actual solid, tooltip per point, empty |
| `custom-legend-swatch` | inline `svg` | Logs, Assistant | solid = Actual, dashed = Forecast |
| `custom-theme-toggle` | `Button` + `Sun` / `Moon` | top bar | round 36 px (hit area ≥ 24); icon shows the current mode; the label says the action |
| `custom-ask-ai-button` | `Button` + `Bot` | top bar except Assistant | inverse pill, hover ring, focus ring |
| `custom-bubbles` | Web Animations API | every screen | behind content at 8–9% opacity; rise from the bottom with random sway, speed and column, respawning at a new spot; a click on a bubble (not a control) pops it (swell + fade + splash ring, ~0.4 s) and a new one rises; with reduced motion: static layout, a pop is a plain fade out and back; `aria-hidden`, never blocks clicks on content |
| `custom-footer` | `footer` + `Separator` + `Badge` | every screen | always **below the first screen**, never sharing it with a form or page: author blurb + portfolio link, Connect links (GitHub, LinkedIn, email), then © year, stack line and `v<version>` from `package.json`; headings `text-lg font-semibold tracking-tight`, body `text-sm`, meta `text-xs` |
| `custom-page-header` | `h1` + status line + actions | every portal page | title (`text-3xl`), a status line that reports state (never a page description), actions; **column on phones** (actions full width), row from `sm`. `isInline` keeps the title and one quiet action on a single row on phones too, for app screens where the header must stay short (Assistant) |
| `custom-card-heading` | `CardHeader` + `CardTitle`/`CardDescription` | every card with a heading | title (`h2`, `text-lg`), description, actions; **column on phones**, row from `sm` (controls right). Never hand-roll a `CardHeader` with `CardAction` |
| `custom-search-input` | `Input` + `Search` + sr-only `Label` | Logs, Activity, Users | 44 px, `type="search"`, trims, drives a URL param; the one component for every search field |
| `custom-password-input` | `Input` + `Lock` / `Eye` / `EyeOff` | Login, Onboarding (later Profile) | 44 px, optional lock icon, show/hide toggle with `aria-pressed` |
| `custom-app-sidebar` | `aside` + `Avatar`, `Tooltip`, `Button` + `custom-feeding-status` | portal shell | three CSS modes via the `sidebar-full` / `sidebar-icons` variants (`globals.css`) and `data-sidebar-collapsed` from `custom-app-shell` (zustand `stores/ui-store.ts`, persisted): full (logo + wordmark, profile row, labels, count pill, feeding card), icon rail (48 px targets, count bubble on the icon, tooltips, feeding dot), tablet rail (labels under icons, no collapse) |
| `custom-top-bar` | `custom-theme-toggle` + `custom-ask-ai-button` | portal shell | sticky; device pill (`custom-live-status`: All devices connected · Checking devices… · `<Device>` not connected · No devices connected · Reconnecting… · Live feed offline, word + dot color, `aria-live="polite"`), mark-only logo on phones |
| `custom-tab-bar` | `Sheet` | portal shell, phones only | Home (alert count), Feeding, raised Scan (rounded square), Logs, More; the More sheet has a handle, a 44 px close, QR stickers, Assistant, Users, Activity, My profile, then Sign out below a divider |
| `custom-auth-shell` | `custom-bubbles` + `custom-brand-logo` | Login, PIN login, Onboarding | logo top-left, a `headerEnd` slot top-right (theme toggle), the header and the page's `main` fill the first screen (`min-h-dvh`), and the shell renders `custom-footer` under it; page hints go inside `main` |
| `custom-stepper` | `Check` + connecting line | Onboarding, Scan | done, current (`aria-current="step"`), upcoming; "Step X of Y"; sub-text hidden on phones |
| `custom-empty-state` | icon + `Button` | Logs, Activity, Feeding, Users | no data yet, no results for filters (with **Clear filters**) |
| `custom-forecast-model-alert` | `custom-severity-alert` / `Alert` + `Button` | Dashboard (above the growth card), Logs (above the filters) | hidden when ready · missing **Medium** "Growth forecasts are off" + **Train model** · due **Low** "Growth model is due for a retrain" (new crab-days, trained date) + **Retrain model** · training: neutral `Alert` + `LoaderCircle`, start time, what keeps working · last failed/rejected run's reason appended · STAFF get "Ask an admin to train it" instead of the button · "Starting…" while the action runs; only the starter gets the outcome toast |

## 12. Charts: Recharts

| Chart | Recharts parts | Component |
|---|---|---|
| Actual vs forecast growth | `LineChart`, 2× `Line` (actual solid, forecast dashed), `XAxis`, `YAxis`, `CartesianGrid`, `Tooltip`, `Legend` | `custom-growth-chart` |
| Each sensor over time | `LineChart`, `Line`, `ReferenceArea` (safe band), hidden fixed-domain `YAxis`, `Tooltip` | `custom-sensor-sparkline` |
| Range meter | plain CSS bar, renders before Recharts | `custom-range-meter` |
| Assistant data, by day or time | `LineChart`, `Line` per series (solid Actual with filled dots, dashed Forecast with hollow dots), `ReferenceArea` (days ahead; a sensor's normal band, which widens the axis to stay visible and, when it has one limit only, runs to the plot's edge on the open side), `ReferenceDot` on readings outside normal (Warning hollow, Danger filled), `Tooltip` | `custom-line-plot` |
| Assistant data, per crab | `BarChart`, `Bar` from zero, `ReferenceLine` at 0 when a crab is forecast to lose (it keeps zero on the axis, so losses hang from it), `Tooltip` | `custom-bar-plot` |

- Chart files are `'use client'`. Data comes from a Server Component or TanStack Query with live `events/`.
- **One axis per chart.** Weight and width are separate views.
- Colors from `--chart-*`, `--primary` and the severity tokens only. Patterns or dashes always accompany color.
- Every chart has a nearby text summary (latest value + trend).

## 13. Components per Page

A feature's own `custom-` components live in its domain `components/` until a second domain needs them.

| Screen | Primary action | shadcn | custom- | lucide |
|---|---|---|---|---|
| **Shell** | — | Sidebar, Sheet, Sonner, AlertDialog | `custom-top-bar`, `custom-tab-bar`, `custom-theme-toggle`, `custom-ask-ai-button`, `custom-feeding-status`, `custom-bubbles` | LayoutDashboard, ScrollText, CalendarClock, QrCode, ScanLine, Bot, Users, History, UserRound, Menu, PanelLeftClose, PanelLeftOpen, ChevronRight, LogOut, Sun, Moon, X, CircleCheck, CircleX |
| **Login** | Sign in | Input, Label, Button, Checkbox, Alert, Sonner | `custom-bubbles`, `custom-theme-switch` | Sun, Moon, Mail, Lock, Eye, CircleCheck |
| **PIN login** | Unlock | Avatar, InputOTP, Button, Alert | — | Sun, Moon, Lock (device keyboard only) |
| **Onboarding** | Continue / Finish | Form, Input, InputOTP, ToggleGroup, Button | `custom-stepper`, `custom-password-rules` | Check, CircleAlert, ArrowLeft |
| **Dashboard** | See trend (on the top alert) | Card, ToggleGroup, Select, Tooltip | `custom-briefing`, `custom-severity-alert`, `custom-sensor-tile`, `custom-range-meter`, `custom-water-monitor`, `custom-sensor-connection`, `custom-reading-value`, `custom-water-updates`, `custom-water-value`, `custom-sensor-sparkline`, `custom-growth-chart`, `custom-forecast-model-alert` | ScrollText, RefreshCw, LoaderCircle, Thermometer, Droplet, Droplets, Waves, FlaskConical, GlassWater, Wind, Unplug, WifiOff, OctagonAlert, TriangleAlert, Info, CircleCheck, Bot, ChartLine |
| **Feeding** | Feed now | Card, Switch, Button, AlertDialog, ToggleGroup, Input, Sonner | `custom-status-pill`, `custom-feeder-row`, `custom-schedule-form` | Utensils, TriangleAlert, Plus, Trash, CalendarClock, CircleCheck |
| **QR stickers** | Download stickers | Select, ToggleGroup, Button, Table, Sonner | `custom-qr-sticker`, `custom-sticker-sheet`, `custom-print-bar` | Plus, Download, QrCode |
| **Scan** | Save log | Card, Input, Button, Alert, Sonner | `custom-stepper`, `custom-scan-viewport`, `custom-severity-alert` | Scale, Camera, CameraOff, ScanLine, RotateCcw, Check, TriangleAlert, CircleCheck |
| **Logs** | Export CSV | Tabs, Input, Select, Popover, Calendar, Table, Pagination, ToggleGroup, Chart | `custom-severity-badge`, `custom-empty-state`, `custom-crab-log-chart`, `custom-measure-chart`, `custom-run-prediction-button`, `custom-forecast-model-alert` | Search, Calendar, FileDown, TrendingUp, RefreshCw, LoaderCircle, OctagonAlert, TriangleAlert, Info, Rows3, ChartLine |
| **Activity** | — (read-only) | ToggleGroup, Select, Input, Table, Badge | `custom-empty-state` | Search, History, ChevronDown, CircleX, ShieldAlert, Bot (row tagged Assistant) |
| **Users** | Add user | Table, Avatar, Select, Dialog, AlertDialog, Sonner | `custom-status-pill` | UserPlus, Search, KeyRound, UserX, UserCheck |
| **My profile** | Save | Card, Avatar, Form, Input, InputOTP, AlertDialog, Sonner | `custom-password-rules`, `custom-theme-switch` | Pencil, Mail, LogOut, Sun, Moon, Check, Save |
| **Assistant** | Send | ScrollArea, Textarea, Button, Card, Alert, AlertDialog, ToggleGroup, Table, Chart | `custom-chat-message`, `custom-markdown`, `custom-source-chip`, `custom-action-proposal`, `custom-chart-card`, `custom-chart-panel`, `custom-line-plot`, `custom-bar-plot`, `custom-chart-table`, `custom-water-meters`, `custom-range-meter`, `custom-legend-swatch`, `custom-suggestion-chips`, `custom-assistant-context`, `custom-context-status`, `custom-context-chips` | Bot, Plus (New chat), ScrollText, CircleX, CircleCheck, Send, Square, ChartLine, Rows3 |

## 14. Navigation (shared)

- **Sidebar (8 items, 4 groups):** Dashboard (alert count) · Logs | Feeding · QR stickers · Scan crab | Assistant | Users · Activity.
- **Phone:** 5 bottom tabs (Home, Feeding, **Scan** raised center, Logs, More); details in `custom-tab-bar` (§11).
- **Top:** logo (links to Dashboard) + collapse button, then the profile row (initials, name, role, `ChevronRight`).
- **Bottom:** `custom-feeding-status` ("Feeding on · Next feed 6:00 AM"), always visible.
- **Active item:** accent text + tinted background + `aria-current="page"`. Counts use a destructive badge with an accessible label ("1 alert").
- **Sticky sidebar** with its own scroll area; only the content column scrolls.
- The top bar shows the **page name**, not breadcrumbs (flat nav). `main` is at least the viewport minus the top bar, so the footer always starts below the first screen.
- **App-screen pages** (Assistant; later Scan if needed) put `data-fullscreen` on their root: on phones the footer hides and the page reclaims the tab-bar padding, so only the inner list scrolls and the input sits just above the tabs. On wider screens the footer sits below the fold. On phones everything above the list is at most the title row (title + one quiet action, `isInline`), one status line and one row of chips, so the list keeps most of the screen. The one-line caution ("Answers can be wrong…") sits under the input, never in the header.

## 15. Feedback & Confirmation

**The cost of being wrong decides the pattern.** Reversible actions run at once and offer Undo. Anything physical, or anything that locks someone out, asks first.

| Action | Undoable? | Before | After |
|---|---|---|---|
| Save a form (profile, schedule) | Yes, edit again | Validate on blur and submit | Toast · success |
| Turn a feeder off, delete a schedule | Yes | Nothing | Toast with **Undo**, 6 s |
| Save a crab log | Yes | IDs locked from the QR, values prefilled | Toast with Undo, scanner ready for the next crab |
| Feed a cage or group now | **No** | `AlertDialog` naming the cages | Toast · success after the device confirms; the row shows "Fed 9:42 PM" |
| Deactivate a user, reset credentials, change a role | Partly | `AlertDialog` naming the person | Toast; deactivate offers Undo |
| Forecast crabs from old logs | No | `AlertDialog` with the logs' age and why the numbers are rough; **Cancel** focused | Toast · success, says which crabs used old logs |
| Apply an assistant suggestion | Depends | Preview card (**Not now** dismisses it), then the **same** `AlertDialog` as the manual action | Toast + Activity entry tagged Assistant. A feed says "Feed sent", never "Fed": the card ends "Sent to the feeder" with a link to Feeding, where each cage confirms |

**Toasts (Sonner)**
- Fire toasts **only** through `notify` (`lib/notify.ts`): `notify.success | info | warning | error | undo(title, { description, onUndo })`. Importing `sonner` directly is a lint error. `custom-toaster` (root layout) renders them: muted surface, 14 px radius, border, status icon (`CircleCheck` primary · `Info` info · `TriangleAlert` warning · `CircleX` destructive), bold title, muted description.
- Success and info close after **5 s**, warnings after **8 s**, errors **stay until dismissed**.
- At most **3 visible**, newest at the bottom. **Bottom-right** on desktop, **top** on phones.
- Title names what happened; description gives the detail or next step.

**Severity**

Look per `custom-severity-badge` (§11).
- **High:** act now (outside the safe range, a feeder failed).
- **Medium:** act today (trending toward a limit, a missed feed).
- **Low:** note it (calibration due, slow drift).

**AlertDialog copy:** title names the object ("Deactivate Maria Santos?"). Body says what happens and what stays. Confirm button repeats the verb ("Deactivate"). Initial focus on **Cancel**.

## 16. States (design all of them)

| State | Rule |
|---|---|
| Default / hover / focus / active | Visible focus ring (`--ring`, 3:1). Pressed state within 100 ms. |
| Disabled | Faded, still visible, reason nearby ("Connect the scale to save"). Never hide an unavailable control. **Exception:** a control or page a *role* can never use is hidden for that role (Staff don't see **New batch** or **Users**), via `lib/permissions.ts`. Temporary states (scale disconnected, device offline) still disable with a reason. |
| Loading | Skeletons keep the page's shape. Buttons keep their width and change the label ("Saving…"). Inline text for one part of a page ("Loading the ammonia readings…"). |
| Long work (> 3 s) | Determinate progress, estimate, cancel (sticker PDF, CSV export). |
| Empty | `custom-empty-state`: icon, one-line title, a hint for how to fill it, one action. |
| No results | Same component, with **Clear filters**. |
| Error | Plain cause + fix + action ("Couldn't reach dispenser C4 · Check its power and try again. Nothing was dispensed."); raw codes only in details or logs. Field errors under the field, linked by `aria-describedby`. An invalid field (`aria-invalid`) keeps a red border and a **red focus ring** (`--destructive`), never the green `--ring`. |
| Partial | Show what loaded, mark what failed (one sensor offline ≠ the whole dashboard failing). |
| Success | A clear end state and the next step ready. |
| Long text | Truncate with a tooltip or wrap; never break the layout. Test long names and emails. |
| Slow / offline | Live tiles show the "last seen" time. Device actions show offline status and are disabled with a reason. |

## 17. Copy

- **Titles name the thing:** Feeding, not *Configuration*.
- **The line under a title reports state** ("Running · next feed 6:00 AM"), never a page description.
- **Buttons are verb + object, naming the outcome:** "Feed A1 now", "Add user", "Export CSV".
- **Farm vocabulary:** cage, batch, crab, feed. No ponds, so never say pond. No internal jargon (`logs_enum`, `prediction`). Model output is **Forecast**, shown next to **Actual**.
- Hints short and specific. Errors say what to do ("Weight can't be negative. Re-zero the scale.").

## 18. Review Checklist

Mark each pass/fail, citing the element. Report findings by user impact: element, law, consequence, fix.

**Critical (blocks release)**
- [ ] Targets ≥ 24×24 everywhere, 44 px for touch-primary (Scan, Feeding, phone nav, forms)
- [ ] Keyboard access and a visible, unobscured focus ring everywhere
- [ ] AA contrast in light **and** dark; color never the only signal
- [ ] > 400 ms has a loading state, > 3 s has progress
- [ ] Errors say what happened and how to fix it, with an action
- [ ] Physical or lock-out actions confirm; reversible actions offer Undo
- [ ] Every input has a visible label

**Structure**
- [ ] One primary action per view, at most two accent buttons
- [ ] Nav and menus grouped past ~7 items
- [ ] Forms follow the field-count rules; steps show progress
- [ ] Conventions followed, or the deviation justified
- [ ] Grouping clear from spacing, regions and consistent styling
- [ ] All §16 states designed, in light and dark
- [ ] Farm vocabulary; buttons are verbs naming the outcome

**Crabfarm**
- [ ] Built from its §13 row; any new `custom-` component justified and built from shadcn parts
- [ ] Tokens only: no hex, no palette classes, no arbitrary sizes
- [ ] Icons from the §10 map, next to a word or with an `aria-label`
- [ ] New shared components added to §11 and their screen row in §13

## Don't

- Apply a law blindly when context or user evidence says otherwise.
- Polish low-traffic screens before Dashboard, Scan and Feeding.
- Trade usability for aesthetics.
- Add options "just in case".
